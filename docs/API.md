# API Reference & Client Integration Guide

The Bengali Wikisource catalog is a set of **static JSON files + static EPUB files** served over HTTPS from Cloudflare R2. No authentication, no dynamic backend, no rate limits. Any HTTP client can consume it.

- **Base URL:** `https://bdlit.sayed.app`
- **Content-Type:** `application/json` (catalog), `application/epub+zip` (books)
- **Caching:** `Cache-Control: public, max-age=86400` (revalidate daily). ETag supported.
- **Encoding:** UTF-8. Bengali script throughout.

---

## 1. Endpoints

| Method | Path | Returns |
|---|---|---|
| GET | `/catalog/manifest.json` | Catalog metadata + counts |
| GET | `/catalog/index.json` | All books (array) |
| GET | `/catalog/authors.json` | Author → books mapping |
| GET | `/catalog/categories.json` | Category → books mapping |
| GET | `/books/{pageid}.epub` | One complete EPUB file |

`{pageid}` is the stable MediaWiki page ID (an integer), found in each book's `file.filename` (without the `.epub` extension) or `pageid` field.

---

## 2. Schemas

### `manifest.json` (entry point — fetch first)
```json
{
  "schema_version": 1,
  "generated_at": "2026-07-08T19:24:38Z",
  "source": "bn.wikisource.org 'ready for readers' via ws-export.wmcloud.org",
  "book_count": 618,
  "downloaded_ok": 618,
  "downloaded_fail": 0,
  "author_count": 240,
  "category_count": 180,
  "license": "Creative Commons BY-SA 3.0",
  "epub_format": "epub-3",
  "failures": []
}
```
| Field | Type | Notes |
|---|---|---|
| `schema_version` | int | Bump if the schema changes; clients should check. |
| `generated_at` | string | ISO 8601 UTC — compare to detect updates. |
| `book_count` | int | Number of books in `index.json`. |
| `downloaded_ok` / `downloaded_fail` | int | Download success/failure counts. |
| `author_count` / `category_count` | int | Entries in authors/categories files. |
| `license` | string | The license embedded in the EPUBs. |
| `failures` | array | Books that failed to download (pageid, title, error). |

### `index.json` (the book list)
```json
{
  "books": [
    {
      "pageid": 868164,
      "title": "৮০ দিনে ভূপ্রদক্ষিণ",
      "author": "জুল ভার্ন",
      "author_source": "category",
      "categories": [
        "অনুবাদ সাহিত্য",
        "উপন্যাস",
        "জুল ভার্ন রচিত",
        "পাবলিক ডোমেইন পুরাতন",
        "ফরাসি সাহিত্য",
        "রোমাঞ্চকর কল্পকাহিনী",
        "শিশুতোষ কল্পকাহিনী",
        "১৯১৩ খ্রিস্টাব্দে প্রকাশিত"
      ],
      "source_url": "https://bn.wikisource.org/wiki/৮০_দিনে_ভূপ্রদক্ষিণ",
      "license": "Creative Commons BY-SA 3.0",
      "file": {
        "format": "epub",
        "filename": "868164.epub",
        "size_bytes": 1803842,
        "sha256": "c10fca4feb448fd933bf5769272188a94a102506e57f2a83f3a5e91c39a6a9f0",
        "wsexport_url": "https://ws-export.wmcloud.org/?format=epub-3&lang=bn&page=..."
      }
    }
  ]
}
```
| Field | Type | Notes |
|---|---|---|
| `pageid` | int | Stable primary key. Survives renames. |
| `title` | string | Bengali display title. |
| `author` | string\|null | From `X রচিত`/`X অনূদিত` category, else EPUB `dc:creator`. `null` if unknown. |
| `author_source` | `"category"`\|`"epub"`\|null | Where the author was resolved. |
| `categories` | string[] | Wikisource categories — rich metadata: genre (`উপন্যাস`=novel), author (`জুল ভার্ন রচিত`), license status (`পাবলিক ডোমেইন`), publication year (`১৯১৩ খ্রিস্টাব্দে প্রকাশিত`), literature type (`বাংলা সাহিত্য`). |
| `source_url` | string | Canonical Wikisource page (for attribution). |
| `license` | string | `Creative Commons BY-SA 3.0`. |
| `file.filename` | string | `{pageid}.epub` — append to `/books/` for the URL. |
| `file.size_bytes` | int | EPUB size (84 KB – 1.8 MB typical). |
| `file.sha256` | string | Content hash — verify integrity + detect changes. |
| `file.wsexport_url` | string | The original WSexport URL (provenance). |

### `authors.json`
```json
{
  "authors": [
    { "name": "জুল ভার্ন", "books": ["৮০ দিনে ভূপ্রদক্ষিণ"] },
    { "name": "রবীন্দ্রনাথ ঠাকুর", "books": ["গীতাঞ্জলি", "কণিকা", "..."] }
  ]
}
```

### `categories.json`
```json
{
  "categories": [
    { "name": "উপন্যাস", "books": ["৮০ দিনে ভূপ্রদক্ষিণ", "১৫১৩ সাল", "..."] },
    { "name": "রবীন্দ্রনাথ ঠাকুর রচিত", "books": ["গীতাঞ্জলি", "..."] }
  ]
}
```

---

## 3. Discovery flow

```
1. BOOTSTRAP
   GET /catalog/manifest.json
   → compare generated_at to locally cached value
   → if unchanged, use cached catalog (skip to step 4)

2. SYNC (only if manifest changed)
   GET /catalog/index.json       → books[]
   GET /catalog/authors.json     → author → books
   GET /catalog/categories.json  → category → books
   build in-memory indices:
     books_by_pageid, books_by_author, books_by_category, title search

3. BROWSE / SEARCH  (all local, no network)
   author tab, category tab, search box

4. OPEN BOOK
   read book.file.filename → URL = /books/{filename}
   GET /books/{pageid}.epub
   verify sha256 against book.file.sha256
   cache to local storage

5. RENDER
   EPUB reader library + bundled Bengali font

6. OFFLINE
   cached catalog + cached EPUBs work with no connection
   "update available" when a cached EPUB's sha256 differs from new catalog
```

---

## 4. Client implementation guide

### Desktop app (Electron / Tauri / Qt)

**Recommended stack:**
- EPUB rendering: [`epub.js`](https://github.com/futurepress/epub.js), [Readium](https://github.com/edrlab/thorium-reader), or [Foliate](https://github.com/johnfactotum/foliate) (JS).
- Bengali font: bundle **Noto Sans Bengali** (SIL OFL) and inject into the EPUB's CSS at render time (the EPUBs don't embed fonts).
- HTTP: `fetch` (Electron/Tauri) or the platform HTTP client.

**Bootstrap + sync (TypeScript):**
```ts
const BASE = 'https://bdlit.sayed.app';
const cacheDir = app.getPath('userData') + '/bnws';

async function sync() {
  const manifest = await fetch(`${BASE}/catalog/manifest.json`).then(r => r.json());
  const cached = readJson(`${cacheDir}/manifest.json`);
  if (cached?.generated_at === manifest.generated_at) return; // up to date

  const [index, authors, categories] = await Promise.all([
    fetch(`${BASE}/catalog/index.json`).then(r => r.json()),
    fetch(`${BASE}/catalog/authors.json`).then(r => r.json()),
    fetch(`${BASE}/catalog/categories.json`).then(r => r.json()),
  ]);
  writeJson(`${cacheDir}/manifest.json`, manifest);
  writeJson(`${cacheDir}/index.json`, index);
  writeJson(`${cacheDir}/authors.json`, authors);
  writeJson(`${cacheDir}/categories.json`, categories);
  // rebuild in-memory indices from index.books
}

async function openBook(pageid: number) {
  const index = readJson(`${cacheDir}/index.json`);
  const book = index.books.find(b => b.pageid === pageid);
  const localPath = `${cacheDir}/epubs/${book.file.filename}`;
  if (!exists(localPath) || sha256(localPath) !== book.file.sha256) {
    const buf = await fetch(`${BASE}/books/${book.file.filename}`).then(r => r.arrayBuffer());
    writeBytes(localPath, buf);
    if (sha256(localPath) !== book.file.sha256) throw new Error('integrity check failed');
  }
  renderEpub(localPath); // epub.js + Noto Sans Bengali
}
```

**Caching strategy:**
- Catalog JSON: cache indefinitely; re-fetch `manifest.json` on launch (or daily TTL) to detect updates. Only re-fetch the 3 data files if `generated_at` changed.
- EPUBs: cache by `pageid`; re-download only when `sha256` in the catalog differs from the cached file's hash. This is content-addressed dedup — unchanged books are never re-downloaded.
- Conditional requests: R2 returns `ETag`; use `If-None-Match` for 304s (a 304 still counts as an R2 read, so prefer the `generated_at`/`sha256` approach above to avoid unnecessary requests).

### Mobile app (iOS/Android)
Same flow. Cache EPUBs in app documents directory. For large catalogs, lazy-load `index.json` (it's ~300 KB for 618 books — fine to load fully). Use a native EPUB renderer or a WebView with epub.js.

### Web app (browser)
```html
<script type="module">
import { book } from 'epubjs';
const BASE = 'https://bdlit.sayed.app';
const { books } = await fetch(`${BASE}/catalog/index.json`).then(r => r.json());
// render a list, then on click:
const b = books.find(x => x.pageid === 868164);
const rendition = book(await fetch(`${BASE}/books/${b.file.filename}`).then(r => r.blob())).renderTo('viewer');
rendition.display();
</script>
```
R2 serves with permissive CORS (no `Access-Control-Allow-Origin` restriction on public buckets via custom domain), so browser fetches work directly.

### Static site (build-time catalog)
Generate a browseable HTML catalog from `index.json` at build time (e.g. with a static site generator). Link each entry to the EPUB on R2. No client JS needed.

---

## 5. Bengali font handling

The EPUBs contain UTF-8 Bengali text but **do not embed fonts** (WSexport switched to system fonts). To render correctly:
1. Bundle **Noto Sans Bengali** (or Noto Serif Bengali) with your app.
2. Inject it into the EPUB's CSS at render time, e.g. with epub.js:
   ```js
   rendition.themes.register('bengali', { 'body': { 'font-family': 'Noto Sans Bengali, sans-serif' } });
   rendition.themes.select('bengali');
   ```
3. Bengali is **LTR** (left-to-right) — no RTL handling needed. Use Unicode NFC normalization if you manipulate text.

---

## 6. License compliance (CC BY-SA 3.0)

When displaying/distributing a book, you must provide attribution. The catalog makes this trivial — each book entry has `author`, `source_url`, and `license`. A compliant attribution line:
> "৮০ দিনে ভূপ্রদক্ষিণ" by জুল ভার্ন. Source: https://bn.wikisource.org/wiki/৮০_দিনে_ভূপ্রদক্ষিণ. Licensed under CC BY-SA 3.0. Transcribed by Bengali Wikisource contributors.

The EPUBs also include a credits page (generated by WSexport) listing the proofreaders. Commercial use is permitted. If you modify a book's text, the derivative must also be CC BY-SA 3.0 (ShareAlike).

---

## 7. Example requests

```bash
# manifest
curl https://bdlit.sayed.app/catalog/manifest.json

# all books, pretty
curl -s https://bdlit.sayed.app/catalog/index.json | jq '.books | length'        # 618
curl -s https://bdlit.sayed.app/catalog/index.json | jq '.books[0]'

# books by an author
curl -s https://bdlit.sayed.app/catalog/authors.json | jq '.authors[] | select(.name=="রবীন্দ্রনাথ ঠাকুর")'

# books in a category
curl -s https://bdlit.sayed.app/catalog/categories.json | jq '.categories[] | select(.name=="উপন্যাস")'

# download one EPUB + verify integrity
curl -o 868164.epub https://bdlit.sayed.app/books/868164.epub
shasum -a 256 868164.epub   # compare to index.json file.sha256
```

```python
import urllib.request, json, hashlib
BASE = "https://bdlit.sayed.app"
def get(p): return json.loads(urllib.request.urlopen(f"{BASE}/{p}").read())
manifest = get("catalog/manifest.json")
books = get("catalog/index.json")["books"]
book = next(b for b in books if b["pageid"] == 868164)
epub = urllib.request.urlopen(f"{BASE}/books/{book['file']['filename']}").read()
assert hashlib.sha256(epub).hexdigest() == book["file"]["sha256"], "integrity check failed"
open("book.epub","wb").write(epub)
```

---

## 8. Versioning & updates

- `manifest.schema_version` — bump on breaking schema changes. Clients should warn/abort on an unexpected version.
- `manifest.generated_at` — the snapshot timestamp. Compare to detect a new monthly run.
- The catalog is regenerated monthly (GitHub Actions cron on the 1st). A book completed mid-month appears in the next run.
- Old releases persist in the GitHub repo (tagged `epubs-YYYY-MM-DD`) for history/rollback.
