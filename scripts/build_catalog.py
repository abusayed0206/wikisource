#!/usr/bin/env python3
"""Build the Bengali Wikisource EPUB catalog (v3 schema).

Pipeline (Action 1):
  1. Enumerate the "ready for readers" category.
  2. For each book, use `action=parse` to get categories, properties, and HTML.
  3. Scrape structured data (author, year, photo, wikidata, proofread status) from `wikisource-header-template`.
  4. Download author photos to `output/authors/`.
  5. Download each EPUB from WSexport via curl; if that fails, keep the copy that is live on R2.
  6. For each unique author, parse their Author namespace page for bio data (birth/death, occupations).
  7. Add publishing details, author years and English names from Wikidata.
  8. Save a cover for each book: the first page of its scan that is not blank.
  9. Emit v3 catalog JSONs, plus one details/{id}.json per book (chapters, preview).
"""
import sys, json, urllib.request, urllib.parse, zipfile, hashlib, re, time, os, io, pathlib, subprocess, tempfile
from bs4 import BeautifulSoup
from PIL import Image

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

API = "https://bn.wikisource.org/w/api.php"
WSEXPORT = "https://ws-export.wmcloud.org/"
LIVE = "https://bdlit.sayed.app"
WIKIDATA = "https://www.wikidata.org/w/api.php"
COMMONS = "https://commons.wikimedia.org/w/api.php"
UA = "BnWsExport/1.0 (https://github.com/abusayed0206; hello@sayed.app)"
READY_CAT = "বিষয়শ্রেণী:পাঠকের জন্য প্রস্তুত"

OUT = pathlib.Path("output")
EPUB_DIR = OUT / "epubs"
CAT_DIR = OUT / "catalog"
AUTHORS_DIR = OUT / "authors"
DETAILS_DIR = OUT / "details"
COVERS_DIR = OUT / "covers"

LIMIT = int(os.environ.get("EPUB_LIMIT", "0"))
FMT = os.environ.get("EPUB_FORMAT", "epub-3")
DELAY = float(os.environ.get("WS_DELAY", "1"))
PROGRESS_EVERY = int(os.environ.get("PROGRESS_EVERY", "1"))

BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
EN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
PUBLIC_DOMAIN = re.compile(r"পাবলিক ডোমেইন|^PD-")
# Categories that name an author, year, licence, contest, award or maintenance task, not a genre.
NOT_GENRE = re.compile(r"(রচিত|অনূদিত|সম্পাদিত|প্রকাশিত|ভুক্ত রচনা|পুরস্কারপ্রাপ্ত)$|পাবলিক ডোমেইন|কমন্স|[A-Za-z]|পাতা|^(নির্বাচিত|বাংলা সাহিত্য)$")

def api(params, url=API):
    p = {**params, "format": "json", "formatversion": "2"}
    data = urllib.parse.urlencode(p).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA})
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

def license_of(categories):
    for c in categories:
        if "কমন্স" in c:
            version = re.search(r"[০-৯]\.[০-৯]", c)
            name = "CC BY-SA" if "অ্যালাইক" in c else "CC BY"
            return f"{name} {version[0].translate(EN_DIGITS)}" if version else name
    pd = [c for c in categories if PUBLIC_DOMAIN.search(c)]
    if any("অনিশ্চিত" in c for c in pd):
        return "Public domain (uncertain)"
    local = {"পাবলিক ডোমেইন ভারত": "Public domain in India", "পাবলিক ডোমেইন বাংলাদেশ": "Public domain in Bangladesh"}
    if any(c not in local for c in pd):
        return "Public domain"
    return local[pd[0]] if pd else None

def extract_metadata(parse_data):
    meta = {
        "author": None, "author_id": None, "author_page": None, "role": "original",
        "translator": None, "translator_id": None, 
        "publish_year": None, "wikidata_id": None, "photo_url": None, 
        "proofread_status": "unknown", "categories": [],
        "license": license_of([c["category"].replace("_", " ") for c in parse_data.get("categories", [])])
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

def reading_text(body):
    """What a reader sees in each chapter: tags with their classes, and the words.

    WSexport stamps every export with the date and its software versions, so two
    files of the same book are never identical.
    """
    chapters = {}
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        for name in z.namelist():
            if re.search(r"/c\d+_[^/]*\.xhtml$", name):
                page = z.read(name).decode("utf-8", "replace")
                page = re.sub(r"(?s)<head.*?</head>|<style.*?</style>", "", page)
                page = re.sub(r"<(/?[\w:]+)([^>]*)>", lambda t: f"<{t[1]} {' '.join(re.findall(r' class=.([^>]*?)[\"/]', t[2]))}>", page)
                chapters[name] = " ".join(page.split())
    return chapters

def load_live(name):
    body, err = fetch(f"{LIVE}/catalog/{name}.json")
    if err:
        # Without the live catalog, a failed download would drop its book from the site.
        raise SystemExit(f"Cannot load live {name}.json: {err}")
    return json.loads(body)[name if name != "index" else "books"]

def previous_meta(book, author):
    """Metadata from the live catalog, for when Wikisource cannot be parsed."""
    keys = ("author", "author_id", "translator", "publish_year", "wikidata_id", "proofread_status", "categories", "license")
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

def book_details(body):
    """Chapter list, word count and opening lines from a WSexport EPUB."""
    chapters, words, previews = [], 0, []
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        names = set(z.namelist())
        nav = next((n for n in names if n.endswith("nav.xhtml")), None)
        toc = BeautifulSoup(z.read(nav), "html.parser").find("nav", id="toc") if nav else None
        for a in toc.find_all("a", href=True) if toc else []:
            href = a["href"].split("#")[0]
            path = nav.removesuffix("nav.xhtml") + urllib.parse.unquote(href)
            if href in ("title.xhtml", "about.xhtml") or path not in names or any(c["href"] == href for c in chapters):
                continue
            chapters.append({"title": a.get_text(" ", strip=True), "href": href})
            soup = BeautifulSoup(z.read(path), "html.parser")
            for tag in soup(["head", "style", "table"]) + soup.find_all(class_=["wikisource-header-template", "pagenum", "reference"]):
                tag.decompose()
            for tag in soup.find_all(["br", "p", "div", "li"]):
                tag.append("\n") if tag.name != "br" else tag.replace_with("\n")
            words += sum(any(ch.isalnum() for ch in w) for w in soup.get_text().split())
            paragraphs = (" ".join(p.get_text().split()) for p in soup.find_all("p"))
            previews.append(next((p for p in paragraphs if len(p) >= 100), None))
    # The first of several pages is the cover and front matter, so look there last.
    preview = next((p for p in previews[1:] + previews[:1] if p), None)
    if preview and len(preview) > 300:
        preview = preview[:300].rsplit(" ", 1)[0] + "…"
    return {"chapters": chapters, "word_count": words, "preview": preview}

def wikidata(ids, props):
    ids, found = sorted(set(ids)), {}
    for i in range(0, len(ids), 50):
        try:
            found.update(api({"action": "wbgetentities", "ids": "|".join(ids[i:i + 50]),
                              "props": props, "languages": "bn|en"}, WIKIDATA)["entities"])
        except Exception as e:
            print(f"Wikidata batch failed, keeping live values: {e!r}")
        time.sleep(DELAY)
    return found

def claims(entity, prop):
    found = [c for c in entity.get("claims", {}).get(prop, [])
             if c["rank"] != "deprecated" and "datavalue" in c["mainsnak"]]
    best = [c for c in found if c["rank"] == "preferred"] or found
    return [c["mainsnak"]["datavalue"]["value"] for c in best]

def label(entity, *languages):
    return next((entity["labels"][l]["value"] for l in languages if l in entity.get("labels", {})), None)

def claim_year(entity, prop):
    for v in claims(entity, prop):
        if v["precision"] >= 9 and v["time"].startswith("+"):
            return str(int(v["time"][1:].split("-")[0])).translate(BN_DIGITS)
    return None

def enrich_books(index, live_books):
    entities = wikidata([b["wikidata_id"] for b in index if b.get("wikidata_id")], "claims")
    refs = {"publisher": "P123", "place": "P291"}
    names = wikidata([v["id"] for e in entities.values() for p in refs.values() for v in claims(e, p)], "labels")
    for b in index:
        entity, live = entities.get(b.get("wikidata_id")), live_books.get(b["id"], {})
        if entity is None:
            fields = {k: live.get(k) for k in ("publisher", "place", "scan_url", "index_url")}
        else:
            fields = {}
            for key, prop in refs.items():
                ids = [v["id"] for v in claims(entity, prop)]
                fields[key] = (", ".join(filter(None, (label(names[i], "bn", "en") for i in ids)))
                               if all(i in names for i in ids) else live.get(key))
            scan = claims(entity, "P996")
            fields["scan_url"] = scan and "https://commons.wikimedia.org/wiki/File:" + urllib.parse.quote(scan[0].replace(" ", "_"))
            fields["index_url"] = next(iter(claims(entity, "P1957")), None)
        b.update({k: v for k, v in fields.items() if v})

def enrich_authors(authors, live_authors):
    entities = wikidata([a["wikidata_id"] for a in authors if a["wikidata_id"]], "claims|labels")
    for a in authors:
        entity, live = entities.get(a["wikidata_id"]), live_authors.get(a["id"], {})
        if entity is None:
            found = {k: live.get(k) for k in ("birth_year", "death_year", "name_en")}
        else:
            found = {"birth_year": claim_year(entity, "P569"), "death_year": claim_year(entity, "P570"),
                     "name_en": label(entity, "en")}
        for k, v in found.items():
            a[k] = a.get(k) or v

def has_print(image):
    """True when a scanned page shows more than bare paper or a library stamp."""
    w, h = image.size
    page = image.convert("L").crop((w // 10, h // 12, w - w // 10, h - h // 12)).resize((120, 180))
    px = list(page.getdata())
    paper = sorted(px)[len(px) * 3 // 4]
    ink = [i for i, v in enumerate(px) if v < paper - 45]
    # Printing is spread over several bands of the page; a stamp or a smudge sits in one or two.
    return len(ink) > len(px) * 0.012 and len({i // (120 * 18) for i in ink}) >= 4

def scan_pages(names, page):
    """Commons thumbnail URL of one page for each file name."""
    found = {}
    for i in range(0, len(names), 50):
        try:
            result = api({"action": "query", "titles": "|".join("File:" + n for n in names[i:i + 50]), "prop": "imageinfo",
                          "iiprop": "url", "iiurlwidth": "500", "iiurlparam": f"page{page}-500px"}, COMMONS)
            for p in result["query"]["pages"]:
                info = (p.get("imageinfo") or [{}])[0]
                if info.get("thumburl"):
                    found[p["title"].split(":", 1)[1]] = info["thumburl"]
        except Exception as e:
            print(f"Commons batch failed: {e!r}")
        time.sleep(DELAY)
    return found

def add_covers(index, live_books):
    """Set book["cover"] to [width, height] and save covers/{id}.webp for books that have no cover online yet."""
    todo = {}
    for b in index:
        live = live_books.get(b["id"], {})
        if live.get("cover") and live.get("scan_url") == b.get("scan_url"):
            b["cover"] = live["cover"]
        elif b.get("scan_url", "").lower().endswith((".pdf", ".djvu")):
            todo[urllib.parse.unquote(b["scan_url"].split("File:", 1)[1]).replace("_", " ")] = b
    for page in range(1, 6):
        for name, url in scan_pages(list(todo), page).items():
            body, err = fetch(url)
            time.sleep(DELAY)
            try:
                image = Image.open(io.BytesIO(body)).convert("RGB")
            except Exception:
                print(f"  No page {page} for {name}: {err}")
                continue
            if name in todo and has_print(image):
                b = todo.pop(name)
                image.thumbnail((500, 900))
                image.save(COVERS_DIR / f"{b['id']}.webp", quality=72)
                b["cover"] = list(image.size)
        print(f"  Page {page}: {len(todo)} books still without a cover")


def main():
    EPUB_DIR.mkdir(parents=True, exist_ok=True)
    CAT_DIR.mkdir(parents=True, exist_ok=True)
    AUTHORS_DIR.mkdir(parents=True, exist_ok=True)
    DETAILS_DIR.mkdir(parents=True, exist_ok=True)
    COVERS_DIR.mkdir(parents=True, exist_ok=True)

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
    ok = fail = unchanged = 0
    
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
            if ok == 0 and fail >= 20:
                # WSexport sometimes refuses a whole runner. Another run gets another address.
                raise SystemExit("The first 20 downloads all failed: stopping, nothing is published")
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
            if live and live["sha256"] != hashlib.sha256(body).hexdigest():
                # Apps reset a book when its checksum changes, so keep the file when its text did not.
                old, live_err = fetch_epub(f"{LIVE}/books/{pageid}.epub?v={live['sha256'][:16]}")
                if not live_err and reading_text(old) == reading_text(body):
                    body = old
                    unchanged += 1
        
        sha = hashlib.sha256(body).hexdigest()
        fn = f"{pageid}.epub"
        (EPUB_DIR / fn).write_bytes(body)
        size_bytes = len(body)
        details = book_details(body)
        (DETAILS_DIR / f"{pageid}.json").write_text(json.dumps({"id": str(pageid), **details}, ensure_ascii=False), encoding="utf-8")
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
            "genres": [c for c in meta["categories"] if not NOT_GENRE.search(c)],
            "word_count": details["word_count"],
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
        if meta["license"]:
            book_record["license"] = meta["license"]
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

    print("\n=== Adding Wikidata details ===")
    enrich_books(index, live_books)
    enrich_authors(authors_map.values(), live_authors)

    print("\n=== Saving covers ===")
    add_covers(index, live_books)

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
    print(f"EPUBs: {ok} ok ({unchanged} unchanged), {fail} fail | authors: {len(authors_map)} | categories: {len(categories_map)}")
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
