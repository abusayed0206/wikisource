# Local Test Results — bn.wikisource.org API + EPUB Generation

**Date:** 2026-07-09
**Machine:** Windows, Python 3.14.2, pandoc available, no calibre
**Script:** `test_api.py` (stdlib urllib, no dependencies)
**Scope:** Small-scale — one book end-to-end, all key API endpoints exercised.

---

## 1. Environment

| Tool | Status |
|---|---|
| Python | 3.14.2 at `C:\Python314\python.exe` |
| `requests` | 2.32.5 (available, but test uses stdlib `urllib` — zero deps) |
| `mwclient` | NOT installed (not needed for the test; would `pip install mwclient` for the real pipeline) |
| `pandoc` | ✅ `C:\Program Files\Pandoc\pandoc.exe` |
| `ebook-convert` (calibre) | NOT found |

---

## 2. API Responses — What the API Actually Returns

### 2a. siteinfo (statistics + namespaces)
`action=query&meta=siteinfo&siprop=namespaces|statistics|general`

**Live statistics:**
```
pages: 617,606   articles: 38,435   edits: 1,988,592
images: 5,442    users: 21,874      activeusers: 50   admins: 4
cirrussearch-article-words: 16,997,163
```
`wikiid: bnwikisource`, `lang: bn`, `mainpage: উইকিসংকলন:প্রধান পাতা`

**⚠️ CRITICAL — namespace IDs differ from standard Wikisource.** Verified live:
| Namespace | Bengali | ID | content? |
|---|---|---|---|
| Author | লেখক | **100** | ✅ |
| Index | নির্ঘণ্ট | **102** | ✅ |
| Page | পাতা | **104** | ✅ |
| Portal | প্রবেশদ্বার | 106 | |
| Publisher | প্রকাশক | 108 | |
| Work | রচনা | **110** | |
| Translation | অনুবাদ | **114** | |

The earlier recon assumed standard IDs (Author=108, Index=106, Translation=1198) — **those are wrong for bn.wikisource**. RECON.md has been corrected. This is exactly why "never hardcode, always read siteinfo at bootstrap" matters.

### 2b. "Ready for readers" category — WORKS
`list=categorymembers&cmtitle=বিষয়শ্রেণী:পাঠকের_জন্য_প্রস্তুত&cmlimit=10`
- Returned 10 members + a `cmcontinue` token (more exist — paginate to get all ~618).
- All `ns=0`, `type=page`. Sample: `৮০ দিনে ভূপ্রদক্ষিণ` (pageid 868164), `অগ্নিপরীক্ষা`, `অনুসন্ধান`, etc.
- The category name `বিষয়শ্রেণী:পাঠকের জন্য প্রস্তুত` is correct and populated.

### 2c. Raw wikitext of a work page — JUST A TRANCLUSION DIRECTIVE
`prop=revisions&titles=৮০ দিনে ভূপ্রদক্ষিণ&rvprop=content` → 4,124 chars
```
<pages index="৮০ দিনে ভূপ্রদক্ষিণ - রাজেন্দ্রলাল আচার্য.pdf" from=1 to=9 header=প্রচ্ছদ/>
{{ppb}}
{{AuxTOC| ... table of contents links ... }}
```
**Key insight:** The work page's raw wikitext is NOT the book text — it's a `<pages/>` ProofreadPage transclusion tag + a TOC. The actual text lives in the `পাতা:` (Page:) namespace. **You cannot scrape book text from raw wikitext of the work page.** You MUST use `action=parse` (resolves transclusions) or the REST `page/html` endpoint.

### 2d. Rendered HTML via action=parse — THE REAL BOOK TEXT
`action=parse&page=৮০ দিনে ভূপ্রদক্ষিণ&prop=text|wikitext|revid|categories` → **73,895 chars (~72KB)** of rendered HTML.
- This resolves the `<pages/>` transclusion → full proofread book text. This is the EPUB source.
- Categories returned (12): `পাঠকের_জন্য_প্রস্তুত`, `জুল_ভার্ন_রচিত` (by Jules Verne), `উপন্যাস` (novel), `অনুবাদ_সাহিত্য` (translated lit), `পাবলিক_ডোমেইন_পুরাতন` (public domain), `ফরাসি_সাহিত্য` (French lit), `শিশুতোষ_কল্পকাহিনী` (children's fiction). **Categories give author + genre + license for free** — great for catalog building.

### 2e. REST page/html — alternative EPUB source (Parsoid)
`/api/rest_v1/page/html/...` → **114,558 bytes (~112KB)**. Larger than parse output (more data attributes/metadata). Both are valid EPUB sources; parse output is leaner.

### 2f. REST page/summary — RICH METADATA FOR THE CATALOG
`/api/rest_v1/page/summary/...` → JSON with:
- `wikibase_item: Q120441744` (Wikidata link!)
- `thumbnail.source` / `originalimage.source` → **cover image URL** (upload.wikimedia.org)
- `pageid`, `revision`, `timestamp`, `lang`, `dir`, `content_urls`
- **This single endpoint gives cover image + Wikidata ID + revision for the catalog entry.**

### 2g. recentchanges — WORKS for delta detection
`list=recentchanges&rcnamespace=0&rclimit=5` → last 5 main-ns edits with timestamps, revids, users, byte deltas. `rccontinue` token for pagination. ⚠️ 30-day window — see monthly-cadence note below.

### 2h. allpages — WORKS for full enumeration
`list=allpages&apnamespace=0&aplimit=5` → pageids + titles, `apcontinue` for pagination.

---

## 3. EPUB Generation Test — WORKS

Converted the rendered HTML to EPUB with pandoc (no calibre needed):

| Source HTML | EPUB size | Chapter size |
|---|---|---|
| `action=parse` output (72KB) | **11,205 bytes (10.9 KB)** | 69,605 bytes |
| REST `page/html` output (112KB) | **13,016 bytes (12.7 KB)** | — |

**EPUB structure (valid):** `mimetype`, `META-INF/container.xml`, `EPUB/content.opf`, `EPUB/toc.ncx`, `EPUB/nav.xhtml`, `EPUB/text/title_page.xhtml`, `EPUB/styles/stylesheet1.css`, `EPUB/text/ch001.xhtml`.

**Bengali preserved:** The EPUB's XHTML declares `lang="bn" xml:lang="bn"` UTF-8; chapter is 61KB of Bengali text. (PowerShell console shows `??` for Bengali glyphs — that's a console-codepage display issue, not an EPUB problem.)

### ⚠️ Images NOT embedded (expected)
Pandoc tried to fetch remote images from `upload.wikimedia.org` and got **HTTP 403** — Wikimedia requires a User-Agent header and pandoc doesn't set one. The EPUBs therefore contain text only (no cover/illustrations). For the real pipeline, either:
1. **Download images separately** in the scraper (with a compliant User-Agent) and pass them to pandoc via `--resource-path`, OR
2. **Strip image tags** from the HTML before conversion (simplest; text-only EPUBs are tiny and fine for a reading app), OR
3. **Rewrite image URLs** to point at your R2 bucket where you've mirrored the images.

The 403 message itself confirms Wikimedia's User-Agent policy is enforced on `upload.wikimedia.org` too — the scraper must set a UA for *all* requests, including image downloads.

---

## 4. R2 Cost & Safety — Answers to Your Questions

### Q: Can the catalog fit in 2–4 GB?
**Yes, easily.** 618 books × ~1.5MB avg EPUB ≈ **~900 MB**. That's 9% of the 10GB free tier. Even at 2GB you have 2× headroom; at 4GB, 4×. You'd need ~6,800 books at 1.5MB to exit the free tier.

### Q: What if I add a custom domain + immutable cache?
**This is the right move and it works.** A custom domain on an R2 public bucket routes through Cloudflare's CDN edge. With `Cache-Control: public, max-age=31536000, immutable`:
- **Edge cache hits bypass R2 entirely → zero Class B (read) operations billed.** Confirmed by Cloudflare's own cost-optimization docs: "cached objects do not hit R2 and reduces Class B reads."
- ⚠️ **You must add a "Cache Everything" page rule** — by default Cloudflare only caches certain file types, and `.epub`/`.json` are not in that default list. Without the rule, requests still hit R2 origin.
- Smart Tiered Cache is also available to further reduce origin load.
- Content-addressed URLs (`/books/{pageid}/{sha256[:12]}.epub`) maximize cache warmth: unchanged content = same URL = warm cache = free reads.

### Q: What if the automated pipeline re-writes files repeatedly and exceeds 10GB / causes surprise bills?
**Quantified — there is no realistic path to a surprising bill at your scale:**

| Scenario | Cost |
|---|---|
| Normal monthly pipeline (620 writes) | **$0.00** (0.06% of the 1M free Class A ops) |
| Storage at 900MB | **$0.00** (9% of 10GB free) |
| Storage at 20GB | $0.15/mo |
| Storage at 200GB | $2.85/mo |
| Bug: tight write loop, 1,000 writes/sec for 1 hour | ~$11.70 |
| Bug: 10 writes/sec for a full 30-day month (worst realistic) | ~$112 |
| Reads (with immutable cache, edge hits) | **$0.00** (cache hits don't hit R2) |
| Reads (without cache, 10M/month) | **$0.00** (10M free) |

**Key facts:**
- **No hard spending cap exists** for R2 — only email budget alerts (informational, don't pause service).
- **Deletes are FREE** (not Class A or B) — cleanup of orphaned content-addressed versions costs nothing.
- **`ListObjects` counts as Class A** — avoid listing the bucket in the pipeline hot path.
- Billing accrues automatically past the free tier; free allowances reset monthly.

**Recommended safeguards (make surprise bills impossible):**
1. Set **budget alerts at $1 and $5** (Dashboard → Billing → Billable Usage). Since normal spend is $0, any alert means a bug.
2. Set a **per-product usage notification** on R2 Class A ops at 50,000/month (80× your normal 620).
3. **Pipeline self-limiter**: abort if `writes_this_run > 5,000` (8× normal).
4. **Content-addressed keys**: re-writing unchanged content overwrites the same key (no new object, no storage bloat).
5. **Conditional writes** (`If-None-Match`): skip uploading unchanged objects entirely.
6. Use a **read-only API token** for any public-facing access; separate write-capable token only for the pipeline.

---

## 5. Monthly Cadence (GitHub Actions) — Important Note

`list=recentchanges` only covers **30 days** (`$wgRCMaxAge`). A monthly cron is right at the edge — if the run slips even one day late, you miss changes.

**Better approach for monthly at this scale (618 books):** skip recentchanges entirely. Each run:
1. Re-enumerate `বিষয়শ্রেণী:পাঠকের জন্য প্রস্তুত` (paginate `cmcontinue` — ~2 API calls for 618 items).
2. For each book, fetch `prop=revisions&rvprop=ids|timestamp` (one call, or batch 50/call via `titles=`).
3. Compare `revid` to your stored value. Only re-generate EPUB + re-fetch metadata if `revid` changed.
4. Detect books that left the category (were in your DB, not in the new list) → mark removed.

At 618 books, this is ~13 batched API calls (50 titles each) + EPUB regen only for changed books. ~15 minutes total, well within GitHub Actions limits. No dependence on the 30-day recentchanges window.

---

## 6. Files Produced

| File | What |
|---|---|
| `test_api.py` | The test script (stdlib, reusable) |
| `test_book_rendered.html` | `action=parse` rendered HTML of the test book (72KB) |
| `test_book_rest.html` | REST `page/html` of the test book (112KB) |
| `test_book_parse.epub` | EPUB from parse HTML (11KB, text-only, no images) |
| `test_book_rest.epub` | EPUB from REST HTML (13KB, text-only, no images) |

---

## 7. Summary — Answers to Your 5 Questions

1. **GitHub Action monthly:** Works. Don't rely on recentchanges (30-day window is too tight for monthly) — re-enumerate the "ready for readers" category and compare `revid` per book instead. ~15 min/run.
2. **R2 sizing + immutable cache:** 900MB fits in 2–4GB with huge headroom (free tier is 10GB). Immutable cache + custom domain + "Cache Everything" page rule = edge cache hits bypass R2 = zero read billing. Content-addressed URLs maximize this.
3. **Unexpected bills:** Quantified above. Normal = $0. Worst-case runaway pipeline for a full month = ~$112. Set $1/$5 budget alerts + a pipeline write-limiter and it's effectively impossible. Deletes are free.
4. **What the API returns:** See section 2 — siteinfo (stats + corrected namespaces), categorymembers (ready-for-readers list), revisions (raw wikitext = transclusion directive, NOT book text), parse (rendered HTML = real book text, 72KB), REST summary (cover image URL + Wikidata ID + revision), recentchanges, allpages. All working, all Bengali-correct.
5. **Local test:** Done. API responds correctly to all endpoints; pandoc produces valid Bengali EPUBs (11–13KB text-only). Images need separate handling (Wikimedia 403s pandoc's no-UA fetches). Test book: `৮০ দিনে ভূপ্রদক্ষিণ` (Around the World in 80 Days, Bengali).
