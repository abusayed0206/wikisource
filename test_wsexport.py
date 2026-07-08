#!/usr/bin/env python3
"""Test WSexport hosted endpoint: can we download COMPLETE EPUBs directly?
Tests multiple books, detects Anubis PoW blocks, inspects EPUB contents,
checks license URLs, and reads the site's current license."""
import sys, json, urllib.request, urllib.parse, urllib.error, time, zipfile, io, re

sys.stdout.reconfigure(encoding="utf-8")

WSEXPORT = "https://ws-export.wmcloud.org/"
API = "https://bn.wikisource.org/w/api.php"
UA = "BnWikisourcePipeline/0.1 (https://github.com/local-test; test@example.com) Python-urllib"


def api_get(params):
    p = {**params, "format": "json", "formatversion": "2"}
    url = API + "?" + urllib.parse.urlencode(p)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(), dict(r.headers), r.status, None
    except urllib.error.HTTPError as e:
        return e.read(), dict(e.headers), e.code, str(e)
    except Exception as e:
        return b"", {}, 0, repr(e)


def is_epub(body):
    return len(body) > 60 and body[:2] == b"PK" and b"mimetypeapplication/epub+zip" in body[:100]


def classify(body):
    if is_epub(body):
        return "EPUB"
    low = body[:6000].lower()
    if b"<html" in low or b"<!doctype html" in low:
        if b"anubis" in low or b"proof-of-work" in low or b"pow" in low or b"challenge" in low:
            return "ANUBIS_CHALLENGE"
        return "HTML"
    if body[:5] == b"<?xml":
        return "XML"
    return "UNKNOWN"


def safe_name(s):
    return "".join(c if c.isalnum() else "_" for c in s)[:40]


# 1. Gather test books -------------------------------------------------------
print("=" * 72)
print("STEP 1: Gather test books (ready-for-readers + user example)")
print("=" * 72)
data = api_get({"action": "query", "list": "categorymembers",
                "cmtitle": "বিষয়শ্রেণী:পাঠকের জন্য প্রস্তুত",
                "cmlimit": 8, "cmprop": "ids|title|type"})
books = [cm["title"] for cm in data.get("query", {}).get("categorymembers", [])
         if cm.get("ns") == 0 and cm.get("type") == "page"]
user_book = "পূর্ব পাকিস্তানে বেতার"
if user_book not in books:
    books.insert(0, user_book)
print(f"Test books ({len(books)}):")
for i, b in enumerate(books):
    print(f"  {i+1}. {b}")

# 2. WSexport download attempts ---------------------------------------------
print("\n" + "=" * 72)
print("STEP 2: WSexport EPUB download attempts (format=epub-3, fallback epub)")
print("=" * 72)
results = []
for i, title in enumerate(books):
    print(f"\n[{i+1}/{len(books)}] {title}")
    got = False
    for fmt in ["epub-3", "epub"]:
        params = {"format": fmt, "lang": "bn", "page": title}
        url = WSEXPORT + "?" + urllib.parse.urlencode(params)
        body, headers, status, err = fetch(url, timeout=150)
        ct = headers.get("Content-Type", headers.get("content-type", ""))
        kind = classify(body)
        print(f"  format={fmt}: HTTP {status} | ct={ct} | size={len(body)} | -> {kind}")
        if kind == "EPUB":
            fn = f"wsexport_{i+1}_{safe_name(title)}.epub"
            with open(fn, "wb") as f:
                f.write(body)
            try:
                zf = zipfile.ZipFile(io.BytesIO(body))
                names = zf.namelist()
                nimg = sum(1 for n in names if n.lower().endswith((".jpg", ".jpeg", ".png", ".svg", ".gif")))
                nchap = sum(1 for n in names if n.endswith((".xhtml", ".html")))
                opf = [n for n in names if n.endswith(".opf")]
                meta = {}
                if opf:
                    t = zf.read(opf[0]).decode("utf-8", "replace")
                    for tag in ["title", "creator", "language", "rights", "publisher", "date"]:
                        m = re.search(rf"<dc:{tag}[^>]*>(.*?)</dc:{tag}>", t, re.S)
                        if m:
                            meta[tag] = m.group(1).strip()[:70]
                print(f"    SAVED {fn}")
                print(f"    zip entries={len(names)} | chapters(xhtml)={nchap} | images={nimg}")
                print(f"    OPF metadata: {meta}")
            except Exception as e:
                print(f"    (zip inspect failed: {e})")
            results.append((title, fmt, len(body), "EPUB", fn))
            got = True
            break
        elif kind == "ANUBIS_CHALLENGE":
            print(f"    !! ANUBIS PoW CHALLENGE (HTML, not EPUB). First 400 bytes:")
            print(f"    {body[:400]!r}")
            results.append((title, fmt, len(body), "ANUBIS", None))
            got = True
            break
        else:
            print(f"    body preview: {body[:250]!r}")
            results.append((title, fmt, len(body), kind, None))
    if not got:
        results.append((title, "-", 0, "FAILED", None))
    time.sleep(3)  # be polite

# 3. License URLs ------------------------------------------------------------
print("\n" + "=" * 72)
print("STEP 3: License URLs")
print("=" * 72)
for lurl in ["http://www.gnu.org/copyleft/fdl.html",
             "https://creativecommons.org/licenses/by-sa/3.0/deed.en"]:
    body, headers, status, err = fetch(lurl, timeout=30)
    ct = headers.get("Content-Type", headers.get("content-type", ""))
    print(f"\n{lurl}")
    print(f"  HTTP {status} | ct={ct} | size={len(body)} | err={err}")
    m = re.search(r"<title[^>]*>(.*?)</title>", body[:6000].decode("utf-8", "replace"), re.S | re.I)
    if m:
        print(f"  page <title>: {m.group(1).strip()[:120]}")

# 4. Siteinfo rights (current license) --------------------------------------
print("\n" + "=" * 72)
print("STEP 4: bn.wikisource current license (siteinfo general)")
print("=" * 72)
data = api_get({"action": "query", "meta": "siteinfo", "siprop": "general"})
g = data["query"]["general"]
for k in ["rights", "license", "lang"]:
    print(f"  {k}: {g.get(k)}")

# 5. Summary ----------------------------------------------------------------
print("\n" + "=" * 72)
print("SUMMARY")
print("=" * 72)
ok = [r for r in results if r[3] == "EPUB"]
blocked = [r for r in results if r[3] == "ANUBIS"]
print(f"EPUBs downloaded OK : {len(ok)} / {len(books)}")
for r in ok:
    print(f"  {r[0]}  ->  {r[4]}  ({r[2]:,} bytes, fmt={r[1]})")
print(f"Anubis-blocked      : {len(blocked)} / {len(books)}")
if blocked:
    print("  => Hosted WSexport is NOT script-usable. Must self-host WSexport (Docker/CLI).")
print(f"Other failures      : {len([r for r in results if r[3] not in ('EPUB','ANUBIS')])}")
print("\nDONE.")
