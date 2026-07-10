# API Reference & Client Integration Guide

The Bengali Wikisource catalog is a set of **static JSON files + static EPUB files** served over HTTPS from Cloudflare R2. No authentication, no dynamic backend, no rate limits. Any HTTP client can consume it.

- **Base URL:** `https://bdlit.sayed.app`
- **Content-Type:** `application/json` (catalog), `application/epub+zip` (books), `image/jpeg` (author photos)
- **Caching:** `Cache-Control: public, max-age=86400` (revalidate daily). ETag supported.
- **Encoding:** UTF-8. Bengali script throughout.

---

## 1. Endpoints

| Method | Path | Returns |
|---|---|---|
| GET | `/catalog/manifest.json` | Catalog metadata + counts |
| GET | `/catalog/index.json` | All books (array) |
| GET | `/catalog/authors.json` | Author → books mapping and metadata |
| GET | `/catalog/categories.json` | Category → books mapping |
| GET | `/books/{pageid}.epub` | One complete EPUB file |
| GET | `/authors/{author_id}.jpg` | Author photo |

`{pageid}` is the stable MediaWiki page ID (an integer), found in each book's `file.filename` (without the `.epub` extension) or `pageid` field.
`{author_id}` is the Wikidata ID of the author, found in `authors.json`.

---

## 2. Schemas (Version 3)

### `manifest.json` (entry point — fetch first)
```json
{
  "schema_version": 3,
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
| `schema_version` | int | Currently `3`. Bump if the schema changes; clients should check. |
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
      "id": "868164",
      "pageid": 868164,
      "title": "৮০ দিনে ভূপ্রদক্ষিণ",
      "author_id": "Q7241",
      "author": "জুল ভার্ন",
      "translator": "রাজেন্দ্রলাল আচার্য",
      "role": "original",
      "publish_year": "১৯১৩",
      "proofread_status": "validated",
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
      "wikidata_id": "Q120441744",
      "file": {
        "format": "epub",
        "filename": "868164.epub",
        "size_bytes": 1803842,
        "sha256": "c10fca4feb448fd933bf5769272188a94a102506e57f2a83f3a5e91c39a6a9f0",
        "wsexport_url": "https://ws-export.wmcloud.org/?format=epub-3&lang=bn&page=...",
        "pdf_url": "https://ws-export.wmcloud.org/?format=pdf&lang=bn&page=...",
        "mobi_url": "https://ws-export.wmcloud.org/?format=mobi&lang=bn&page=...",
        "txt_url": "https://ws-export.wmcloud.org/?format=txt&lang=bn&page=..."
      }
    }
  ]
}
```
| Field | Type | Notes |
|---|---|---|
| `id` / `pageid` | string / int | Stable primary key. Survives renames. |
| `title` | string | Bengali display title. |
| `author_id` | string\|null | The author's unique Wikidata ID. |
| `author` | string\|null | Author name extracted from the book header or EPUB. `null` if unknown. |
| `translator` | string\|null | Translator name (if applicable). |
| `role` | string | Either `"original"` or `"translator"`. |
| `publish_year` | string\|null | Original publication year (often in Bengali numerals). |
| `proofread_status` | string | Either `"validated"` (100% complete & double-checked), `"proofread"`, or `"unknown"`. |
| `categories` | string[] | Cleaned Wikisource categories. |
| `source_url` | string | Canonical Wikisource page (for attribution). |
| `license` | string | `Creative Commons BY-SA 3.0`. |
| `wikidata_id` | string\|null | The Wikidata item ID of the book. |
| `file.filename` | string | `{pageid}.epub` — append to `/books/` for the URL. |
| `file.size_bytes` | int | EPUB size (84 KB – 1.8 MB typical). |
| `file.sha256` | string | Content hash — verify integrity + detect changes. |
| `file.wsexport_url` | string | Direct link to generate the EPUB on-demand via WSExport. |
| `file.pdf_url` | string | Direct link to download the PDF format from WSExport. |
| `file.mobi_url` | string | Direct link to download the MOBI format from WSExport. |
| `file.txt_url` | string | Direct link to download the Plain Text format from WSExport. |

### `authors.json`
```json
{
  "authors": [
    {
      "id": "Q7241",
      "name": "জুল ভার্ন",
      "default_sort": "Jules Gabriel, Verne",
      "birth_year": "১৮২৮",
      "death_year": "১৯০৫",
      "occupations": ["ফরাসী লেখক", "ঔপন্যাসিক", "নাট্যকার", "কবি"],
      "wikipedia_url": "https://bn.wikipedia.org/wiki/en:Jules_Verne",
      "wikidata_id": "Q7241",
      "author_page": "https://bn.wikisource.org/wiki/লেখক:জুল_ভার্ন",
      "photo": "authors/Q7241.jpg",
      "book_ids": ["868164"]
    }
  ]
}
```

### `categories.json`
```json
{
  "categories": [
    {
      "name": "উপন্যাস",
      "book_ids": ["868164", "123456"]
    }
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
   GET /catalog/authors.json     → authors (with photos)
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

**Caching strategy:**
- Catalog JSON: cache indefinitely; re-fetch `manifest.json` on launch (or daily TTL) to detect updates. Only re-fetch the 3 data files if `generated_at` changed.
- EPUBs: cache by `pageid`; re-download only when `sha256` in the catalog differs from the cached file's hash. This is content-addressed dedup — unchanged books are never re-downloaded.
- Conditional requests: R2 returns `ETag`; use `If-None-Match` for 304s.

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

# authors and photos
curl -s https://bdlit.sayed.app/catalog/authors.json | jq '.authors[] | select(.name=="জুল ভার্ন")'

# books in a category
curl -s https://bdlit.sayed.app/catalog/categories.json | jq '.categories[] | select(.name=="উপন্যাস")'

# download one EPUB + verify integrity
curl -o 868164.epub https://bdlit.sayed.app/books/868164.epub
shasum -a 256 868164.epub   # compare to index.json file.sha256
```

---

## 8. Versioning & updates

- `manifest.schema_version` — bump on breaking schema changes. Clients should warn/abort on an unexpected version.
- `manifest.generated_at` — the snapshot timestamp. Compare to detect a new monthly run.
- The catalog is regenerated monthly (GitHub Actions cron on the 1st). A book completed mid-month appears in the next run.
- Old releases persist in the GitHub repo (tagged `epubs-YYYY-MM-DD`) for history/rollback.
