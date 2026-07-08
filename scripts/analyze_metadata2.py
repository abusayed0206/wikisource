#!/usr/bin/env python3
"""Deep analysis v2: category-page sorting/pagination + 6 random books'
wikisource-header-template parsed correctly field-by-field (BeautifulSoup)."""
import sys, json, urllib.request, urllib.parse, re, random
sys.stdout.reconfigure(encoding="utf-8")
from bs4 import BeautifulSoup

API = "https://bn.wikisource.org/w/api.php"
UA = "BnWsAnalyze/1.0 (https://github.com/abusayed0206; hello@sayed.app)"
READY = "বিষয়শ্রেণী:পাঠকের জন্য প্রস্তুত"
BN_DIGITS = "০১২৩৪৫৬৭৮৯"


def api(params):
    p = {**params, "format": "json", "formatversion": "2"}
    data = urllib.parse.urlencode(p).encode()
    req = urllib.request.Request(API, data=data, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def fetch_html(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def bn2w(s):
    return s.translate(str.maketrans(BN_DIGITS, "0123456789"))


# ────────────────────────────────────────────────────────────────────
# 1. CATEGORY PAGE: sorting + pagination (page 1 + next page)
# ────────────────────────────────────────────────────────────────────
print("=" * 72)
print("1. CATEGORY PAGE — sorting & pagination")
print("=" * 72)
caturl = "https://bn.wikisource.org/wiki/" + urllib.parse.quote(READY, safe="")
html1 = fetch_html(caturl)
soup = BeautifulSoup(html1, "html.parser")
mw_pages = soup.find(id="mw-pages") or soup
ns_prefixes = ("বিষয়শ্রেণী", "উইকিসংকলন", "চিত্র", "ফাইল", "টেমপ্লেট", "সাহায্য", "বিশেষ", "ব্যবহারকারী", "লেখক", "নির্ঘণ্ট", "পাতা")
titles = []
for a in mw_pages.find_all("a"):
    href = a.get("href", "")
    t = a.get_text(strip=True)
    if href.startswith("/wiki/") and t and not t.startswith(ns_prefixes) and ":" not in t[:6]:
        titles.append(t)
# dedupe preserving order
seen = set(); titles = [t for t in titles if not (t in seen or seen.add(t))]
print(f"page 1: {len(titles)} book links")
print(f"  first 5 (sort start): {titles[:5]}")
print(f"  last 5  (sort end):   {titles[-5:]}")
# find next-page link
next_link = None
for a in soup.find_all("a"):
    txt = a.get_text(strip=True)
    if "pagefrom=" in a.get("href", "") or "পরবর্তী" in txt or txt.startswith("next"):
        next_link = a.get("href")
        break
print(f"next-page link: {next_link}")
if next_link:
    full = "https://bn.wikisource.org" + next_link
    html2 = fetch_html(full)
    soup2 = BeautifulSoup(html2, "html.parser")
    mw2 = soup2.find(id="mw-pages") or soup2
    t2 = []
    for a in mw2.find_all("a"):
        href = a.get("href", ""); t = a.get_text(strip=True)
        if href.startswith("/wiki/") and t and not t.startswith(ns_prefixes) and ":" not in t[:6]:
            t2.append(t)
    seen2 = set(); t2 = [t for t in t2 if not (t in seen2 or seen2.add(t))]
    print(f"page 2: {len(t2)} book links")
    print(f"  first 5: {t2[:5]}")
    print(f"  last 5:  {t2[-5:]}")
    print(f"  => page1 last == page2 first region? {titles[-1]} -> {t2[0]}")

# ────────────────────────────────────────────────────────────────────
# 2. 6 RANDOM BOOKS — header template, field-by-field
# ────────────────────────────────────────────────────────────────────
print("\n" + "=" * 72)
print("2. HEADER TEMPLATE — 6 random books (BeautifulSoup field parse)")
print("=" * 72)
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
print(f"total books: {len(books)}\n")

sample = random.sample(books, 6)
for i, title in enumerate(sample):
    print(f"----- [{i+1}] {title} -----")
    data = api({"action": "parse", "page": title, "prop": "text"})
    html = data.get("parse", {}).get("text", "")
    if isinstance(html, dict):
        html = html.get("*", "")
    soup = BeautifulSoup(html, "html.parser")
    header = soup.find(class_="wikisource-header-template")
    if not header:
        print("  (no header template found)\n")
        continue
    itemid = header.get("itemid", "")
    qm = re.search(r"(Q\d+)", itemid)
    qid = qm.group(1) if qm else None
    # dump raw structure for the first book only
    if i == 0:
        print(f"  [RAW header HTML, first 1400 chars]:")
        raw = str(header)[:1400].replace("\n", " ")
        print(f"  {raw}\n")
    # extract every sub-element by class
    fields = {}
    for el in header.find_all(True):
        cls = " ".join(el.get("class", []))
        if "headertemplate-" in cls or "subheader" in cls:
            txt = el.get_text(" ", strip=True)
            if txt and cls not in fields:
                fields[cls] = txt
    full_text = header.get_text(" ", strip=True)
    role = "translated (অনূদিত)" if "অনূদিত" in full_text else (
           "edited (সম্পাদিত)" if "সম্পাদিত" in full_text else "original")
    year_bn = re.search(r"[০-৯]{4}", full_text)
    year_w = bn2w(year_bn.group()) if year_bn else None
    print(f"  wikidata_id : {qid}")
    for k, v in fields.items():
        print(f"  {k:28}: {v[:80]}")
    print(f"  role         : {role}")
    print(f"  publish_year : {year_bn.group() if year_bn else None}  ->  {year_w}")
    print()

print("=" * 72)
print("DONE")
print("=" * 72)
