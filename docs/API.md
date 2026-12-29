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
| GET | `/details/{id}.json` | One book's chapters, word count and preview |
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
| `downloaded_ok` / `downloaded_fail` | int | Fresh downloads / failures. A failed book that was already live keeps its previous copy, so it still counts in `book_count`. |
| `author_count` / `category_count` | int | Entries in authors/categories files. |
| `license` | string | The license embedded in the EPUBs. |
| `failures` | array | Books that failed to download this run (pageid, title, error). |

### `index.json` (the book list)
```json
{
  "books": [
    {
      "id": "868164",
      "title": "৮০ দিনে ভূপ্রদক্ষিণ",
      "revid": 1349581,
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
      "size_bytes": 1803842,
      "sha256": "c10fca4feb448fd933bf5769272188a94a102506e57f2a83f3a5e91c39a6a9f0",
      "download_url": "https://ws-export.wmcloud.org/?format={format}&lang=bn&page=...",
      "author_id": "Q7241",
      "author": "জুল ভার্ন",
      "translator": "রাজেন্দ্রলাল আচার্য",
      "publish_year": "১৯১৩",
      "wikidata_id": "Q120441744"
    }
  ]
}
```
| Field | Type | Notes |
|---|---|---|
| `id` | string | Stable primary key. Survives renames. Book EPUB filename is `{id}.epub`. |
| `title` | string | Bengali display title. (Source URL is `https://bn.wikisource.org/wiki/` + `title.replace(' ', '_')`) |
| `revid` | int | MediaWiki revision ID. Used by the crawler to skip downloading unchanged books. |
| `proofread_status` | string | Either `"validated"` (100% complete & double-checked), `"proofread"`, or `"unknown"`. |
| `categories` | string[] | Cleaned Wikisource categories. |
| `size_bytes` | int | EPUB size (84 KB – 1.8 MB typical). |
| `sha256` | string | Content hash — verify integrity + detect changes. |
| `download_url` | string | Template URL for on-demand downloads. Replace `{format}` with `epub-3`, `pdf`, `mobi`, or `txt`. |
| `author_id` | string | *(Optional)* The author's unique Wikidata ID. |
| `author` | string | *(Optional)* Author name. |
| `translator` | string | *(Optional)* Translator name (if applicable). |
| `publish_year` | string | *(Optional)* Original publication year (often in Bengali numerals). |
| `wikidata_id` | string | *(Optional)* The Wikidata item ID of the book. |
| `genres` | string[] | `categories` without author, year, licence, contest and maintenance tags. May be empty. |
| `word_count` | int | Words in the EPUB text, tables excluded. |
| `license` | string | *(Optional)* Status of the source text, from its Wikisource tags: `CC BY-SA 4.0`, `CC BY 4.0`, `Public domain`, `Public domain in India`, `Public domain in Bangladesh` or `Public domain (uncertain)`. |
| `publisher` | string | *(Optional)* Publisher, from Wikidata. |
| `place` | string | *(Optional)* Place of publication, from Wikidata. |
| `scan_url` | string | *(Optional)* Scanned book on Wikimedia Commons. |
| `cover` | int[] | *(Optional)* Width and height of `/covers/{id}.webp`, a page of the original scan. Missing when no usable page was found. |
| `index_url` | string | *(Optional)* Wikisource index page of the scan. |

### `details/{id}.json`
```json
{
  "id": "868164",
  "chapters": [{"title": "প্রথম খণ্ড — প্রথম পরিচ্ছেদ", "href": "c1_80_dine_bhupradaksina_prathama_khanda_prathama_pariccheda.xhtml"}],
  "word_count": 31924,
  "preview": "…"
}
```
`href` is the file inside the EPUB, usable with epub.js `rendition.display(href)`. It can change when the EPUB is rebuilt, so refetch both together. `preview` holds up to 300 characters, or `null` when the book has no prose.

### `authors.json`
```json
{
  "authors": [
    {
      "id": "Q7241",
      "name": "জুল ভার্ন",
      "name_en": "Jules Verne",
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
   GET /books/{id}.epub
   verify sha256 against book.sha256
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
- EPUBs: cache by `id`; re-download only when `sha256` in the catalog differs from the cached file's hash. This is content-addressed dedup — unchanged books are never re-downloaded.
- Conditional requests: R2 returns `ETag`; use `If-None-Match` for 304s.

### Web app (browser)
```html
<script type="module">
import { book } from 'epubjs';
const BASE = 'https://bdlit.sayed.app';
const { books } = await fetch(`${BASE}/catalog/index.json`).then(r => r.json());
// render a list, then on click:
const b = books.find(x => x.id === "868164");
const rendition = book(await fetch(`${BASE}/books/${b.id}.epub`).then(r => r.blob())).renderTo('viewer');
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

## 6. Licences and attribution

Each EPUB carries Wikisource's CC BY-SA 3.0 and GFDL notice and a credits page. The `license` field in `index.json` gives the status of the original text, which varies by book. It is missing when Wikisource has no licence tag.

When you display or share a book, credit the author and Bengali Wikisource, and link to the source page:
> "৮০ দিনে ভূপ্রদক্ষিণ" by জুল ভার্ন. Source: https://bn.wikisource.org/wiki/৮০_দিনে_ভূপ্রদক্ষিণ. Transcribed by Bengali Wikisource contributors.

If you change a CC BY-SA text, share your version under the same licence. "Public domain in India" may not apply in other countries.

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
shasum -a 256 868164.epub   # compare to index.json sha256
```

---

## 8. Versioning & updates

- `manifest.schema_version` — bump on breaking schema changes. Clients should warn/abort on an unexpected version.
- `manifest.generated_at` — the snapshot timestamp. Compare to detect a new monthly run.
- The catalog is regenerated monthly (GitHub Actions cron on the 1st). A book completed mid-month appears in the next run.
- Old releases persist in the GitHub repo (tagged `epubs-YYYY-MM-DD`) for history/rollback.
