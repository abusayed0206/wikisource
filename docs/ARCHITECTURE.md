# Bengali Wikisource Catalog — Architecture Proposal

**Goal:** A desktop app that browses/reads Bengali Wikisource books, served entirely from Cloudflare as **static JSON + static files, no dynamic compute**.
**Status:** Proposal. Reconciled from three research lanes (WSexport/formats, Cloudflare limits, architecture). No code written yet.

---

## 0. TL;DR — Recommendation

| Decision | Choice | Why |
|---|---|---|
| **Hosting** | **Cloudflare R2 public bucket + custom domain** | Pure static serving (no Worker), **no 20k file limit, no 25MB size limit**, free egress, ~free at your scale. Eliminates all sharding complexity. |
| **Content format** | **EPUB** (one per book) | Standard, self-contained, proofread text, 300KB–5MB, mature reader libraries. Native WSexport generation (no Calibre). |
| **EPUB generation** | **Run WSexport locally** (Docker) OR build EPUBs from the MediaWiki `action=parse` HTML | Hosted WSexport now has Anubis PoW protection that blocks `wget`/`python-requests` from CI/cloud. Don't rely on the hosted endpoint for batch jobs. |
| **Scope** | **~618 "ready for readers" books** (not all 38k main-ns articles) | Complete, proofread works only. Fits comfortably in R2 free tier. Expand later. |
| **Catalog** | **JSON files in the same R2 bucket** | One domain, one deployment target, incremental per-object uploads. |
| **Frontend** | **Desktop app only** (optional tiny Pages site for a landing page) | You said desktop app — no web frontend needed. A small Pages site is optional for a project landing page. |

**The key correction to your original plan:** You proposed sharding across multiple Cloudflare Pages sites to dodge the 20k-file/25MB limits. That's unnecessary. An **R2 public bucket with a custom domain is pure static serving** — Cloudflare's own docs describe it as "expose your bucket contents directly to the Internet" with no Worker. It has **unlimited objects** and **5TB max object size**. So one R2 bucket replaces all the sharded Pages sites, satisfies "no dynamic things," and is cheaper and simpler. Pages sharding only wins if you have a hard requirement to use Pages specifically (e.g. you want git-based deploys of a web UI).

---

## 1. Content Format — Why EPUB

| Criterion | EPUB | Text/HTML per book | Scanned PDF (Index ns) | WSexport PDF |
|---|---|---|---|---|
| File size | 300KB–5MB | 50KB–2MB | 10–100MB+ | 1–5MB |
| Proofread text (selectable/searchable) | ✅ transcluded | ✅ via parse API | ❌ image-only | ✅ |
| Bengali rendering | UTF-8; font on reader | UTF-8 | pixel (image) | server-font dependent |
| Reflowable / responsive | ✅ | ✅ | ❌ | ❌ |
| Desktop reader support | Standard libs (epub.js, Readium, Foliate) | Custom renderer | Ubiquitous viewers | Ubiquitous |
| License attribution | Embeddable in OPF metadata | Must add manually | Inherent | Included |
| Generation reliability | Native WSexport (no Calibre) | Direct API call | Direct file download | Needs Calibre + blocked by Anubis |
| 25MB Pages limit risk | None | None | **Frequent violations** | None |

**Verdict: EPUB.** It's a standard container, so the desktop app delegates rendering to a mature library instead of building a custom HTML renderer. It carries attribution metadata natively. Sizes are tiny. The only real alternative (raw HTML) is a fallback if EPUB generation proves unreliable.

### EPUB generation method — important caveat
The **hosted** WSexport (`https://ws-export.wmcloud.org/?lang=bn&format=epub-3&page=TITLE`) now sits behind **Anubis proof-of-work** protection and explicitly blocks `wget`/`python-requests` user agents (403). You **cannot** reliably batch-download EPUBs from it in a CI/cloud pipeline.

Two reliable paths:
1. **Run WSexport locally** (open source, GPL-2, on GitLab). The native EPUB generator needs no Calibre. Run it in Docker in your pipeline host. URL pattern when self-hosted: `http://localhost:PORT/?lang=bn&format=epub-3&page=TITLE`.
2. **Build EPUBs yourself** from the MediaWiki API: fetch rendered HTML via `action=parse&page=TITLE&prop=text` (resolves Page: transclusions → full proofread text) or the cached REST endpoint `/api/rest_v1/page/html/TITLE`, then convert to EPUB with `pandoc`/`calibre`/a Python EPUB lib. Full control, no external tool dependency.

### Bengali font handling
WSexport **no longer embeds fonts** (switched to system fonts, PR #230). The EPUB's XHTML is UTF-8 Bengali (data is correct), but rendering depends on the reader having a Bengali font. **Your desktop app should bundle Noto Sans Bengali** (SIL OFL) and inject it into the EPUB's CSS at render time. This gives you full control over typography.

### What about the scanned PDFs?
The `নির্ঘণ্ট:` (Index:) namespace PDFs/DjVu are **image-only scans** (no text layer), 10–100MB+, not searchable. They're the original source artifacts, not reading material. **Don't ship them as the primary format.** If you ever want to offer "original scan" links, store those on R2 (size is no problem there) and link them as a secondary download per book. But for a reading catalog, EPUB from proofread text is the right call.

---

## 2. Hosting — Why R2, not sharded Pages

### The constraint check
Your hard constraint: "static JSON + static files, no dynamic things." Let's verify R2 qualifies:

> *"Public Bucket is a feature that allows users to expose the contents of their R2 buckets directly to the Internet… via a custom domain under your control."*
> — [developers.cloudflare.com/r2/buckets/public-buckets](https://developers.cloudflare.com/r2/buckets/public-buckets)

A public R2 bucket on a custom domain serves objects with correct `Content-Type`, `Cache-Control`, `ETag` — **no Worker, no Pages Function, no code execution**. It is static serving. This satisfies your constraint.

### Limits comparison

| | Cloudflare Pages (sharded) | Cloudflare R2 (public bucket) |
|---|---|---|
| Max files / objects | 20,000 per site (free) / 100,000 (paid $20/mo) | **Unlimited** |
| Max single file size | **25 MiB** (dealbreaker for big PDFs) | **5 TiB** |
| File-count sharding needed | Yes (multiple sites) | **No** |
| Cross-site URL coordination | Yes (absolute URLs) | N/A (one domain) |
| Incremental update | Per-site full redeploy | **Per-object upload** (`wrangler r2 object put`) |
| Bandwidth / egress | Free & unlimited | **Free (zero egress)** |
| Storage free tier | (no storage quota concept) | 10 GB-month free |
| Operational complexity | Medium-high (N deployments) | **Minimal** (one bucket) |

### Cost at your scale
- ~618 books × ~1.5MB avg EPUB ≈ **~900 MB** total content + a few MB catalog.
- R2 free tier: 10 GB storage + 10M reads/month. **You stay in the free tier. Cost ≈ $0.**
- Even at 20,000 books × 2MB = 40GB: storage = $0.015/GB × 30GB (above free) ≈ **$0.45/month**, egress still free.
- For comparison, Pages would also be free but you'd pay in operational pain (sharding) and hit the 25MB wall on any large file.

### Optional: a small Pages site
If you want a project landing page or a web-based catalog browser in addition to the desktop app, put **only the app shell** (index.html, JS, CSS, small icons) on a single Cloudflare Pages site (a few hundred files, well under 20k). It references R2 URLs for all book content and catalog JSON via absolute URLs. This keeps the "no dynamic" rule: Pages serves static HTML/JS, R2 serves static data. No Functions.

---

## 3. Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 1 — SCRAPER (Python + mwclient, scheduled host, NOT CF)   │
│  • list=recentchanges since last_run (delta) OR categorymembers │
│    of "পাঠকের জন্য প্রস্তুত" (ready for readers) for bootstrap    │
│  • For each book: fetch metadata (prop=info, revisions,         │
│    categories, author) + generate EPUB (local WSexport or parse)│
│  • Emit: catalog JSON + EPUB files + manifest                   │
│  • 1 req/sec, maxlag=5, compliant UA, 429 backoff               │
└──────────────────────────────┬──────────────────────────────────┘
                               │ wrangler r2 object put (per changed object)
┌──────────────────────────────▼──────────────────────────────────┐
│ STAGE 2 — STORAGE / SERVING (Cloudflare R2, public bucket)      │
│  Bucket: bnws  ·  Custom domain: e.g. bnws.yourdomain.org       │
│                                                                 │
│  /manifest.json                 ← entry point (version, hashes) │
│  /catalog/index.json            ← all books (metadata + URLs)   │
│  /catalog/authors.json          ← author → books                │
│  /catalog/categories.json       ← category → books              │
│  /books/{pageid}.epub           ← one EPUB per book             │
│  /books/{pageid}/cover.jpg      ← optional cover                │
│  /books/{pageid}/scan.pdf       ← optional original scan        │
│                                                                 │
│  Pure static. No Worker. Cache-Control + ETag on every object.  │
└──────────────────────────────┬──────────────────────────────────┘
                               │ HTTPS GET (static)
┌──────────────────────────────▼──────────────────────────────────┐
│ STAGE 3 — DESKTOP APP                                           │
│  1. GET /manifest.json → check generated_at vs cached           │
│  2. If changed: GET /catalog/*.json, rebuild in-memory indices  │
│  3. Browse/search locally (no network)                          │
│  4. On open: GET /books/{pageid}.epub, verify sha256, cache     │
│  5. Render with bundled EPUB lib + Noto Sans Bengali font       │
│  6. Offline: cached catalog + cached EPUBs                      │
└─────────────────────────────────────────────────────────────────┘
```

**Why the scraper is not on Cloudflare:** Workers/Pages Functions are JS/WASM with CPU+wall-time limits and can't run Python+mwclient or a long batch job. Run the scraper on a scheduled host (GitHub Actions cron is the simplest free option; a small VM/container if you need <daily cadence). It pushes *static objects* to R2 — R2 does the serving, no compute involved.

---

## 4. Catalog JSON Schema

All catalog files live in the same R2 bucket under `/catalog/`. The desktop app fetches `manifest.json` first, then the catalog chunks it points to.

### `manifest.json` (entry point)
```json
{
  "schema_version": 1,
  "generated_at": "2026-07-08T12:00:00Z",
  "pipeline_version": "1.0.0",
  "base_url": "https://bnws.yourdomain.org",
  "catalog": {
    "index_url": "https://bnws.yourdomain.org/catalog/index.json",
    "index_sha256": "a1b2c3d4...",
    "authors_url": "https://bnws.yourdomain.org/catalog/authors.json",
    "authors_sha256": "f6e5d4c3...",
    "categories_url": "https://bnws.yourdomain.org/catalog/categories.json",
    "categories_sha256": "1a2b3c4d..."
  },
  "stats": {
    "total_books": 618,
    "total_authors": 2408,
    "total_categories": 618
  }
}
```

### `catalog/index.json` (full book listing)
```json
{
  "version": "2026-07-08T12:00:00Z",
  "books": [
    {
      "pageid": 12345,
      "title": "পথের পাঁচালী",
      "author_pageids": [678],
      "category_pageids": [101, 102],
      "namespace": 0,
      "proofread_quality": "validated",
      "page_count": 234,
      "source_url": "https://bn.wikisource.org/wiki/পথের_পাঁচালী",
      "source_revid": 987654,
      "license": "CC BY-SA 4.0",
      "file": {
        "format": "epub",
        "url": "https://bnws.yourdomain.org/books/12345.epub",
        "sha256": "e3b0c44298fc1c14...",
        "size_bytes": 1234567,
        "scraped_at": "2026-07-01T10:00:00Z"
      }
    }
  ]
}
```

### `catalog/authors.json`
```json
{
  "version": "2026-07-08T12:00:00Z",
  "authors": [
    {
      "pageid": 678,
      "name": "বিভূতিভূষণ বন্দ্যোপাধ্যায়",
      "source_url": "https://bn.wikisource.org/wiki/লেখক:বিভূতিভূষণ_বন্দ্যোপাধ্যায়",
      "book_pageids": [12345, 12346, 12347]
    }
  ]
}
```

### `catalog/categories.json`
```json
{
  "version": "2026-07-08T12:00:00Z",
  "categories": [
    {
      "pageid": 101,
      "name": "বাংলা উপন্যাস",
      "source_url": "https://bn.wikisource.org/wiki/বিষয়শ্রেণী:বাংলা_উপন্যাস",
      "book_pageids": [12345, 23456, 34567]
    }
  ]
}
```

### Schema notes
- **`pageid` is the primary key everywhere** — stable MediaWiki integer, survives renames, natural scraper output.
- **`sha256` on every file** — desktop app verifies integrity and skips re-downloads when unchanged.
- **`source_revid`** — the pipeline compares live revid vs stored to detect changes for incremental runs.
- **Flat arrays, not nested** — easy to iterate/filter/search client-side; app loads `index.json` once and builds in-memory maps.
- **Single-file catalog (not per-author/per-category files) for now** — at 2,408 authors + 618 categories, `authors.json` ≈ 500KB and `categories.json` ≈ 200KB. Split into per-entity files only if author count grows past ~10k.
- **`index.json` size projection**: ~500 bytes/book × 618 = ~300KB. At 10k books ≈ 5MB. At 50k books ≈ 25MB — at that point chunk by first-letter or pageid-range: `catalog/index-a-f.json`, etc. The manifest already supports arbitrary chunk URLs.

---

## 5. Desktop App Flow

```
1. BOOTSTRAP
   GET https://bnws.yourdomain.org/manifest.json
   Compare generated_at against locally cached version.
   If unchanged → use cached catalog, skip to step 4.

2. CATALOG SYNC (only if manifest changed)
   GET catalog.index_url  → verify sha256 → parse
   GET catalog.authors_url, catalog.categories_url → verify → parse
   Build in-memory indices:
     books_by_pageid, books_by_author, books_by_category, title search

3. BROWSE / SEARCH
   All local. No network. Author tab, category tab, search box.

4. OPEN BOOK
   Read book.file.url from catalog entry.
   GET url → verify sha256 → write to ~/.bnws/cache/{pageid}.epub

5. RENDER
   EPUB reader lib + bundled Noto Sans Bengali.

6. OFFLINE
   Cached catalog + cached EPUBs work with no connection.
   "Update available" badge when a cached EPUB's sha256 differs from new catalog.

7. REFRESH
   User-triggered or periodic (e.g. daily TTL on manifest).
   Re-fetch manifest → re-sync catalog if changed → re-download only changed EPUBs.
```

---

## 6. Pipeline Integration

### Bootstrap (first run)
1. Enumerate "ready for readers" books: `list=categorymembers&cmtitle=বিষয়শ্রেণী:পাঠকের_জন্য_প্রস্তুত` (verify exact category name via API — the recon noted the test returned empty, may need the Bengali category name or Index progress status instead).
2. For each book: fetch metadata (`prop=info|revisions|categories`, resolve author via templates/links), generate EPUB.
3. Write `catalog/*.json` + `books/{pageid}.epub`.
4. Upload all to R2: `wrangler r2 object put bnws/books/12345.epub --file=...` with `--content-type`/`--cache-control`.
5. Upload `manifest.json` last (it's the atomic "switch" — desktop apps only see a consistent catalog once manifest is updated).

### Incremental (periodic)
1. `list=recentchanges&rcstart={last_run}&rcnamespace=0` → changed page titles.
2. Intersect with known "ready" set (a book may have been promoted/demoted).
3. For each changed book: re-fetch metadata, re-generate EPUB only if `source_revid` changed.
4. Re-generate `catalog/*.json` (cheap — full regen from local DB of known books).
5. Upload only changed EPUB objects + changed catalog files + updated manifest.
6. Persist new `last_run_timestamp`.

### Deployment target
- R2 bucket `bnws` with custom domain `bnws.yourdomain.org`.
- Set `Cache-Control: public, max-age=86400` on catalog JSON (revalidate daily), `max-age=2592000, immutable` on EPUBs (they're content-addressed by sha256 in the catalog — a changed EPUB gets a new sha256, so the URL path staying the same is fine because the catalog entry's sha256 tells the app to re-fetch).
  - Alternative: make EPUB URLs content-addressed (`/books/{pageid}/{sha256[:12]}.epub`) for true immutability + aggressive CDN caching. Slightly more complex; optional.

---

## 7. Scope Decision — How Many Books?

Bengali Wikisource stats (live): 12,137 files, 2,408 authors, **618 books ready for readers**, 88,461 proofread pages, 13,929 validated pages, 67 fully validated books, 38,435 main-namespace articles.

| Scope | Count | Files in R2 | Verdict |
|---|---|---|---|
| Fully validated books | 67 | ~67 | Too small — misses good content |
| **Ready for readers** | **618** | **~620 + catalog** | **Recommended start** — complete, proofread works |
| All main-ns articles | 38,435 | ~38k | Many stubs/WIP/redirects — noisy, but R2 handles it fine if you want breadth |

**Start with 618 "ready for readers."** It's a clean, complete catalog. R2 has no file-count limit, so expanding to more later is just re-running the pipeline with a broader filter — no re-architecture. The catalog schema and R2 layout scale to 38k+ without change.

---

## 8. License Compliance (CC BY-SA 4.0)

- Every EPUB must carry attribution to the original authors + Wikisource contributors.
- WSexport EPUBs include a credits page (contributors list) — satisfies this if you use WSexport.
- If you build EPUBs yourself from parse API HTML, **you must inject an attribution/credits page**. Each work page has a "ভাষ্য" (credits) link; fetch contributor list via `prop=revisions` contributors or the credits endpoint and embed it.
- The catalog `index.json` includes `license: "CC BY-SA 4.0"` and `source_url` per book — keep these so the desktop app can display attribution.
- If you modify content (you shouldn't — ship proofread text as-is), ShareAlike requires the derivative to also be CC BY-SA.

---

## 9. Open Questions Before Building

1. **EPUB generation path:** self-host WSexport (Docker) vs. build-from-parse-HTML? Self-host WSexport is less work if its Docker image is solid; build-from-HTML is more control + fewer moving parts. Want me to validate the WSexport Docker image and a sample Bengali EPUB?
2. **Scope:** Confirm 618 "ready for readers" as v1, or go broader (all main-ns)?
3. **Scans:** Ship original scanned PDFs as a secondary per-book download (on R2, size is no issue), or skip entirely?
4. **Web UI:** Desktop app only, or also a small Pages site for browser-based browsing?
5. **Domain:** Do you have a Cloudflare-managed domain for the R2 custom domain (e.g. `bnws.yourdomain.org`)? Or use the `*.r2.dev` subdomain Cloudflare provides?
6. **Cadence:** How often should the pipeline run? Daily (recentchanges works great) vs weekly/monthly?
7. **Search:** Does the desktop app need full-text search across book contents? If yes, the pipeline should emit a pre-built search index (e.g. a minisearch/lunr serialized index) to R2 alongside the catalog.

---

## 10. Comparison: Your Original Plan vs. This Proposal

| | Your plan (sharded Pages) | This proposal (R2) |
|---|---|---|
| File-count limit | Worked around by sharding into N sites | Not a concern (unlimited objects) |
| 25MB file-size limit | Would block large scans; EPUBs mostly OK | Not a concern (5TB max) |
| Sites to manage | 1 master + N content sites | 1 bucket (+ optional 1 Pages site for UI) |
| Cross-references | Absolute URLs across sites | Single domain |
| Incremental update | Per-site redeploy | Per-object upload |
| "No dynamic" | ✅ static Pages | ✅ static R2 public bucket |
| Cost | Free | Free (within 10GB) |
| Complexity | Medium-high | Low |

**Bottom line:** R2 gives you everything Pages sharding does, removes both hard limits, cuts operational complexity, and still satisfies "no dynamic things." Unless you have a specific reason to use Pages (e.g. you want a web UI deployed via git), go with R2.

---

## Sources
- R2 public buckets: https://developers.cloudflare.com/r2/buckets/public-buckets/
- R2 limits: https://developers.cloudflare.com/r2/platform/limits/
- R2 pricing: https://developers.cloudflare.com/r2/pricing/
- Pages limits: https://developers.cloudflare.com/pages/platform/limits/
- WSexport: https://wikisource.org/wiki/Wikisource:WS_Export · code: https://gitlab.wikimedia.org/toolforge-repos/wsexport/
- WSexport font change (PR #230): system fonts, no embedding
- Anubis PoW block on hosted WSexport: blocks wget/python-requests from cloud
- MediaWiki parse API (transclusion-resolving HTML): https://www.mediawiki.org/wiki/API:Parsing_wikitext
- REST cached HTML: https://bn.wikisource.org/api/rest_v1/page/html/TITLE
- Bengali Wikisource stats: https://bn.wikisource.org/wiki/উইকিসংকলন:প্রধান_পাতা
