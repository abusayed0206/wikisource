# Metadata Analysis: `wikisource-header-template`

**Date:** 2026-07-09
**Script:** `scripts/analyze_metadata.py`
**Finding:** Every "ready for readers" book has a `wikisource-header-template` block in its rendered HTML containing structured metadata the current catalog does not capture.

---

## 1. Category page HTML (the 200/page web listing)

- **Fetches OK** from a residential IP (148 KB per page).
- **~204 book links per page** with a next-page link (pagination via the web UI).
- The MediaWiki API (`list=categorymembers`, 500/page) is more efficient for enumeration, but the raw HTML is a valid fallback.

## 2. The `wikisource-header-template` block

Present on **all 6 sampled books**. Structure (rendered HTML, text-extracted):

```
<div class="wikisource-header-template" itemid="http://www.wikidata.org/entity/Q120441744">
  জুল ভার্ন              ← author (original)
  ৮০ দিনে ভূপ্রদক্ষিণ     ← title
  রাজেন্দ্রলাল আচার্য      ← translator
  অনূদিত                 ← role marker ("translated")
  ১৯১৩                  ← publish year (Bengali digits)
</div>
```

Sub-classes for structured parsing: `headertemplate-author`, `headertemplate-title`, `headertemplate-left`, `headertemplate-right`, `headertemplate-reference`, `subheader-notes`.

## 3. Sampled books

| Book | Wikidata | Author | Translator/Editor | Role | Year |
|---|---|---|---|---|---|
| ৮০ দিনে ভূপ্রদক্ষিণ | Q120441744 | জুল ভার্ন | রাজেন্দ্রলাল আচার্য | অনূদিত (translated) | ১৯১৩ |
| হাস্যকৌতুক (১৯৪৬) | Q107999641 | রবীন্দ্রনাথ ঠাকুর | — | — | ১৯৪৬ |
| আমার বাল্যকথা | Q106838933 | সত্যেন্দ্রনাথ ঠাকুর | — | — | ১৯৬০ |
| বৈজ্ঞানিক পরিভাষা (উদ্ভিদ্‌বিদ্যা) | Q124031428 | পরিভাষা কেন্দ্রীয় সমিতি | — | সম্পাদিত (edited) | ১৯৩৮ |
| সেঁজুতি | Q96322592 | রবীন্দ্রনাথ ঠাকুর | — | — | ১৯৩৮ |
| হিন্দু অথবা প্রেসিডেন্‌সী কলেজের ইতিবৃত্ত | Q107161633 | রাজনারায়ণ বসু | — | — | ১৮৭৫ |

## 4. Fields available vs. current catalog

| Field | Current catalog | Header template | Notes |
|---|---|---|---|
| Author | ✅ (category `X রচিত` / EPUB dc:creator) | ✅ `headertemplate-author` | Header is cleaner/more reliable |
| Translator | ❌ | ✅ + "অনূদিত" marker | Distinguishes translations |
| Editor | ❌ | ✅ + "সম্পাদিত" marker | Distinguishes edited works |
| Publish year | ❌ (only in category names) | ✅ Bengali digits | Convert ১৯১৩ → 1913 |
| Wikidata ID | ❌ | ✅ `itemid` (Q-number) | Unlocks author photo + structured data |
| Role | ❌ | ✅ অনূদিত/সম্পাদিত | translated/edited/original |
| Author photo | ❌ | ❌ (via Wikidata P18) | Fetch from Wikidata using the Q-ID |

## 5. Bengali digit conversion

Publish years are in Bengali digits (০১২৩৪৫৬৭৮৯). Convert to western:
```python
BENGALI = "০১২৩৪৫৬৭৮৯"
year_western = int(year_bengali.translate(str.maketrans(BENGALI, "0123456789")))
```

## 6. Wikidata enrichment opportunity

Each book's `itemid` is a Wikidata Q-number. From Wikidata (free API, no auth) you can fetch:
- **Author photo** (P18) — the missing author image
- Author birth/death dates (P569/P570)
- Original language (P364)
- Subject/genre (P921)
- Edition/literary structure

Wikidata API: `https://www.wikidata.org/wiki/Special:EntityData/Q120441744.json`

## 7. Recommendation

Enrich `build_catalog.py`:
1. Add an `action=parse` call per book (618 calls, ~10 min at 1/sec — fits within the run budget).
2. Parse the `wikisource-header-template` by sub-class to extract: `author`, `translator`, `editor`, `publish_year` (converted), `wikidata_id`, `role`.
3. Add these fields to each `index.json` book entry.
4. (Optional, phase 2) Fetch Wikidata per unique Q-ID for author photos + extra metadata; store image URLs in the catalog (download images to R2 separately).

This makes the JSON API support: browse-by-year, filter-translations, author pages with photos, Wikidata cross-links — a much richer desktop-app experience.
