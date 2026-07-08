#!/usr/bin/env python3
"""Small-scale reconnaissance test against bn.wikisource.org MediaWiki API.
Stdlib only (urllib) - no dependencies. Shows what the API actually returns.
Run:  python test_api.py
"""
import sys, json, urllib.request, urllib.parse

# Windows console defaults to cp1252; force UTF-8 so Bengali prints correctly
sys.stdout.reconfigure(encoding="utf-8")

BASE = "https://bn.wikisource.org/w/api.php"
REST = "https://bn.wikisource.org/api/rest_v1"
UA = "BnWikisourceRecon/0.1 (https://github.com/local-test; test@example.com) Python-urllib"


def api_get(params):
    p = {**params, "format": "json", "formatversion": "2"}
    url = BASE + "?" + urllib.parse.urlencode(p)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8")), url


def rest_get(path):
    url = REST + path
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read(), dict(r.headers), url


def hr(t):
    print(f"\n{'=' * 72}\n{t}\n{'=' * 72}")


# 1. SITEINFO -----------------------------------------------------------------
hr("1. SITEINFO - namespaces, statistics, general")
data, url = api_get({"action": "query", "meta": "siteinfo",
                     "siprop": "namespaces|statistics|general"})
q = data["query"]
print(f"URL: {url}")
print("\n--- statistics ---")
print(json.dumps(q["statistics"], ensure_ascii=False, indent=2))
print("\n--- general (selected) ---")
g = q["general"]
for k in ["sitename", "base", "lang", "wikiid", "mainpage", "server"]:
    print(f"  {k}: {g.get(k)}")
print("\n--- namespaces (id: local / canonical  [flags]) ---")
for nid, ns in q["namespaces"].items():
    name = ns.get("name", "")
    canon = ns.get("canonical", "")
    flags = []
    if ns.get("content"):
        flags.append("content")
    if ns.get("subpages"):
        flags.append("subpages")
    flagstr = f"  [{', '.join(flags)}]" if flags else ""
    print(f"  {nid:>5}: {name!r} / {canon!r}{flagstr}")

# 2. READY-FOR-READERS category ----------------------------------------------
hr("2. CATEGORYMEMBERS - বিষয়শ্রেণী:পাঠকের জন্য প্রস্তুত (ready for readers)")
data, url = api_get({"action": "query", "list": "categorymembers",
                     "cmtitle": "বিষয়শ্রেণী:পাঠকের জন্য প্রস্তুত",
                     "cmlimit": 10, "cmprop": "ids|title|type"})
cms = data.get("query", {}).get("categorymembers", [])
print(f"URL: {url}")
print(f"Returned {len(cms)} members. Continue token: {data.get('continue')}")
for cm in cms[:10]:
    print(f"  ns={cm.get('ns')} pageid={cm.get('pageid')} "
          f"type={cm.get('type')} title={cm.get('title')}")

# pick a real "ready" book from the category, else fallback
test_book = None
for cm in cms:
    if cm.get("ns") == 0 and cm.get("type") == "page":
        test_book = cm["title"]
        break
if not test_book:
    test_book = "বড়দিদি"  # fallback known book
print(f"\n>>> Test book selected: {test_book!r}")

# 3. RAW WIKITEXT via prop=revisions -----------------------------------------
hr(f"3. RAW WIKITEXT - prop=revisions for {test_book}")
data, url = api_get({"action": "query", "prop": "revisions",
                     "titles": test_book, "rvslots": "main",
                     "rvprop": "content|timestamp|ids|size"})
print(f"URL: {url}")
pages = data.get("query", {}).get("pages", [])
for pg in pages:
    print(f"  pageid={pg.get('pageid')} ns={pg.get('ns')} title={pg.get('title')}")
    if "missing" in pg:
        print("  (page missing!)")
        continue
    for rev in pg.get("revisions", []):
        # formatversion=2 + rvslots=main -> content at slots.main.content
        slots = rev.get("slots", {})
        content = slots.get("main", {}).get("content", "") if slots else rev.get("content", "")
        print(f"  revid={rev.get('revid')} parentid={rev.get('parentid')} "
              f"timestamp={rev.get('timestamp')} size={rev.get('size')}")
        print(f"  wikitext length: {len(content)} chars")
        preview = content[:600].replace("\n", "\n    ")
        print(f"  wikitext preview:\n    {preview}")

# 4. PARSE - rendered HTML + wikitext ---------------------------------------
hr(f"4. PARSE - action=parse for {test_book}")
data, url = api_get({"action": "parse", "page": test_book,
                     "prop": "text|wikitext|revid|displaytitle|categories"})
print(f"URL: {url}")
p = data.get("parse", {})
print(f"  title={p.get('title')} revid={p.get('revid')} "
      f"displaytitle={p.get('displaytitle')}")
html = p.get("text", "")
if isinstance(html, dict):
    html = html.get("*", "")
wikitext = p.get("wikitext", "")
if isinstance(wikitext, dict):
    wikitext = wikitext.get("*", "")
print(f"  HTML length: {len(html)} chars")
print(f"  HTML preview (first 400 chars):\n    {html[:400]!r}")
print(f"  wikitext length: {len(wikitext)} chars")
cats = p.get("categories", [])
print(f"  categories ({len(cats)}): {[c.get('category') for c in cats[:12]]}")

# save rendered HTML for a possible EPUB conversion test
htmlfile = "test_book_rendered.html"
with open(htmlfile, "w", encoding="utf-8") as f:
    f.write("<!DOCTYPE html><html><head><meta charset='utf-8'>"
            f"<title>{test_book}</title></head><body>"
            f"<h1>{test_book}</h1>{html}</body></html>")
print(f"  -> saved rendered HTML to {htmlfile} ({len(html)} chars body)")

# 5. RECENT CHANGES ----------------------------------------------------------
hr("5. RECENTCHANGES - last 5 in main namespace")
data, url = api_get({"action": "query", "list": "recentchanges",
                     "rcnamespace": 0,
                     "rcprop": "title|ids|timestamp|user|comment|sizes",
                     "rclimit": 5})
print(f"URL: {url}")
for rc in data.get("query", {}).get("recentchanges", []):
    delta = (rc.get("newlen", 0) - rc.get("oldlen", 0))
    print(f"  {rc.get('timestamp')} revid={rc.get('revid')} "
          f"{rc.get('title')} (by {rc.get('user')}, {delta:+d} bytes) "
          f"rcid={rc.get('rcid')}")
print(f"  continue: {data.get('continue')}")

# 6. ALLPAGES sample ---------------------------------------------------------
hr("6. ALLPAGES - first 5 in main namespace")
data, url = api_get({"action": "query", "list": "allpages",
                     "apnamespace": 0, "aplimit": 5})
print(f"URL: {url}")
for ap in data.get("query", {}).get("allpages", []):
    print(f"  pageid={ap.get('pageid')} ns={ap.get('ns')} title={ap.get('title')}")
print(f"  continue: {data.get('continue')}")

# 7. REST page/summary -------------------------------------------------------
hr(f"7. REST page/summary for {test_book}")
enc = urllib.parse.quote(test_book, safe="")
try:
    body, headers, url = rest_get(f"/page/summary/{enc}")
    print(f"URL: {url}")
    print(f"Content-Type: {headers.get('Content-Type')}")
    print(f"ETag: {headers.get('ETag')}")
    s = json.loads(body.decode("utf-8"))
    print(json.dumps(s, ensure_ascii=False, indent=2)[:1500])
except Exception as e:
    print(f"  ERROR: {e}")

# 8. REST page/html - size + headers only -----------------------------------
hr(f"8. REST page/html for {test_book} (size + headers only)")
try:
    body, headers, url = rest_get(f"/page/html/{enc}")
    print(f"URL: {url}")
    print(f"Content-Type: {headers.get('Content-Type')}")
    print(f"ETag: {headers.get('ETag')}")
    print(f"Last-Modified: {headers.get('Last-Modified')}")
    print(f"Body size: {len(body)} bytes ({len(body)/1024:.1f} KB)")
    with open("test_book_rest.html", "wb") as f:
        f.write(body)
    print("  -> saved to test_book_rest.html")
except Exception as e:
    print(f"  ERROR: {e}")

print("\n\nDONE. Files written: test_book_rendered.html, test_book_rest.html")
