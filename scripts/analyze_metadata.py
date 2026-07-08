#!/usr/bin/env python3
"""Analyze the 'ready for readers' category page + random book pages to discover
metadata available in the wikisource-header-template (publish year, translator,
author photo, etc.) for enriching the catalog JSON."""
import sys, json, urllib.request, urllib.parse, re, random

sys.stdout.reconfigure(encoding="utf-8")
API = "https://bn.wikisource.org/w/api.php"
UA = "BnWsAnalyze/1.0 (https://github.com/abusayed0206; hello@sayed.app)"
READY = "বিষয়শ্রেণী:পাঠকের জন্য প্রস্তুত"


def api(params):
    p = {**params, "format": "json", "formatversion": "2"}
    data = urllib.parse.urlencode(p).encode()
    req = urllib.request.Request(API, data=data, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def strip_tags(s):
    s = re.sub(r"<[^>]+>", "\n", s)
    s = re.sub(r"\n+", "\n", s).strip()
    return s


# 1. Category page raw HTML (the 200/page web listing) ----------------------
print("=" * 70)
print("1. CATEGORY PAGE RAW HTML (web listing, 200/page)")
print("=" * 70)
caturl = "https://bn.wikisource.org/wiki/" + urllib.parse.quote(READY, safe="")
try:
    req = urllib.request.Request(caturl, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        html = r.read().decode("utf-8", "replace")
    print(f"  fetched OK, {len(html)} chars")
    # book links = /wiki/Title where Title isn't a namespace page
    links = set(re.findall(r'href="/wiki/([^":#]+)"', html))
    ns_prefixes = ("বিষয়শ্রেণী", "চিত্র", "উইকিসংকলন", "ফাইল", "টেমপ্লেট",
                   "সাহায্য", "বিশেষ", "ব্যবহারকারী", "লেখক", "নির্ঘণ্ট", "পাতা", "রচনা")
    book_links = [l for l in links if not l.startswith(ns_prefixes) and len(l) > 1]
    print(f"  distinct book links on page 1: {len(book_links)}")
    print(f"  sample: {book_links[:3]}")
    has_next = bool(re.search(r'(next|পরবর্তী|→)', html, re.I))
    print(f"  has next-page link: {has_next}")
except Exception as e:
    print(f"  raw HTML fetch failed: {e}")
    print("  (the API gives 500/page instead — see below)")

# 2. Enumerate via API -------------------------------------------------------
print("\n" + "=" * 70)
print("2. ENUMERATE 'ready for readers' (API)")
print("=" * 70)
books, cont = [], {}
while True:
    params = {"action": "query", "list": "categorymembers", "cmtitle": READY,
              "cmlimit": "max", "cmprop": "ids|title", "cmnamespace": "0"}
    params.update(cont)
    data = api(params)
    for cm in data.get("query", {}).get("categorymembers", []):
        if cm.get("ns") == 0:
            books.append(cm["title"])
    cont = data.get("continue", {})
    if not cont:
        break
print(f"  total books: {len(books)}")

# 3. Analyze random books' header-template metadata --------------------------
sample = random.sample(books, min(5, len(books)))
# include one known book for reference
known = "৮০ দিনে ভূপ্রদক্ষিণ"
if known in books and known not in sample:
    sample.insert(0, known)
print(f"\n{'=' * 70}")
print(f"3. HEADER-TEMPLATE METADATA ({len(sample)} books)")
print("=" * 70)

header_variants = ["wikisource-header-template", "ws-header", "headertemplate",
                   "header-template", "prp-header", "ws_header"]

for title in sample:
    print(f"\n----- {title} -----")
    data = api({"action": "parse", "page": title, "prop": "text|revid"})
    html = data.get("parse", {}).get("text", "")
    if isinstance(html, dict):
        html = html.get("*", "")
    print(f"  rendered HTML: {len(html)} chars, revid={data.get('parse',{}).get('revid')}")

    # discover all class names containing 'header'
    classes = set(re.findall(r'class="([^"]*header[^"]*)"', html, re.I))
    print(f"  classes with 'header': {classes or '(none)'}")

    # find the header template block
    idx = -1
    matched = None
    for v in header_variants:
        i = html.find(v)
        if i >= 0:
            idx, matched = i, v
            break
    if idx >= 0:
        chunk = html[idx:idx + 3000]
        text = strip_tags(chunk)
        print(f"  HEADER TEMPLATE (matched '{matched}', text):")
        for line in text.split("\n")[:15]:
            if line.strip():
                print(f"    {line.strip()[:90]}")
    else:
        print("  (no header-template class found)")

    # images (author photo / cover / illustrations)
    imgs = list(set(re.findall(r'src="(https://upload\.wikimedia[^"]+)"', html)))
    print(f"  images: {len(imgs)}")
    for img in imgs[:3]:
        print(f"    {img[:100]}")

    # year patterns (western + Bengali digits, with era markers)
    years = re.findall(r'(\d{4}|[০-৯]{4})\s*(?:খ্রিস্টাব্দ|সাল|খ্রি\.)?', html)
    print(f"  year candidates: {list(dict.fromkeys(years))[:6]}")

    # author/translator namespace links
    author_links = re.findall(r'/wiki/(লেখক:[^"]+)', html)
    print(f"  লেখক: (author) links: {author_links[:3]}")
    translator_hit = bool(re.search(r'অনুবাদক|অনূদিত', html))
    print(f"  has translator text (অনুবাদক/অনূদিত): {translator_hit}")

print("\n" + "=" * 70)
print("DONE")
print("=" * 70)
