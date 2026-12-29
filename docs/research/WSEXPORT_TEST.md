# WSexport Test + License + Complete-Book Detection

**Date:** 2026-07-09
**Test:** `test_wsexport.py` — attempted direct EPUB download from hosted WSexport for 9 books.

---

## 1. Hosted WSexport — BLOCKED (HTTP 403 on all books)

Tested `https://ws-export.wmcloud.org/?format=epub-3&lang=bn&page={title}` (and `format=epub` fallback) for 9 "ready for readers" books including the user's example `পূর্ব পাকিস্তানে বেতার`.

**Every single request returned HTTP 403:**
```
HTTP 403 | text/html; charset=iso-8859-1 | 123 bytes
"Access denied. If you are human and were wrongfully affected by this block,
 please contact tools.wsexport@tools.wmflabs.org"
```

This is a **flat IP/UA denial**, not an Anubis JS challenge. It blocks all script access (Python urllib, wget, requests) regardless of User-Agent. **The hosted WSexport endpoint cannot be used by the pipeline** — not from your PC, not from GitHub Actions.

**Result: 0/9 EPUBs downloaded. The "download complete EPUBs from ws-export.wmcloud.org" approach is dead.**

---

## 2. License — CC BY-SA 4.0 (not 3.0)

Confirmed directly from the bn.wikisource API (`meta=siteinfo&siprop=rightsinfo`):
```json
{
  "url": "https://creativecommons.org/licenses/by-sa/4.0/deed.bn",
  "text": "Creative Commons Attribution-Share Alike 4.0"
}
```

| URL you listed | Status |
|---|---|
| `creativecommons.org/licenses/by-sa/3.0/deed.en` | **Legacy.** Reachable (HTTP 200, returns the 3.0 deed). Pre-June-2023 content was under 3.0; Wikimedia upgraded to **4.0** in June 2023. 3.0 content is upward-compatible → use **4.0** as the single reference. |
| `gnu.org/copyleft/fdl.html` (GFDL) | **Secondary license, still dual-licensed.** gnu.org is **unreachable from your PC** (connection timeout on both HTTP and HTTPS). GFDL is still in force but more complex (must copy full license text). Use CC BY-SA 4.0 instead — simpler, covers everything. |

**For the pipeline:** reference **CC BY-SA 4.0** (`https://creativecommons.org/licenses/by-sa/4.0/`) in every EPUB's metadata + colophon. Commercial use is allowed (no NC restriction). Attribution required: original author + Wikisource contributors + link to source page. WSexport auto-generates a credits page (contributors list) + license page when self-hosted (keep `--nocredits` OFF).

---

## 3. Complete-Book Detection — two tiers

| Signal | Count | Namespace | Use for WSexport? |
|---|---|---|---|
| `বিষয়শ্রেণী:পাঠকের জন্য প্রস্তুত` (ready for readers) | **618** | ns=0 (work pages) | ✅ Direct — these titles go straight to WSexport |
| `বিষয়শ্রেণী:১০০% বৈধকৃত` (100% validated) | **67** | ns=102 (Index pages) | Stricter subset; needs Index→main-ns title mapping |

**Monthly "check for complete books" approach:**
1. Fetch `list=categorymembers&cmtitle=বিষয়শ্রেণী:পাঠকের_জন্য_প্রস্তুত&cmlimit=max` (paginate via `cmcontinue`; ~3 calls for 618 items).
2. Diff against your stored set. New titles = newly-complete books to export.
3. For each new/changed title, generate EPUB + fetch metadata (REST summary for cover image + Wikidata ID).
4. Detect removed titles (were in your set, not in the new list) → mark deprecated.

Quality levels (ProofreadPage): 0=Without text, 1=Not proofread, 2=Problematic, 3=Proofread, 4=Validated. "Ready for readers" = all pages at 3+. "100% validated" = all pages at 4.

---

## 4. The Path to Complete EPUBs — Self-Host WSexport

Since hosted WSexport is blocked and you don't want the HTML-parser (pandoc) approach, the way to get **official complete EPUBs** (proper chapters, embedded images, auto credits + license page) is to **self-host WSexport**.

**What it is:** PHP Symfony app. EPUB generation is **native PHP** (no Calibre needed for epub-3). CLI command:
```
./bin/console app:export --lang bn --title "বইয়ের শিরোনাম" --format epub-3 --path /output/
```
`--lang bn` maps to `bn.wikisource.org` automatically. No Anubis when self-hosted.

**Docker stack** (in the repo's `docker/` dir): PHP+Apache+MariaDB. ~1-2GB image. EPUB doesn't need Calibre (only PDF/MOBI do).

**Two ways to run it:**

| Option | Where | Docker needed? | Test now? |
|---|---|---|---|
| A. GitHub Actions | Monthly pipeline runner | ✅ (Actions has Docker) | Set up the workflow |
| B. Local on your PC | Your Windows machine | ❌ Docker **not installed** on your PC (confirmed) | Install Docker Desktop first |

**Recommendation:** Run self-hosted WSexport **inside the GitHub Actions monthly job** — the runner has Docker, spins up the container, exports all 618 books, uploads EPUBs to R2, tears down. No local Docker needed. This is the cleanest way to get complete official EPUBs on a monthly cadence.

---

## 5. Decision Point (for your guidance)

The hosted download path is blocked. To get complete EPUBs you must self-host WSexport. Choose:

1. **Self-host WSexport in GitHub Actions** (recommended) — official complete EPUBs, monthly, no local setup. I scaffold the Docker-based workflow + the category-enumeration + R2-upload pipeline.
2. **Install Docker Desktop on your PC** — test self-hosted WSexport locally first (generate a few real complete EPUBs to verify quality/images/credits), then move to GitHub Actions.
3. **Reconsider the lighter packager** — a custom Python EPUB builder from the `action=parse` HTML (handles images by downloading them with a proper UA, builds chapters, injects credits+license). More work but no PHP/Symfony/MySQL stack. You said you don't want this, but it's the lightest option.

Also confirm:
- **Scope:** 618 "ready for readers" (v1) or just 67 "100% validated" (strictest)?
- **License reference:** CC BY-SA 4.0 (confirmed current) — agree?
