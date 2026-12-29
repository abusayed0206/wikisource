#!/usr/bin/env python3
"""Build the Bengali Wikisource EPUB catalog (v3 schema).

Pipeline (Action 1):
  1. Enumerate the "ready for readers" category.
  2. For each book, use `action=parse` to get categories, properties, and HTML.
  3. Scrape structured data (author, year, photo, wikidata, proofread status) from `wikisource-header-template`.
  4. Download author photos to `output/authors/`.
  5. Download each EPUB from WSexport via curl; if that fails, keep the copy that is live on R2.
  6. For each unique author, parse their Author namespace page for bio data (birth/death, occupations).
  7. Emit v3 catalog JSONs.
"""
import sys, json, urllib.request, urllib.parse, zipfile, hashlib, re, time, os, io, pathlib, subprocess, tempfile
from bs4 import BeautifulSoup

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

API = "https://bn.wikisource.org/w/api.php"
WSEXPORT = "https://ws-export.wmcloud.org/"
LIVE = "https://bdlit.sayed.app"
UA = "BnWsExport/1.0 (https://github.com/abusayed0206; hello@sayed.app)"
READY_CAT = "বিষয়শ্রেণী:পাঠকের জন্য প্রস্তুত"

OUT = pathlib.Path("output")
EPUB_DIR = OUT / "epubs"
CAT_DIR = OUT / "catalog"
AUTHORS_DIR = OUT / "authors"

LIMIT = int(os.environ.get("EPUB_LIMIT", "0"))
FMT = os.environ.get("EPUB_FORMAT", "epub-3")
DELAY = float(os.environ.get("WS_DELAY", "1"))
PROGRESS_EVERY = int(os.environ.get("PROGRESS_EVERY", "1"))

def api(params):
    p = {**params, "format": "json", "formatversion": "2"}
    data = urllib.parse.urlencode(p).encode("utf-8")
    req = urllib.request.Request(API, data=data, headers={"User-Agent": UA})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            if attempt < 4:
                sleep_time = 5 * (2 ** attempt)
                code = getattr(e, "code", str(e))
                print(f"API Error ({code}) for {params.get('action')}. Retrying in {sleep_time}s...")
                time.sleep(sleep_time)
            else:
                raise

def enumerate_ready():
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

def parse_book(title):
    try:
        data = api({"action": "parse", "page": title, "prop": "text|categories|properties|revid"})
        return data.get("parse", {})
    except Exception as e:
        print(f"Error parsing {title}: {e}")
        return {}

def extract_metadata(parse_data):
    meta = {
        "author": None, "author_id": None, "author_page": None, "role": "original",
        "translator": None, "translator_id": None, 
        "publish_year": None, "wikidata_id": None, "photo_url": None, 
        "proofread_status": "unknown", "categories": []
    }
    
    # Categories (filter hidden)
    for c in parse_data.get("categories", []):
        if not c.get("hidden"):
            meta["categories"].append(c["category"].replace("_", " "))
            
    # Properties (wikidata and badges)
    props = parse_data.get("properties", {})
    if isinstance(props, list):
        props = {p.get("name"): p.get("*") for p in props if isinstance(p, dict)}
        
    if isinstance(props, dict):
        meta["wikidata_id"] = props.get("wikibase_item")
        if "wikibase-badge-Q20748092" in props:
            meta["proofread_status"] = "validated"
        elif "wikibase-badge-Q20748093" in props:
            meta["proofread_status"] = "proofread"
            
    # HTML Parsing
    html = parse_data.get("text", "")
    if html:
        soup = BeautifulSoup(html, "html.parser")
        header = soup.find("div", class_="wikisource-header-template")
        if header:
            if not meta["wikidata_id"] and header.get("itemid"):
                meta["wikidata_id"] = header["itemid"].split("/")[-1]
                
            author_span = header.find("span", itemprop="author")
            if author_span:
                a_tag = author_span.find("a")
                if a_tag:
                    meta["author"] = a_tag.get_text(strip=True)
                    meta["author_page"] = "https://bn.wikisource.org" + a_tag.get("href", "")
                if author_span.get("itemid"):
                    meta["author_id"] = author_span["itemid"].split("/")[-1]
                    
            translator_span = header.find("span", itemprop="translator")
            if translator_span:
                a_tag = translator_span.find("a")
                if a_tag:
                    meta["translator"] = a_tag.get_text(strip=True)
                if translator_span.get("itemid"):
                    meta["translator_id"] = translator_span["itemid"].split("/")[-1]
                    
            time_tag = header.find("time", itemprop="datePublished")
            if time_tag:
                meta["publish_year"] = time_tag.get_text(strip=True)
                
            photo_span = header.find("span", class_="photo")
            if photo_span:
                img = photo_span.find("img")
                if img and img.get("src"):
                    src = img["src"]
                    if src.startswith("//"): src = "https:" + src
                    src = src.split("?")[0]
                    meta["photo_url"] = src
                    
            if not meta["author"] and meta["translator"]:
                meta["author"] = meta["translator"]
                meta["author_id"] = meta["translator_id"]
                meta["role"] = "translator"
                
    return meta

def parse_author(author_name):
    title = f"লেখক:{author_name.replace(' ', '_')}"
    try:
        data = api({"action": "parse", "page": title, "prop": "categories|properties|iwlinks"})
        return data.get("parse", {})
    except Exception as e:
        print(f"Error parsing author {title}: {e}")
        return {}

def extract_author_metadata(parse_data):
    meta = {
        "default_sort": None,
        "birth_year": None,
        "death_year": None,
        "occupations": [],
        "wikipedia_url": None
    }
    if not parse_data: return meta
    
    props = parse_data.get("properties", {})
    if isinstance(props, list):
        props = {p.get("name"): p.get("*") for p in props if isinstance(p, dict)}
    if isinstance(props, dict):
        meta["default_sort"] = props.get("defaultsort")
    
    for c in parse_data.get("categories", []):
        if c.get("hidden"): continue
        cat = c["category"].replace("_", " ")
        if " খ্রিস্টাব্দে জন্ম" in cat or "-এ জন্ম" in cat or " খ্রিষ্টাব্দে জন্ম" in cat:
            meta["birth_year"] = cat.split(" ")[0].split("-")[0]
        elif " খ্রিস্টাব্দে মৃত্যু" in cat or "-এ মৃত্যু" in cat or " খ্রিষ্টাব্দে মৃত্যু" in cat:
            meta["death_year"] = cat.split(" ")[0].split("-")[0]
        elif not any(x in cat for x in ["লেখক", "উইকিউপাত্ত", "পাবলিক ডোমেইন", "Pages using"]):
            meta["occupations"].append(cat)
            
    for iw in parse_data.get("iwlinks", []):
        url = iw.get("url", "")
        if "wikipedia.org/wiki/" in url and not url.endswith("পাবলিক_ডোমেইন") and "List_of_countries" not in url:
            meta["wikipedia_url"] = url
            break
            
    return meta

def download_photo(url, filename):
    filepath = AUTHORS_DIR / filename
    if filepath.exists() or not url: return
    for attempt in range(5):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                filepath.write_bytes(r.read())
            return
        except Exception as e:
            if attempt < 4:
                sleep_time = 5 * (2 ** attempt)
                code = getattr(e, "code", str(e))
                print(f"Photo download Error ({code}). Retrying in {sleep_time}s...")
                time.sleep(sleep_time)
            else:
                print(f"Failed to download photo {url}: {e}")

def fetch(url):
    fd, tmp = tempfile.mkstemp()
    os.close(fd)
    try:
        r = subprocess.run(
            ["curl", "-sS", "-L", "--fail", "--retry", "5", "--retry-delay", "5", "--retry-all-errors", "-A", UA, "--max-time", "180", "-o", tmp, url],
            capture_output=True, timeout=200)
        if r.returncode != 0:
            return b"", f"curl rc={r.returncode}: {r.stderr.decode('utf-8','replace')[-120:].strip()}"
        return pathlib.Path(tmp).read_bytes(), None
    except Exception as e:
        return b"", repr(e)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass

def is_epub(body):
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            return z.testzip() is None and any(n.endswith(".opf") for n in z.namelist())
    except Exception:
        return False

def fetch_epub(url):
    body, err = fetch(url)
    if not err and not is_epub(body):
        err = f"not a valid EPUB ({len(body)} bytes)"
    return (b"", err) if err else (body, None)

def load_live(name):
    body, err = fetch(f"{LIVE}/catalog/{name}.json")
    if err:
        # Without the live catalog, a failed download would drop its book from the site.
        raise SystemExit(f"Cannot load live {name}.json: {err}")
    return json.loads(body)[name if name != "index" else "books"]

def previous_meta(book, author):
    """Metadata from the live catalog, for when Wikisource cannot be parsed."""
    keys = ("author", "author_id", "translator", "publish_year", "wikidata_id", "proofread_status", "categories")
    return {**extract_metadata({}), **{k: book[k] for k in keys if k in book},
            "author_page": author.get("author_page")}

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
    AUTHORS_DIR.mkdir(parents=True, exist_ok=True)

    live_books = {b["id"]: b for b in load_live("index")}
    live_authors = {a["id"]: a for a in load_live("authors")}
    print(f"Live catalog: {len(live_books)} books")

    print("=== Enumerating 'ready for readers' books ===")
    books = enumerate_ready()
    print(f"Found {len(books)} books")
    if LIMIT and LIMIT > 0:
        books = books[:LIMIT]
        print(f"EPUB_LIMIT={LIMIT} -> processing {len(books)} books")

    print(f"=== Processing {len(books)} books (parse + epub + photo) ===")
    
    index, authors_map, categories_map, failures = [], {}, {}, []
    ok = fail = 0
    
    for i, b in enumerate(books):
        title = b["title"]
        pageid = b["pageid"]
        
        live = live_books.get(str(pageid))
        live_author = live_authors.get(live.get("author_id"), {}) if live else {}
        
        parse_data = parse_book(title)
        if parse_data:
            current_revid = parse_data.get("revid")
            meta = extract_metadata(parse_data)
        elif live:
            current_revid = live["revid"]
            meta = previous_meta(live, live_author)
        else:
            fail += 1
            failures.append({"pageid": pageid, "title": title, "error": "parse_failed"})
            continue
        
        enc = urllib.parse.quote(title, safe="")
        body, err = fetch_epub(f"{WSEXPORT}?format={FMT}&lang=bn&page={enc}")
        if err:
            fail += 1
            failures.append({"pageid": pageid, "title": title, "error": err})
            print(f"  Download failed for {title}: {err}")
            if not live:
                continue
            body, live_err = fetch_epub(f"{LIVE}/books/{pageid}.epub")
            if live_err:
                print(f"  Live copy unusable too: {live_err}")
                continue
            current_revid = live["revid"]
            print("  Kept the live copy")
        else:
            ok += 1
        
        sha = hashlib.sha256(body).hexdigest()
        fn = f"{pageid}.epub"
        (EPUB_DIR / fn).write_bytes(body)
        size_bytes = len(body)
        em = epub_meta(body)
        if not meta["author"]:
            meta["author"] = em.get("creator")
            meta["author_id"] = "unknown"
            
        photo_file = None
        if meta["author_id"] and meta["photo_url"]:
            photo_file = f"authors/{meta['author_id']}.jpg"
            download_photo(meta["photo_url"], f"{meta['author_id']}.jpg")
        elif not parse_data:
            photo_file = live_author.get("photo")
            
        book_record = {
            "id": str(pageid),
            "title": title,
            "revid": current_revid,
            "proofread_status": meta["proofread_status"],
            "categories": meta["categories"],
            "size_bytes": size_bytes,
            "sha256": sha,
            "download_url": f"{WSEXPORT}?format={{format}}&lang=bn&page={enc}"
        }
        
        if meta["author_id"] and meta["author_id"] != "unknown":
            book_record["author_id"] = meta["author_id"]
        if meta["author"]:
            book_record["author"] = meta["author"]
        if meta["translator"]:
            book_record["translator"] = meta["translator"]
        if meta["publish_year"]:
            book_record["publish_year"] = meta["publish_year"]
        if meta["wikidata_id"]:
            book_record["wikidata_id"] = meta["wikidata_id"]
            
        index.append(book_record)
        
        if meta["author"]:
            aid = meta["author_id"] or meta["author"]
            if aid not in authors_map:
                authors_map[aid] = {
                    "id": meta["author_id"] if meta["author_id"] != "unknown" else None,
                    "name": meta["author"],
                    "default_sort": None,
                    "birth_year": None,
                    "death_year": None,
                    "occupations": [],
                    "wikipedia_url": None,
                    "wikidata_id": meta["author_id"] if (meta["author_id"] and meta["author_id"].startswith("Q")) else None,
                    "author_page": meta["author_page"],
                    "photo": photo_file,
                    "book_ids": []
                }
            if str(pageid) not in authors_map[aid]["book_ids"]:
                authors_map[aid]["book_ids"].append(str(pageid))
            
        for c in meta["categories"]:
            if c not in categories_map:
                categories_map[c] = {"name": c, "book_ids": []}
            if str(pageid) not in categories_map[c]["book_ids"]:
                categories_map[c]["book_ids"].append(str(pageid))
            
        if PROGRESS_EVERY and ((i + 1) % PROGRESS_EVERY == 0 or i + 1 == len(books)):
            print(f"  [{i+1}/{len(books)}] ok={ok} fail={fail} | last: {title[:40]}")
        time.sleep(DELAY)

    # The release deploys itself, so stop here if the crawl lost a large part of the library.
    if not LIMIT and len(index) < 0.9 * len(live_books):
        raise SystemExit(f"Only {len(index)} books, live has {len(live_books)}: not publishing")

    print(f"\n=== Enriching {len(authors_map)} authors (Schema v3) ===")
    for i, (aid, ainfo) in enumerate(authors_map.items()):
        if not ainfo["name"] or ainfo["name"] == "অজ্ঞাত লেখক": continue
        
        aparse = parse_author(ainfo["name"])
        ameta = extract_author_metadata(aparse)
        
        ainfo["default_sort"] = ameta["default_sort"]
        ainfo["birth_year"] = ameta["birth_year"]
        ainfo["death_year"] = ameta["death_year"]
        ainfo["occupations"] = ameta["occupations"]
        ainfo["wikipedia_url"] = ameta["wikipedia_url"]
        
        if PROGRESS_EVERY and ((i + 1) % PROGRESS_EVERY == 0 or i + 1 == len(authors_map)):
            print(f"  Author [{i+1}/{len(authors_map)}]: {ainfo['name']}")
        time.sleep(DELAY)

    manifest = {
        "schema_version": 3,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": "bn.wikisource.org 'ready for readers' via ws-export.wmcloud.org",
        "book_count": len(index),
        "downloaded_ok": ok,
        "downloaded_fail": fail,
        "author_count": len(authors_map),
        "category_count": len(categories_map),
        "license": "Creative Commons BY-SA 3.0",
        "epub_format": FMT,
        "failures": failures,
    }
    
    (CAT_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (CAT_DIR / "index.json").write_text(json.dumps({"books": index}, ensure_ascii=False, indent=2), encoding="utf-8")
    
    authors_list = list(authors_map.values())
    authors_list.sort(key=lambda x: x["default_sort"] or x["name"] or "")
    (CAT_DIR / "authors.json").write_text(json.dumps({"authors": authors_list}, ensure_ascii=False, indent=2), encoding="utf-8")
    
    categories_list = list(categories_map.values())
    categories_list.sort(key=lambda x: x["name"])
    (CAT_DIR / "categories.json").write_text(json.dumps({"categories": categories_list}, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n=== DONE ===")
    print(f"EPUBs: {ok} ok, {fail} fail | authors: {len(authors_map)} | categories: {len(categories_map)}")
    print(f"Catalog -> {CAT_DIR}/  (manifest.json, index.json, authors.json, categories.json)")
    print(f"EPUBs   -> {EPUB_DIR}/")
    print(f"Photos  -> {AUTHORS_DIR}/")

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("## Bengali Wikisource Catalog Build (v3)\n\n")
            f.write(f"| Metric | Value |\n|---|---|\n")
            f.write(f"| Books downloaded | {ok} ok, {fail} fail (of {len(books)}) |\n")
            f.write(f"| Authors | {len(authors_map)} |\n")
            f.write(f"| Categories | {len(categories_map)} |\n")
            f.write(f"| License | {manifest['license']} |\n")
            f.write(f"| Generated | {manifest['generated_at']} |\n\n")
            if failures:
                f.write(f"\n### Failures ({len(failures)})\n\n")
                for fl in failures[:20]:
                    f.write(f"- {fl['title']}: {fl['error'][:60]}\n")

if __name__ == "__main__":
    main()
