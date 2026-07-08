#!/usr/bin/env python3
"""Build the Bengali Wikisource EPUB catalog.

Pipeline (Action 1):
  1. Enumerate the "ready for readers" category (ns=0 work pages).
  2. Batch-fetch categories per book (extract author from X_রচিত / X_অনূদিত).
  3. Download each EPUB from the hosted WSexport endpoint via curl (urllib is
     blocked by WSexport's bot filter; curl with the right UA works from GA).
  4. Extract EPUB metadata (dc:title/creator/language/rights).
  5. Emit catalog JSON: manifest.json, index.json, authors.json, categories.json.

Output layout:
  output/epubs/{pageid}.epub
  output/catalog/manifest.json | index.json | authors.json | categories.json

Env:
  EPUB_LIMIT   max books to process (0 = all). Default 0.
  EPUB_FORMAT  epub-3 | epub | epub-2. Default epub-3.
  WS_DELAY     seconds between WSexport downloads. Default 1.
"""
import sys, json, urllib.request, urllib.parse, zipfile, hashlib, re, time, os, io, pathlib, subprocess, tempfile

sys.stdout.reconfigure(encoding="utf-8")

API = "https://bn.wikisource.org/w/api.php"
WSEXPORT = "https://ws-export.wmcloud.org/"
# This exact UA is proven to work from GitHub Actions (curl). Do not change.
UA = "BnWsExport/1.0 (https://github.com/abusayed0206; hello@sayed.app)"
READY_CAT = "বিষয়শ্রেণী:পাঠকের জন্য প্রস্তুত"
OUT = pathlib.Path("output")
EPUB_DIR = OUT / "epubs"
CAT_DIR = OUT / "catalog"
LIMIT = int(os.environ.get("EPUB_LIMIT", "0"))
FMT = os.environ.get("EPUB_FORMAT", "epub-3")
DELAY = float(os.environ.get("WS_DELAY", "1"))
PROGRESS_EVERY = int(os.environ.get("PROGRESS_EVERY", "1"))  # print progress every N books
AUTHOR_SUFFIXES = ("_রচিত", "_অনূদিত")  # authored-by / translated-by


def api(params):
    """MediaWiki Action API call via POST (avoids HTTP 414 on batched titles)."""
    p = {**params, "format": "json", "formatversion": "2"}
    data = urllib.parse.urlencode(p).encode("utf-8")
    req = urllib.request.Request(API, data=data, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def enumerate_ready():
    """All ns=0 'ready for readers' work pages: [{pageid, title}]."""
    books, cont = [], {}
    while True:
        params = {"action": "query", "list": "categorymembers", "cmtitle": READY_CAT,
                  "cmlimit": "max", "cmprop": "ids|title|type", "cmnamespace": "0"}
        params.update(cont)
        data = api(params)
        for cm in data.get("query", {}).get("categorymembers", []):
            if cm.get("ns") == 0 and cm.get("type") == "page":
                books.append({"pageid": cm["pageid"], "title": cm["title"]})
        cont = data.get("continue", {})
        if not cont:
            break
        time.sleep(0.5)
    return books


def fetch_categories_batch(titles):
    """Categories for up to 50 titles. Returns {title: [cat names (no prefix)]}."""
    data = api({"action": "query", "prop": "categories", "cllimit": "max",
                "clshow": "!hidden", "titles": "|".join(titles)})
    out = {}
    for pg in data.get("query", {}).get("pages", []):
        t = pg.get("title")
        cats = []
        for c in pg.get("categories", []):
            ct = c.get("title", "")
            if ":" in ct:
                cats.append(ct.split(":", 1)[1])
        out[t] = cats
    return out


def extract_author(cats, epub_creator):
    # API returns category names with spaces (e.g. "জুল ভার্ন রচিত"); normalize to
    # underscores so the "_রচিত"/"_অনূদিত" suffix check matches.
    for c in cats:
        cu = c.replace(" ", "_")
        for suf in AUTHOR_SUFFIXES:
            if cu.endswith(suf):
                name = cu[:-len(suf)].replace("_", " ").strip()
                if name and name != "অজ্ঞাত লেখক":  # "unknown author" is not a real author
                    return name
    if epub_creator and epub_creator != "অজ্ঞাত লেখক":
        return epub_creator
    return None


def author_source(cats, epub_creator):
    if any(c.replace(" ", "_").endswith(AUTHOR_SUFFIXES) for c in cats):
        return "category"
    if epub_creator and epub_creator != "অজ্ঞাত লেখক":
        return "epub"
    return None


def download_epub(title):
    """Download EPUB via curl (urllib is blocked by WSexport). Returns (body, url, err)."""
    enc = urllib.parse.quote(title, safe="")
    url = f"{WSEXPORT}?format={FMT}&lang=bn&page={enc}"
    fd, tmp = tempfile.mkstemp(suffix=".epub")
    os.close(fd)
    try:
        r = subprocess.run(
            ["curl", "-sS", "-L", "-A", UA, "--max-time", "180", "-o", tmp, url],
            capture_output=True, timeout=200)
        body = pathlib.Path(tmp).read_bytes() if os.path.exists(tmp) else b""
        if r.returncode != 0:
            return b"", url, f"curl rc={r.returncode}: {r.stderr.decode('utf-8','replace')[:120]}"
        return body, url, None
    except Exception as e:
        return b"", url, repr(e)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def epub_meta(body):
    m = {}
    try:
        z = zipfile.ZipFile(io.BytesIO(body))
        opf = [n for n in z.namelist() if n.endswith(".opf")]
        if opf:
            t = z.read(opf[0]).decode("utf-8", "replace")
            for tag in ("title", "creator", "language", "rights"):
                mm = re.search(rf"<dc:{tag}[^>]*>(.*?)</dc:{tag}>", t, re.S)
                if mm:
                    m[tag] = mm.group(1).strip()
    except Exception:
        pass
    return m


def main():
    EPUB_DIR.mkdir(parents=True, exist_ok=True)
    CAT_DIR.mkdir(parents=True, exist_ok=True)

    print("=== Enumerating 'ready for readers' books ===")
    books = enumerate_ready()
    print(f"Found {len(books)} books")
    if LIMIT and LIMIT > 0:
        books = books[:LIMIT]
        print(f"EPUB_LIMIT={LIMIT} -> processing {len(books)} books")

    print("=== Fetching categories (batches of 50) ===")
    cat_map = {}
    titles = [b["title"] for b in books]
    for i in range(0, len(titles), 50):
        batch = titles[i:i+50]
        cat_map.update(fetch_categories_batch(batch))
        print(f"  categories {i+len(batch)}/{len(titles)}")
        time.sleep(0.5)

    print(f"=== Downloading EPUBs from WSexport via curl (format={FMT}, delay={DELAY}s) ===")
    index, authors, categories, failures = [], {}, {}, []
    ok = fail = 0
    for i, b in enumerate(books):
        title = b["title"]
        fn = f"{b['pageid']}.epub"
        body, wurl, err = download_epub(title)
        if err:
            fail += 1
            failures.append({"pageid": b["pageid"], "title": title, "url": wurl, "error": err})
            print(f"  FAIL [{fail}]: {title} ({err})")
        elif body[:2] == b"PK" and b"mimetypeapplication/epub+zip" in body[:100]:
            sha = hashlib.sha256(body).hexdigest()
            (EPUB_DIR / fn).write_bytes(body)
            em = epub_meta(body)
            cats = cat_map.get(title, [])
            author = extract_author(cats, em.get("creator"))
            index.append({
                "pageid": b["pageid"],
                "title": title,
                "author": author,
                "author_source": author_source(cats, em.get("creator")),
                "categories": cats,
                "source_url": f"https://bn.wikisource.org/wiki/{title.replace(' ', '_')}",
                "license": em.get("rights"),
                "file": {"format": "epub", "filename": fn, "size_bytes": len(body),
                         "sha256": sha, "wsexport_url": wurl},
            })
            if author:
                authors.setdefault(author, []).append(title)
            for c in cats:
                categories.setdefault(c, []).append(title)
            ok += 1
        else:
            fail += 1
            preview = body[:100].decode("utf-8", "replace") if body else "empty"
            failures.append({"pageid": b["pageid"], "title": title, "url": wurl, "error": f"not EPUB: {preview}"})
            print(f"  FAIL [{fail}]: {title} (not EPUB: {preview[:70]})")
        if PROGRESS_EVERY and ((i + 1) % PROGRESS_EVERY == 0 or i + 1 == len(books)):
            print(f"  [{i+1}/{len(books)}] ok={ok} fail={fail} | last: {title[:40]}")
        time.sleep(DELAY)

    manifest = {
        "schema_version": 1,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": "bn.wikisource.org 'ready for readers' via ws-export.wmcloud.org",
        "book_count": len(index),
        "downloaded_ok": ok,
        "downloaded_fail": fail,
        "author_count": len(authors),
        "category_count": len(categories),
        "license": index[0]["license"] if index else None,
        "epub_format": FMT,
        "failures": failures,
    }
    (CAT_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (CAT_DIR / "index.json").write_text(json.dumps({"books": index}, ensure_ascii=False, indent=2), encoding="utf-8")
    (CAT_DIR / "authors.json").write_text(
        json.dumps({"authors": [{"name": k, "books": v} for k, v in sorted(authors.items())]},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    (CAT_DIR / "categories.json").write_text(
        json.dumps({"categories": [{"name": k, "books": v} for k, v in sorted(categories.items())]},
                   ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n=== DONE ===")
    print(f"EPUBs: {ok} ok, {fail} fail | authors: {len(authors)} | categories: {len(categories)}")
    print(f"Catalog -> {CAT_DIR}/  (manifest.json, index.json, authors.json, categories.json)")
    print(f"EPUBs   -> {EPUB_DIR}/")
    if authors:
        print("Top authors:")
        for a, bs in sorted(authors.items(), key=lambda x: -len(x[1]))[:10]:
            print(f"  {a}: {len(bs)} books")

    # GitHub Actions step summary (renders as markdown in the run UI)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("## Bengali Wikisource Catalog Build\n\n")
            f.write(f"| Metric | Value |\n|---|---|\n")
            f.write(f"| Books downloaded | {ok} ok, {fail} fail (of {len(books)}) |\n")
            f.write(f"| Authors | {len(authors)} |\n")
            f.write(f"| Categories | {len(categories)} |\n")
            f.write(f"| License | {manifest['license']} |\n")
            f.write(f"| Generated | {manifest['generated_at']} |\n\n")
            if authors:
                f.write("### Top 10 authors\n\n")
                for a, bs in sorted(authors.items(), key=lambda x: -len(x[1]))[:10]:
                    f.write(f"- {a} ({len(bs)} books)\n")
            if failures:
                f.write(f"\n### Failures ({len(failures)})\n\n")
                for fl in failures[:20]:
                    f.write(f"- {fl['title']}: {fl['error'][:60]}\n")


if __name__ == "__main__":
    main()
