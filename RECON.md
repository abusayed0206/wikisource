# Bengali Wikisource — Scraping & Serving Reconnaissance

**Target:** `https://bn.wikisource.org/wiki/উইকিসংকলন:প্রধান_পাতা` (Bengali Wikisource Main Page)
**Goal:** Periodic scrape pipeline → store → serve via Cloudflare API.
**Status:** Reconnaissance only. No scraper has been run. This document is the foundation for the build.

---

## 0. TL;DR — Key Decisions

| Question | Answer |
|---|---|
| Use `Wikipedia-API` PyPI package? | **No.** It hardcodes `wikipedia.org`, cannot target `bn.wikisource.org`, and only returns TextExtracts (no raw wikitext, no `allpages`). |
| What to use instead? | **`mwclient`** (Python, sync) for the scraper. Falls back to direct `requests` against the Action API if needed. `pywikibot` is overkill. |
| Which API surface? | **MediaWiki Action API** (`/w/api.php`) for listing + wikitext + deltas. **REST API** (`/api/rest_v1/`) for cached HTML reads at high volume. |
| How to detect changes between runs? | `list=recentchanges` (30-day window) for frequent runs; `prop=revisions&rvprop=timestamp` / `prop=info` (`touched`/`lastrevid`) for per-page checks; full XML dumps for infrequent (>30d) runs. |
| Where does the scraper run? | **Not on Cloudflare Workers** (Python + long-running). Run on a scheduled host (GitHub Actions cron / a small VM / Cloudflare Cron Trigger → Queue → container). |
| Where is data stored? | **R2** for large blobs (wikitext/HTML/dumps), **D1** for structured metadata (titles, timestamps, namespaces), **KV** for hot small lookups. |
| How is it served? | **Cloudflare Workers** reading from R2/D1/KV, with `Cache-Control` + `ETag` for CDN caching. |
| Rate limit budget | 200 req/min anonymous (with compliant User-Agent). Plan for **1 req/sec serial**, `maxlag=5`, exponential backoff on HTTP 429. |

---

## 1. The Target Site — What's Actually There

The Main Page (`উইকিসংকলন:প্রধান_পাতা`, pageid `1`, ns `4`) is **a single template transclusion** — its raw wikitext is essentially `{{প্রধান পাতা}}`. The visible portal is the *rendered* output of that template. This matters: to scrape "the main page content" you must parse HTML, not read wikitext.

### Page sections (rendered)
1. **নির্বাচিত রচনা** — Featured Text (excerpt + "read the rest" link)
2. **নতুন রচনা** — New Texts (links to main-namespace articles)
3. **উইকিসংকলন অনুসন্ধান** — Search (links to Sangkalak toolforge catalog)
4. **মাসের মুদ্রণ সংশোধন** — Monthly Proofread (links to `নির্ঘণ্ট:` Index PDFs)
5. **আজকের দিনে** — On this day (births/deaths)
6. **পরিসংখ্যান** — Statistics
7. **সহপ্রকল্প** — Sister projects
8. **প্রকাশস্থান মানচিত্র** — Publication place map

### Content types linked from the portal
- **Books / works** — main namespace articles (e.g. `বড়দিদি`, `লাল সিংহ`, `সীতার বনবাস`, `সাম্য`)
- **Authors** — `লেখক:` namespace (e.g. `লেখক:শরৎচন্দ্র চট্টোপাধ্যায়`, `লেখক:রবীন্দ্রনাথ ঠাকুর`)
- **Index files** — `নির্ঘণ্ট:` namespace, scanned PDF/DjVu backing files (e.g. `নির্ঘণ্ট:প্রবাস-চিত্র - জলধর সেন (১৯০৫).pdf`)
- **Categories** — `বিষয়শ্রেণী:` (by author, proofread status, validation status)

### Live site statistics (as observed)
12,137 files · 2,408 authors · 618 books ready for readers · 50 active volunteers · 88,461 proofread pages · 13,929 validated pages · 67 fully validated books · 19,628 indexed pages (100.00%)

### Language, script, license
- Language: Bengali (`bn`), Bengali script, **LTR** (no RTL concerns)
- No LanguageConverter variants enabled on `bn.wikisource.org`
- License: **CC BY-SA 4.0** (must be preserved/attributed in any served output)
- Last observed edit of the main page: `oldid=1955435`, 8 June 2026

---

## 2. API Surfaces Available

Three distinct API surfaces exist on `bn.wikisource.org`:

| Surface | Base URL | Style | Best for |
|---|---|---|---|
| **Action API** | `https://bn.wikisource.org/w/api.php` | Parameter-dispatch (`action=`) | Listing, metadata, wikitext, deltas, bulk via generators |
| **Wikimedia REST API** | `https://bn.wikisource.org/api/rest_v1/` | RESTful paths | Cached HTML/summary reads at high volume |
| **Core REST API** | `https://bn.wikisource.org/w/rest.php/v1/` | RESTful paths | Page CRUD, search, history, transforms |

**For this pipeline, the Action API is primary** (it's the only one that does `allpages`, `recentchanges`, raw wikitext, and generators). The REST API is a good secondary for serving cached HTML.

### Discovery endpoints
- `?action=help&format=json` — full module tree
- `?action=help&modules=query%2Ballpages&format=json` — per-module help
- `https://bn.wikisource.org/wiki/Special:ApiSandbox` — interactive explorer
- `?action=query&meta=siteinfo&siprop=namespaces|namespacealiases|general|ratelimits&format=json` — site config (run once at bootstrap; **never hardcode namespace IDs**)

---

## 3. Namespaces (Wikisource-specific)

Wikisource adds namespaces beyond standard MediaWiki. **Always verify with `meta=siteinfo&siprop=namespaces`** — the IDs below are **VERIFIED from the live bn.wikisource.org API on 2026-07-09** (run `test_api.py`). ⚠️ bn.wikisource uses **non-standard IDs** that differ from most other Wikisource editions — do not assume the standard values.

| Canonical | Bengali prefix | ID | Talk | content? | Notes |
|---|---|---|---|---|---|
| Main | (none) | 0 | 1 | ✅ | Finished works |
| Project | উইকিসংকলন | 4 | 5 | | Project pages (Main Page lives here) |
| File | চিত্র | 6 | 7 | | |
| Template | টেমপ্লেট | 10 | 11 | | |
| Help | সাহায্য | 12 | 13 | | |
| Category | বিষয়শ্রেণী | 14 | 15 | | |
| **Author** | লেখক | **100** | 101 | ✅ | ⚠️ NOT 108 (standard is 108) |
| **Index** | নির্ঘণ্ট | **102** | 103 | ✅ | ⚠️ NOT 106 (standard is 106). ProofreadPage source file |
| **Page** | পাতা | **104** | 105 | ✅ | ProofreadPage — one scanned page each |
| Portal | প্রবেশদ্বার | 106 | 107 | | ⚠️ This is Portal, NOT Index |
| Publisher | প্রকাশক | 108 | 109 | | ⚠️ This is Publisher, NOT Author |
| **Work** | রচনা | **110** | 111 | | ⚠️ NOT 100 |
| **Translation** | অনুবাদ | **114** | 115 | | ⚠️ NOT 1198 |
| Module | মডিউল | 828 | 829 | | |
| Event | ইভেন্ট | 1728 | 1729 | | |

The **ProofreadPage** extension gives the `Page:` namespace a `quality` field (0=Without text, 1=Not proofread, 2=Problematic, 3=Proofread, 4=Validated) — exposed via `prop=proofread`. This is core to Wikisource and worth capturing in your data model.

---

## 4. Content Types & Data Formats

| What you want | Endpoint | Content-Type | Notes |
|---|---|---|---|
| Raw wikitext | `action=query&prop=revisions&rvprop=content&rvslots=main` | `application/json` (wikitext inside) | Templates NOT expanded. `rvlimit` capped at 50 when `rvprop=content`. |
| Raw wikitext (plain) | `/w/index.php?title=PAGE&action=raw` | `text/plain` | No JSON wrapper, no metadata. |
| Rendered HTML | `action=parse&prop=text` | `application/json` (HTML inside) | Templates expanded. |
| Rendered HTML (cached) | `/api/rest_v1/page/html/PAGE` | `text/html; charset=utf-8` | CDN-backed, ~200 req/s. ETag includes revision/tid. |
| Summary/extract | `/api/rest_v1/page/summary/PAGE` | `application/json` | First sentences, plain + HTML. |
| Page metadata | `prop=info|pageprops|categoryinfo` | `application/json` | `pageid`, `touched`, `lastrevid`, `length`. |
| Categories/templates | `prop=categories|templates` | `application/json` | |
| Proofread quality | `prop=proofread` | `application/json` | Page: namespace only. |
| XML export | `/wiki/Special:Export/PAGE` | `text/xml` | Add `&history=1` for all revisions. |
| RSS/Atom | `action=feedrecentchanges` | `application/rss+xml` or `atom+xml` | |
| Full dump | `https://dumps.wikimedia.org/bnwikisource/` | `.xml.bz2` | Files are `bnwikisource-*` (NOT `bnwiki-*`). |

### Wikitext vs HTML vs extract — pick per use case
- **Wikitext** → archival, diffing, re-processing, faithful storage.
- **Rendered HTML** → display/serving to clients (templates resolved).
- **Extract** → previews, search snippets, AI feeds.

Recommendation: **store raw wikitext as the source of truth** in R2, and optionally pre-render HTML for serving. Re-render on change.

---

## 5. Listing & Bulk Fetching

### List all pages in a namespace
```
/w/api.php?action=query&list=allpages&apnamespace=0&aplimit=500&format=json&formatversion=2
```
Pagination via `continue.apcontinue` → `apcontinue`. `aplimit` max 500 (5000 for bots).

### Generators (most efficient — list + fetch in one call)
```
# All pages in namespace 104 + their wikitext (50 at a time due to rvprop=content)
/w/api.php?action=query&generator=allpages&gapnamespace=104&gaplimit=50&prop=revisions&rvprop=content&rvslots=main&format=json&formatversion=2

# All pages in namespace + metadata only (500 at a time)
/w/api.php?action=query&generator=allpages&gapnamespace=0&gaplimit=500&prop=info|pageprops&format=json&formatversion=2
```

### Category members
```
/w/api.php?action=query&list=categorymembers&cmtitle=বিষয়শ্রেণী:রবীন্দ্রনাথ_ঠাকুর_রচিত&cmlimit=500&format=json&formatversion=2
```

### Pages in an Index (ProofreadPage)
```
/w/api.php?action=query&list=proofreadpagesinindex&prppiititle=নির্ঘণ্ট:গীতাঞ্জলি_-_রবীন্দ্রনাথ_ঠাকুর.djvu&format=json&formatversion=2
```
**Gotcha:** Index→Page links are stored as **transclusions**, not links. Use `prop=templates&tlnamespace=104`, not `prop=links`.

---

## 6. Timestamps & Change Detection (critical for "run once in a while")

Revisions expose ISO 8601 UTC timestamps:
```
/w/api.php?action=query&prop=revisions&titles=PAGE&rvprop=timestamp|ids|user|size&format=json&formatversion=2
```
`prop=info` also gives `touched` (last cache invalidation) and `lastrevid`.

### Delta strategies (in order of preference)

**A. `list=recentchanges` — for runs ≤ 30 days apart**
```
/w/api.php?action=query&list=recentchanges&rcnamespace=0|104|106|108|1198&rcprop=title|ids|timestamp|user|comment|sizes&rclimit=500&rcstart={last_run}&format=json&formatversion=2
```
- ⚠️ `$wgRCMaxAge` = 30 days on Wikimedia wikis. Older changes are invisible here.
- ⚠️ `rctoponly` is a **boolean-by-presence** param — omit it entirely to disable; `rctoponly=false` actually *enables* it.

**B. Generator on recent changes — fetch changed pages + content in one pass**
```
/w/api.php?action=query&generator=recentchanges&grcstart={last_run}&grcend={now}&grcnamespace=0|104|106&prop=revisions&rvprop=content|timestamp&format=json&formatversion=2
```

**C. Per-page `touched`/`lastrevid` compare** — for a known watchlist of pages, compare stored vs live `touched`; only fetch content when changed.

**D. Full dump re-sync** — for runs > 30 days apart, download `bnwikisource-YYYYMMDD-pages-articles.xml.bz2` and reconcile against stored state.

### Recommended pipeline state
Persist after every run:
- `last_run_timestamp` (UTC ISO 8601)
- per-page: `title`, `ns`, `pageid`, `lastrevid`, `touched`, `content_hash` (sha256 of wikitext), `quality` (for Page: ns)

---

## 7. Rate Limits, Etiquette, Auth

| Client | Limit | Notes |
|---|---|---|
| Unidentified (no UA) | 10 req/min | Risk of IP block |
| Anonymous + compliant UA | **200 req/min** | This is the default budget |
| Authenticated (established) | 2,000 req/min | Login/OAuth/bot password |
| REST API (cached) | ~200 req/s | Shared pool, CDN-backed |

- **User-Agent is mandatory.** Format: `PipelineName/1.0 (https://github.com/you; you@example.com)`. Without it → 10 req/min and possible block.
- **`maxlag=5`** on every non-interactive request (pauses if DB lag > 5s).
- **HTTP 429** → honor `Retry-After`, exponential backoff.
- **Recommended pattern:** serial requests, ~1 req/sec, no concurrency, generators to minimize request count.
- **Auth options** (only if you outgrow 200/min): bot passwords (`Special:BotPasswords`, HTTP Basic), OAuth 2.0 client credentials, or cookie login. For a periodic read-only scraper, anonymous + good UA is almost certainly enough.

---

## 8. Bengali-Specific Considerations

- **URL encoding:** The Action API accepts raw Unicode Bengali in `titles=` (HTTP clients encode it). For REST path endpoints, percent-encode manually (UTF-8).
- **Underscores vs spaces:** MediaWiki canonicalizes spaces to `_`. Both work in API calls.
- **Namespace prefixes in `titles=`:** Use Bengali prefixes (`পাতা:`, `নির্ঘণ্ট:`, `লেখক:`, `অনুবাদ:`). English canonical aliases (`Page:`, `Index:`, etc.) usually work as aliases but prefer local.
- **Script:** Bengali is LTR, no RTL handling. Uses complex conjunct shaping — ensure Unicode-aware stack (Python 3 `str`, NFC normalization recommended).
- **Never** decode percent-encoded bytes as Latin-1 — always UTF-8.
- **Site code:** `bnwikisource`. Wikidata item: [Q20726423](https://www.wikidata.org/wiki/Q20726423).

---

## 9. Library Evaluation — `Wikipedia-API` (PyPI)

**Verdict: Do NOT use for this project.** Three fatal blockers:

1. **Hardcodes `wikipedia.org`.** `_build_url(language)` returns `https://{language}.wikipedia.org/w/api.php`. No `host`/`site` override. Cannot reach `bn.wikisource.org` without monkey-patching.
2. **No raw wikitext.** Uses `prop=extracts` (TextExtracts), not `action=parse`. Extracts strip templates, `<poem>`, `<pages/>` transclusion tags — destroying Wikisource-specific markup.
3. **No `list=allpages`.** Cannot enumerate a namespace — required for pipeline discovery.

It does handle Bengali UTF-8 fine (`language='bn'`), has async (`AsyncWikipedia`), enforces a User-Agent, and is MIT-licensed/maintained (v0.15.0, 2026-05). But it's the wrong tool.

### Use `mwclient` instead
```python
import mwclient
site = mwclient.Site('bn.wikisource.org', clients_useragent='Pipeline/1.0 (you@example.com)')
for page in site.allpages(namespace=0):          # ✅ namespace listing
    wikitext = page.text()                        # ✅ raw wikitext
    for rev in page.revisions(limit=1, prop='timestamp|ids'):  # ✅ delta detection
        last_modified = rev['timestamp']
```
- Custom host ✅ · raw wikitext ✅ · `allpages` ✅ · revisions ✅ · categories/links ✅
- Sync only (no async) — fine for a periodic batch job.
- Alternatives: `pywikibot` (works but heavy, 1000+ files), direct `requests` (full control, no abstraction), `mediawikiapi` (also hardcodes wikipedia.org — avoid).

---

## 10. Proposed Pipeline Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│ STAGE 1 — SCRAPER (Python + mwclient, scheduled, NOT on Workers) │
│  • Bootstrap: download bnwikisource-pages-articles.xml.bz2 dump  │
│    OR enumerate via generator=allpages (slower but simpler)      │
│  • Incremental: list=recentchanges since last_run_timestamp      │
│  • For each changed page: prop=revisions&rvprop=content          │
│  • Capture: title, ns, pageid, lastrevid, touched, quality,      │
│    wikitext (raw), optionally rendered HTML                      │
│  • 1 req/sec, maxlag=5, compliant UA, 429 backoff                │
│  • Write to: R2 (blobs) + D1 (metadata) + KV (hot lookups)       │
│  • Persist last_run_timestamp                                     │
└──────────────────────────────┬───────────────────────────────────┘
                               │ (push via API/SDK, not live serving)
┌──────────────────────────────▼───────────────────────────────────┐
│ STAGE 2 — STORAGE (Cloudflare)                                   │
│  • R2 bucket: wikitext + HTML blobs keyed by ns/title/sha        │
│  • D1: metadata table (title, ns, pageid, lastrevid, touched,    │
│         quality, content_hash, r2_key, scraped_at)               │
│  • KV: small hot indexes (e.g. author→works, latest N changes)   │
└──────────────────────────────┬───────────────────────────────────┘
                               │
┌──────────────────────────────▼───────────────────────────────────┐
│ STAGE 3 — SERVING (Cloudflare Workers, read-only)                │
│  • GET /works?ns=0&limit=...        → list from D1               │
│  • GET /work/:title                 → wikitext/HTML from R2      │
│  • GET /work/:title/html            → rendered HTML              │
│  • GET /authors/:author/works       → D1 join                    │
│  • GET /changes?since=...           → D1 by scraped_at           │
│  • Cache-Control + ETag for CDN; R2 serves with correct MIME     │
│  • Preserve CC BY-SA 4.0 attribution in responses               │
└──────────────────────────────────────────────────────────────────┘
```

### Scheduling options for Stage 1
- **GitHub Actions cron** (simplest, free tier, runs Python directly) — good for daily/hourly.
- **Cloudflare Cron Triggers → Queue → Worker** that invokes a container (Cloudflare Containers) or external webhook — keeps everything in CF.
- A small always-on VM/container with `cron`/`systemd timer` if you need <1h cadence or long runs.

### Why the scraper is NOT a Worker
Workers have CPU/wall-time limits and run JS/TS/WASM, not Python+mwclient natively. A full-namespace scrape can take thousands of requests over many minutes. Keep scraping on a scheduled compute host; keep Workers for the read path only.

---

## 11. Open Questions to Confirm Before Building

1. **Scope:** All namespaces, or just main (0) + Page (104) + Index (106) + Author (108)? Author + Index metadata may be enough for a browsable API; Page wikitext is the bulk.
2. **Cadence:** How often is "once in a while"? Daily (recentchanges works) vs monthly (need dumps)?
3. **Output format served:** Raw wikitext, rendered HTML, or both? Plain-text extracts for search/AI?
4. **Auth:** Stay anonymous (200/min is plenty for incremental) or register a bot account?
5. **Bootstrap:** Start from a dump (fast, one-shot) or live `allpages` enumeration (slower, no dump parsing)?
6. **Storage split:** Confirm R2 for blobs + D1 for metadata (vs all-in-D1 if data is small enough).

---

## 12. Quick Reference — Most-Used Endpoints

Prefix all with `https://bn.wikisource.org`.

| Task | URL |
|---|---|
| Site info / namespaces | `/w/api.php?action=query&meta=siteinfo&siprop=namespaces|namespacealiases|general|ratelimits&format=json` |
| Page wikitext | `/w/api.php?action=query&prop=revisions&titles=PAGE&rvslots=main&rvprop=content&format=json&formatversion=2` |
| Page HTML (cached) | `/api/rest_v1/page/html/PAGE` |
| Page summary | `/api/rest_v1/page/summary/PAGE` |
| Page metadata | `/w/api.php?action=query&prop=info|pageprops&titles=PAGE&format=json&formatversion=2` |
| List namespace | `/w/api.php?action=query&list=allpages&apnamespace=N&aplimit=500&format=json&formatversion=2` |
| Recent changes | `/w/api.php?action=query&list=recentchanges&rcnamespace=0|104|106|108|1198&rcprop=title|ids|timestamp&rclimit=500&format=json&formatversion=2` |
| Category members | `/w/api.php?action=query&list=categorymembers&cmtitle=বিষয়শ্রেণী:NAME&cmlimit=500&format=json&formatversion=2` |
| Proofread quality | `/w/api.php?action=query&prop=proofread&titles=PAGE&format=json` |
| Bulk: ns + content | `/w/api.php?action=query&generator=allpages&gapnamespace=N&gaplimit=50&prop=revisions&rvprop=content&rvslots=main&format=json&formatversion=2` |
| Bulk: changes + content | `/w/api.php?action=query&generator=recentchanges&grcstart=T&prop=revisions&rvprop=content|timestamp&format=json&formatversion=2` |
| Check your rate limits | `/w/api.php?action=query&meta=userinfo&uiprop=ratelimits&format=json` |
| Raw wikitext (plain) | `/w/index.php?title=PAGE&action=raw` |
| XML export | `/wiki/Special:Export/PAGE` |
| Dumps | `https://dumps.wikimedia.org/bnwikisource/latest/` |

---

## 13. Top Gotchas

1. `rctoponly` is boolean-by-presence — omit it to disable; `=false` enables it.
2. Recent changes only cover **30 days** — use dumps for less-frequent runs.
3. Index→Page links are **transclusions** — use `prop=templates&tlnamespace=104`, not `prop=links`.
4. `rvprop=content` caps `rvlimit`/generator `gaplimit` to **50**.
5. Use **Bengali namespace prefixes** (`পাতা:` not `Page:`) in `titles=`.
6. **User-Agent is mandatory** — without it, 10 req/min and risk of block.
7. **Never hardcode namespace IDs** — read them from `meta=siteinfo` at bootstrap.
8. Boolean params are true by presence — omit to disable.
9. REST API redirects non-normalized titles (HTTP 301) — normalize client-side or follow redirects.
10. Dump files are `bnwikisource-*`, not `bnwiki-*` (the latter is Bengali Wikipedia).

---

## Sources
- MediaWiki Action API: https://www.mediawiki.org/wiki/API:Action_API
- API:Etiquette & maxlag: https://www.mediawiki.org/wiki/API:Etiquette · https://www.mediawiki.org/wiki/Manual:Maxlag_parameter
- Wikimedia User-Agent policy: https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy
- Wikimedia API rate limits: https://www.mediawiki.org/wiki/Wikimedia_APIs/Rate_limits
- ProofreadPage extension: https://www.mediawiki.org/wiki/Extension:Proofread_Page
- Data dumps: https://meta.wikimedia.org/wiki/Data_dumps/What%27s_available_for_download
- Wikipedia-API (PyPI): https://pypi.org/project/Wikipedia-API/ · GitHub: https://github.com/martin-majlis/Wikipedia-API
- mwclient: https://mwclient.readthedocs.io/
