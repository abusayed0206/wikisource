"""Offline self-check: python scripts/test_build_catalog.py"""
import contextlib, hashlib, io, json, os, pathlib, tempfile, zipfile
import build_catalog as bc
from PIL import Image, ImageDraw


def epub(text):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("content.opf", text)
    return buf.getvalue()


def novel(version, text, style="center"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("OPS/content.opf", f"<meta>{version}</meta>")
        z.writestr("OPS/c0_a.xhtml", f'<head><title>{version}</title></head><body data-v="{version}" class="x"><p id="{version}" class="{style}">{text}</p></body>')
    return buf.getvalue()


def claim(value, rank="normal"):
    return {"rank": rank, "mainsnak": {"datavalue": {"value": value}}}


WIKIDATA = {
    "Q10": {"claims": {"P123": [claim({"id": "Q20"})], "P996": [claim("A b.pdf")], "P1957": [claim("index")]}},
    "Q20": {"labels": {"en": {"value": "Press"}}},
    "Q1": {"labels": {"en": {"value": "Name"}}, "claims": {
        "P569": [claim({"time": "+1800-00-00T00:00:00Z", "precision": 7}), claim({"time": "+1861-05-07T00:00:00Z", "precision": 11})],
        "P570": [claim({"time": "+1900-00-00T00:00:00Z", "precision": 9}), claim({"time": "+1941-00-00T00:00:00Z", "precision": 9}, "preferred")]}},
}


def wikidata_up(params, url=None):
    return {"entities": {i: WIKIDATA[i] for i in params["ids"].split("|")}}


def wikidata_down(params, url=None):
    raise OSError("down")


def book(i):
    return {"id": str(i), "title": f"b{i}", "revid": 1, "proofread_status": "validated", "categories": ["c"],
            "author": "A", "author_id": "Q1", "sha256": "0"}


def crawl(live, titles, responses, parse=lambda t: {"revid": 2}, api=wikidata_down):
    """Run main() with the network replaced; returns (index by id, authors, manifest)."""
    responses = {f"{bc.LIVE}/catalog/index.json": json.dumps({"books": live}).encode(),
                 f"{bc.LIVE}/catalog/authors.json": json.dumps(
                     {"authors": [{"id": "Q1", "name": "A", "author_page": "p", "photo": "authors/Q1.jpg"}]}).encode(),
                 **responses}
    bc.fetch = lambda url: (responses[url], None) if url in responses else (b"", "curl rc=22: 500")
    bc.enumerate_ready = lambda: [{"pageid": i, "title": f"b{i}"} for i in titles]
    bc.parse_book, bc.parse_author, bc.api, bc.DELAY = parse, lambda name: {}, api, 0
    with contextlib.redirect_stdout(io.StringIO()):
        bc.main()
    load = lambda n: json.loads((bc.CAT_DIR / f"{n}.json").read_text(encoding="utf-8"))
    return {b["id"]: b for b in load("index")["books"]}, load("authors")["authors"], load("manifest")


def export(i):
    return f"{bc.WSEXPORT}?format={bc.FMT}&lang=bn&page=b{i}"


os.environ.pop("GITHUB_STEP_SUMMARY", None)
os.chdir(tempfile.mkdtemp())
new, old = epub("new"), epub("old")

assert bc.is_epub(new)
assert not bc.is_epub(b"<html>500</html>") and not bc.is_epub(b"") and not bc.is_epub(new[:-30])

# 1 downloads fine, 2 returns an error page, 3 fails outright, 4 is new and fails.
index, _, manifest = crawl([book(1), book(2), book(3)], [1, 2, 3, 4], {
    export(1): new, export(2): b"<html>500</html>",
    f"{bc.LIVE}/books/2.epub": old, f"{bc.LIVE}/books/3.epub": old})
assert set(index) == {"1", "2", "3"}
assert [index[i]["revid"] for i in "123"] == [2, 1, 1]
assert (bc.EPUB_DIR / "1.epub").read_bytes() == new and (bc.EPUB_DIR / "2.epub").read_bytes() == old
assert (manifest["book_count"], manifest["downloaded_ok"], manifest["downloaded_fail"]) == (3, 1, 3)

# A new export of the same text keeps the old file. Changed words or layout replace it.
was = novel("1", "same  text")
for now, kept in ((novel("2", "same text"), True), (novel("2", "new text"), False), (novel("2", "same text", "right"), False)):
    row = {**book(1), "sha256": hashlib.sha256(was).hexdigest()}
    index, _, _ = crawl([row], [1], {export(1): now, f"{bc.LIVE}/books/1.epub?v={row['sha256'][:16]}": was})
    assert (index["1"]["sha256"] == row["sha256"]) is kept
    assert (bc.EPUB_DIR / "1.epub").read_bytes() == (was if kept else now)

# Wikisource cannot be parsed: metadata comes from the live catalog.
index, authors, _ = crawl([book(1)], [1], {export(1): new}, parse=lambda t: {})
assert index["1"]["author"] == "A" and index["1"]["categories"] == ["c"]
assert authors[0]["photo"] == "authors/Q1.jpg" and authors[0]["author_page"] == "p"

# WSexport refuses everything: stop early, although the live copies would do.
many = [book(i) for i in range(30)]
try:
    crawl(many, range(30), {f"{bc.LIVE}/books/{i}.epub": old for i in range(30)})
    raise AssertionError("went on without a single download")
except SystemExit as stop:
    assert "first 20" in str(stop)

# Most of the library vanished: refuse to publish.
try:
    crawl([book(i) for i in range(10)], [1], {export(1): new})
    raise AssertionError("published a shrunken catalog")
except SystemExit:
    pass

# Wikidata fills the details; when it is down, the live values stay.
live = {**book(1), "wikidata_id": "Q10"}
index, authors, _ = crawl([live], [1], {export(1): new}, parse=lambda t: {}, api=wikidata_up)
assert index["1"]["publisher"] == "Press" and index["1"]["index_url"] == "index" and "place" not in index["1"]
assert index["1"]["scan_url"] == "https://commons.wikimedia.org/wiki/File:A_b.pdf"
assert (authors[0]["name_en"], authors[0]["birth_year"], authors[0]["death_year"]) == ("Name", "১৮৬১", "১৯৪১")
index, _, _ = crawl([{**live, "publisher": "Old"}], [1], {export(1): new}, parse=lambda t: {})
assert index["1"]["publisher"] == "Old"

assert bc.license_of(["ক্রিয়েটিভ কমন্স অ্যাট্রিবিউশন শেয়ার অ্যালাইক ৪.০ আন্তর্জাতিক"]) == "CC BY-SA 4.0"
assert bc.license_of(["ক্রিয়েটিভ কমন্স অ্যাট্রিবিউশন ৪.০ আন্তর্জাতিক"]) == "CC BY 4.0"
assert bc.license_of(["পাবলিক ডোমেইন ভারত"]) == "Public domain in India"
assert bc.license_of(["পাবলিক ডোমেইন ভারত", "পাবলিক ডোমেইন পুরাতন"]) == "Public domain"
assert bc.license_of(["উপন্যাস"]) is None
genres = [c for c in ("উপন্যাস", "রবীন্দ্রনাথ ঠাকুর রচিত", "১৯১৩ খ্রিস্টাব্দে প্রকাশিত", "PD-Russia") if not bc.NOT_GENRE.search(c)]
assert genres == ["উপন্যাস"]

buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("OPS/nav.xhtml", '<nav id="toc"><a href="title.xhtml">T</a><a href="c0.xhtml">Book</a><a href="c1.xhtml">One</a></nav>')
    z.writestr("OPS/c0.xhtml", "<p>" + "cover " * 30 + "</p>")
    z.writestr("OPS/c1.xhtml", '<style>x y</style><p><span class="pagenum">9</span>' + "word " * 100 + "</p>")
details = bc.book_details(buf.getvalue())
assert [c["href"] for c in details["chapters"]] == ["c0.xhtml", "c1.xhtml"] and details["word_count"] == 130
assert details["preview"].startswith("word") and details["preview"].endswith("word…") and len(details["preview"]) <= 301

# Covers: skip blank and stamped pages, reuse covers that are already online.
def scan(rows):
    im = Image.new("RGB", (400, 600), "#e8dcc0")
    for y in rows:
        ImageDraw.Draw(im).rectangle((90, y, 310, y + 14), fill="#222")
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


printed, blank, stamp = scan([80, 200, 330, 460]), scan([]), scan([300, 320])
assert [bc.has_print(Image.open(io.BytesIO(p))) for p in (printed, blank, stamp)] == [True, False, False]
url = "https://commons.wikimedia.org/wiki/File:A_%s.pdf"
books = [{"id": "1", "scan_url": url % 1}, {"id": "2", "scan_url": url % 2}, {"id": "3"}]
bc.scan_pages = lambda names, page: {n: f"{n}|{page}" for n in names}
bc.fetch = lambda u: (blank if u.endswith("|1") else printed, None)
with contextlib.redirect_stdout(io.StringIO()):
    bc.add_covers(books, {"2": {"scan_url": url % 2, "cover": [5, 6]}})
assert books[0]["cover"] == [400, 600] and books[1]["cover"] == [5, 6] and "cover" not in books[2]
assert [p.name for p in bc.COVERS_DIR.iterdir()] == ["1.webp"]

print("ok")
