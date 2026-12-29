# Bengali Wikisource — Static EPUB Catalog API

A self-updating, static catalog of **complete Bengali Wikisource books** (EPUBs) served from Cloudflare R2, with a JSON API for browsing by author and category. A desktop app (or any client) fetches the catalog, then downloads EPUBs on demand — fully offline-capable.

- **Live API:** https://bdlit.sayed.app
- **Source:** [bn.wikisource.org](https://bn.wikisource.org) "ready for readers" books (~618)
- **License:** CC BY-SA 3.0 (embedded in each EPUB; see [License](#license--attribution))
- **Update cadence:** monthly (GitHub Actions cron)

---

## How it works

Two GitHub Actions form the pipeline. Action 1 publishes a versioned GitHub release, then starts Action 2 to deploy it.

```
┌─────────────────────────────────────────────────────────────────────┐
│ ACTION 1 — download-epubs.yml  (producer, monthly cron + manual)    │
│   1. Enumerate "ready for readers" books (bn.wikisource API)        │
│   2. Fetch categories per book (author / genre / year / license)    │
│   3. Download complete EPUBs from ws-export.wmcloud.org (via curl)  │
│   4. Extract EPUB metadata (dc:title/creator/language/rights)       │
│   5. Build catalog JSON (manifest + index + authors + categories)   │
│   6. Add publisher, place, scan links, author data (Wikidata)       │
│   7. Publish a GitHub release: 3 tar files + 4 JSON files           │
└──────────────────────────────┬──────────────────────────────────────┘
                               │  (versioned release, e.g. epubs-2026-07-08)
┌──────────────────────────────▼──────────────────────────────────────┐
│ ACTION 2 — deploy-cloudflare.yml  (consumer, started by Action 1)   │
│   1. Download the release assets                                     │
│   2. Upload EPUBs, photos, details → R2 (Cache-Control: 1 day)      │
│   3. Upload catalog JSON → R2 /catalog/ last                        │
│   4. Verify public access at bdlit.sayed.app                         │
└──────────────────────────────┬──────────────────────────────────────┘
                               │  (R2 public bucket + custom domain)
                               ▼
                    https://bdlit.sayed.app
                    (static JSON + EPUBs, no compute)
                               │
                               ▼
                     desktop app / any client
```

**Why this design:** the hosted WSexport endpoint blocks the developer's residential IP but **works from GitHub Actions** (Azure IPs). So the download runs in GA, not locally. R2's public bucket serves everything as static files with no Worker — satisfying the "no dynamic compute" constraint. Releases decouple the two actions and give versioned monthly snapshots.

---

## Live endpoints

| URL | What |
|---|---|
| `https://bdlit.sayed.app/catalog/manifest.json` | Counts, generated_at, license, failures |
| `https://bdlit.sayed.app/catalog/index.json` | Full book list with metadata + file refs |
| `https://bdlit.sayed.app/catalog/authors.json` | Author → books |
| `https://bdlit.sayed.app/catalog/categories.json` | Category → books |
| `https://bdlit.sayed.app/books/{pageid}.epub` | One complete EPUB |

Full schema + client integration guide: **[docs/API.md](docs/API.md)**.

---

## Repository contents

```
.github/workflows/
  download-epubs.yml      Action 1: download EPUBs + build catalog + release
  deploy-cloudflare.yml   Action 2: release → R2 deploy
scripts/
  build_catalog.py        The catalog builder (enumerate, fetch, download, emit JSON)
docs/
  API.md                  JSON API contract + client implementation guide
  METADATA_ANALYSIS.md    wikisource-header-template metadata findings (author/year/photo)
  RECON.md                Reconnaissance of the bn.wikisource API (design history)
  ARCHITECTURE.md         Architecture proposal + R2/Pages comparison
  TEST_RESULTS.md         Local API + EPUB generation test results
  WSEXPORT_TEST.md        WSexport block + license + complete-book detection
```

---

## Quick start

### Run a download (Action 1)
Trigger manually from the Actions UI or CLI:
```bash
gh workflow run download-epubs.yml -f limit=0   # 0 = all books
gh workflow run download-epubs.yml -f limit=5   # small test: no release, no deploy
```
A full run creates a release tagged `epubs-YYYY-MM-DD` with `epubs.tar`, `authors.tar`, `details.tar` + the 4 catalog JSONs, then deploys it.

### Deploy to R2 (Action 2)
```bash
gh workflow run deploy-cloudflare.yml           # deploys the latest release
```
You only need this to redeploy: Action 1 starts it after each full run (see [How Action 2 starts](#how-action-2-starts)).

### Consume the API
```bash
curl https://bdlit.sayed.app/catalog/manifest.json
curl https://bdlit.sayed.app/catalog/index.json | jq '.books[0]'
curl -o book.epub https://bdlit.sayed.app/books/868164.epub
```

---

## Setup from scratch

### 1. Cloudflare R2 bucket
1. Create an R2 bucket (e.g. `wikisource`).
2. Enable **public access** via a custom domain (e.g. `bdlit.sayed.app`).
3. Add a **Cache Everything** page rule + **Smart Tiered Cache** for the domain (so edge cache hits bypass R2 → zero Class B read billing).
4. Create an **R2 API token** with S3 credentials (Access Key ID + Secret + S3 endpoint). Scope it to the bucket (Object Read & Write).

### 2. GitHub secrets
In the repo → Settings → Secrets and variables → Actions, add:
| Secret name | Value |
|---|---|
| `KEY` | R2 Access Key ID |
| `SECRET` | R2 Secret Access Key |
| `S3` | R2 S3 endpoint URL (`https://<account>.r2.cloudflarestorage.com`) |

### 3. Run
Trigger Action 1 (download); it starts Action 2 (deploy). Action 1 reads the live catalog first, so on a new domain put `{"books": []}` in `/catalog/index.json` and `{"authors": []}` in `/catalog/authors.json` before the first run.

### How Action 2 starts
Releases created with the default `GITHUB_TOKEN` do **not** fire the `release` event (GitHub prevents loops), so the last step of Action 1 runs `gh workflow run deploy-cloudflare.yml` for the new release. No PAT is needed.

---

## Workflows reference

### `download-epubs.yml` (Action 1)
- **Triggers:** `workflow_dispatch` (input `limit`, default 0 = all) + `schedule: 0 3 1 * *` (1st of month, 03:00 UTC).
- **Runtime:** ~20–40 min for all 618 books (1s polite delay between WSexport downloads).
- **Output:** a GitHub release with `epubs.tar`, `manifest.json`, `index.json`, `authors.json`, `categories.json`.
- **Failed downloads:** anything that is not a valid EPUB is rejected, and the copy live on R2 is kept instead. Each case is listed under `failures` in `manifest.json`.
- **Safety stop:** a full run that ends with under 90% of the live book count fails without publishing.
- **Env knobs:** `EPUB_LIMIT`, `EPUB_FORMAT` (epub-3 default), `WS_DELAY` (seconds between downloads).

### `deploy-cloudflare.yml` (Action 2)
- **Triggers:** started by Action 1 through `workflow_dispatch` (input `tag`), manually, or by a release a person publishes (`epubs-*` tags).
- **What it does:** downloads the release, uploads EPUBs, author photos and book details, then the catalog JSON, to R2 (`/books/`, `/authors/`, `/details/`, `/catalog/`), verifies public access.
- **R2 layout:** `s3://wikisource/catalog/*.json` + `s3://wikisource/books/{pageid}.epub`.

---

## The catalog JSON (summary)

**`manifest.json`** — entry point:
```json
{
  "schema_version": 1,
  "generated_at": "2026-07-08T19:24:38Z",
  "book_count": 618,
  "downloaded_ok": 618, "downloaded_fail": 0,
  "author_count": 240, "category_count": 180,
  "license": "Creative Commons BY-SA 3.0",
  "epub_format": "epub-3",
  "failures": []
}
```

**`index.json`** — one entry per book:
```json
{
  "pageid": 868164,
  "title": "৮০ দিনে ভূপ্রদক্ষিণ",
  "author": "জুল ভার্ন",
  "author_source": "category",
  "categories": ["উপন্যাস","জুল ভার্ন রচিত","পাবলিক ডোমেইন পুরাতন","১৯১৩ খ্রিস্টাব্দে প্রকাশিত"],
  "source_url": "https://bn.wikisource.org/wiki/৮০_দিনে_ভূপ্রদক্ষিণ",
  "license": "Creative Commons BY-SA 3.0",
  "file": { "format":"epub", "filename":"868164.epub", "size_bytes":1803842,
            "sha256":"c10fca4f...", "wsexport_url":"..." }
}
```

Full schema, discovery flow, and client implementation (desktop/mobile/web) in **[docs/API.md](docs/API.md)**.

---

## Using the API in your own product

The API is plain static JSON + static EPUB files over HTTPS — no auth, no rate limit, no CORS issue (R2 serves with permissive headers). Any client works:

- **Desktop app** (Electron/Tauri/Qt): fetch manifest → sync catalog → browse locally → download EPUBs on open → render with an EPUB lib + bundled Bengali font. Full flow in [docs/API.md](docs/API.md#client-implementation-guide).
- **Mobile app**: same flow; cache EPUBs in app storage.
- **Web app**: fetch the catalog JSON directly (it's small), link to EPUBs for download or render with epub.js.
- **Static site**: generate a browseable HTML catalog from `index.json` at build time.

```js
// Minimal browser example
const manifest = await fetch('https://bdlit.sayed.app/catalog/manifest.json').then(r=>r.json());
const { books } = await fetch('https://bdlit.sayed.app/catalog/index.json').then(r=>r.json());
const byAuthor = await fetch('https://bdlit.sayed.app/catalog/authors.json').then(r=>r.json());
// open a book:
const book = books.find(b => b.pageid === 868164);
const epubUrl = `https://bdlit.sayed.app/books/${book.file.filename}`;
```

---

## License & attribution

- Book content is licensed **CC BY-SA 3.0** (as embedded in each EPUB's `dc:rights`; the bn.wikisource site itself moved to CC BY-SA 4.0 in 2023, and 3.0 content is upward-compatible). GFDL also applies as a secondary license.
- Each EPUB includes a credits page (Wikisource contributors) generated by WSexport.
- **Attribution required** when redistributing: the original author + "Bengali Wikisource contributors" + a link to the `source_url`. The catalog's `source_url` and `license` fields per book make this trivial.
- Commercial use is permitted (CC BY-SA has no NC restriction).

---

## Limitations & notes

- **Scope:** only "ready for readers" books (~618) — fully proofread works. Stubs/WIP are excluded. Expand by changing the category in `build_catalog.py`.
- **Staleness:** the catalog reflects the moment Action 1 ran (monthly). A book completed mid-month appears next run.
- **WSexport IP block:** the hosted `ws-export.wmcloud.org` blocks some residential IPs (403). It works from GitHub Actions — that's why downloads run in GA, not locally.
- **Author coverage:** authors are extracted from `X রচিত` / `X অনূদিত` categories, falling back to the EPUB's `dc:creator`. "অজ্ঞাত লেখক" (unknown author) is recorded as `null`.
- **Bengali rendering:** EPUBs contain UTF-8 Bengali text but no embedded fonts. Your reader app should bundle a Bengali font (e.g. Noto Sans Bengali).
- **Cost:** R2 free tier (10 GB storage, 10 M reads/month) covers this ~900 MB catalog with huge headroom. With edge caching, reads are mostly free. See [ARCHITECTURE.md](ARCHITECTURE.md) for the cost analysis.

---

## Design history

This project was built through empirical reconnaissance. The research artifacts are preserved under `docs/`:
- [docs/RECON.md](docs/RECON.md) — bn.wikisource API (endpoints, namespaces, rate limits, Bengali handling). ⚠️ Note: namespace IDs were corrected after live testing (bn.wikisource uses non-standard IDs — Author=100, Index=102, Page=104, Work=110, Translation=114).
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — R2 vs Pages sharding analysis, catalog schema, cost model.
- [docs/TEST_RESULTS.md](docs/TEST_RESULTS.md) — local API + pandoc EPUB generation tests.
- [docs/WSEXPORT_TEST.md](docs/WSEXPORT_TEST.md) — WSexport 403 investigation, license confirmation, complete-book detection.
- [docs/METADATA_ANALYSIS.md](docs/METADATA_ANALYSIS.md) — `wikisource-header-template` deep dive (author, translator, publish year, author photo, Wikidata IDs).

## License (code)

The pipeline code (scripts, workflows) in this repo is MIT. The book content served by the API is CC BY-SA 3.0 (see above).
