"""Offline self-check: python scripts/test_build_catalog.py"""
import contextlib, io, json, os, pathlib, tempfile, zipfile
import build_catalog as bc


def epub(text):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("content.opf", text)
    return buf.getvalue()


def book(i):
    return {"id": str(i), "title": f"b{i}", "revid": 1, "proofread_status": "validated", "categories": ["c"],
            "author": "A", "author_id": "Q1"}


def crawl(live, titles, responses, parse=lambda t: {"revid": 2}):
    """Run main() with the network replaced; returns (index by id, authors, manifest)."""
    responses = {f"{bc.LIVE}/catalog/index.json": json.dumps({"books": live}).encode(),
                 f"{bc.LIVE}/catalog/authors.json": json.dumps(
                     {"authors": [{"id": "Q1", "name": "A", "author_page": "p", "photo": "authors/Q1.jpg"}]}).encode(),
                 **responses}
    bc.fetch = lambda url: (responses[url], None) if url in responses else (b"", "curl rc=22: 500")
    bc.enumerate_ready = lambda: [{"pageid": i, "title": f"b{i}"} for i in titles]
    bc.parse_book, bc.parse_author, bc.DELAY = parse, lambda name: {}, 0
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

# Wikisource cannot be parsed: metadata comes from the live catalog.
index, authors, _ = crawl([book(1)], [1], {export(1): new}, parse=lambda t: {})
assert index["1"]["author"] == "A" and index["1"]["categories"] == ["c"]
assert authors[0]["photo"] == "authors/Q1.jpg" and authors[0]["author_page"] == "p"

# Most of the library vanished: refuse to publish.
try:
    crawl([book(i) for i in range(10)], [1], {export(1): new})
    raise AssertionError("published a shrunken catalog")
except SystemExit:
    pass

print("ok")
