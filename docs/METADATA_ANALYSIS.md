# Metadata Analysis v2: `wikisource-header-template` (corrected, deep)

**Date:** 2026-07-09
**Script:** `scripts/analyze_metadata2.py` (BeautifulSoup parse)
**Correction vs. v1:** the first analysis used a crude `strip_tags` and a regex that **missed the author photo**. The correct BeautifulSoup parse reveals the header is far richer than first reported.

---

## 1. Category page — sorting & pagination

- **Bengali alphabetical sort**, ~200 books/page.
- Page 1: 197 links (`৮০ দিনে ভূপ্রদক্ষিণ` → `জ্ঞাতি-শত্রু`). Page 2: 200 links (`ঝঙ্কার` → `বেলুনে পাঁচ সপ্তাহ`).
- Pagination via `?pagefrom=<next-title>` — continues alphabetically from the last title on the previous page.
- Sort order: numbers first, then Bengali vowels (অ-ঔ), then consonants (ক-য).
- The MediaWiki API (`list=categorymembers`, 500/page) is more efficient for enumeration, but the HTML listing is a valid, sorted, paginated alternative.

## 2. The `wikisource-header-template` — real structure

It is a **Schema.org `CreativeWork`** microdata block. Raw HTML (book: গীতালি):

```html
<div class="wikisource-header-template"
     itemid="http://www.wikidata.org/entity/Q94125571"
     itemtype="http://schema.org/CreativeWork">
  <div id="headertemplate" style="display:table">
    <div class="headertemplate-left">              ← AUTHOR PHOTO
      <span class="photo">
        <a href="/wiki/চিত্র:Rabindranath_Tagore_in_1909.jpg">
          <img src="//upload.wikimedia.org/.../Rabindranath_Tagore_in_1909.jpg/120px-...">
        </a>
      </span>
    </div>
    <div class="headertemplate">                   ← center cell
      <div class="headertemplate-author">
        <span itemid="http://www.wikidata.org/entity/Q7241" itemprop="author">
          <a href="/wiki/লেখক:রবীন্দ্রনাথ_ঠাকুর">রবীন্দ্রনাথ ঠাকুর</a>
        </span>
      </div>
      <div class="headertemplate-title">গীতালি</div>
      <div class="headertemplate-reference">১৯৪৬</div>   ← publish year
    </div>
    <div class="headertemplate-right">             ← translator/editor (when present)
      ... অনূদিত / সম্পাদিত ...
    </div>
  </div>
  <div class="subheader-notes">...</div>
</div>
```

## 3. Extractable fields (corrected — richer than v1)

| Field | Source element | Example |
|---|---|---|
| Book Wikidata ID | header `itemid` | `Q94125571` |
| Author | `headertemplate-author` text | রবীন্দ্রনাথ ঠাকুর |
| **Author Wikidata ID** | author `<span itemid>` | `Q7241` (Tagore) |
| **Author namespace link** | author `<a href>` | `লেখক:রবীন্দ্রনাথ_ঠাকুর` |
| **Author photo URL** ✅ | `headertemplate-left` `<img src>` | `upload.wikimedia.org/.../Rabindranath_Tagore_in_1909.jpg` |
| Title | `headertemplate-title` | গীতালি |
| Publish year | `headertemplate-reference` | ১৯৪৬ → 1946 |
| Translator | `headertemplate-right` + "অনূদিত" | রাজেন্দ্রলাল আচার্য |
| Editor | `headertemplate-right` + "সম্পাদিত" | পরিভাষা কেন্দ্রীয় সমিতি |
| Role | text marker | original / অনূদিত (translated) / সম্পাদিত (edited) |
| Schema.org type | `itemtype` | `schema.org/CreativeWork` |

**v1 was wrong about images:** the author photo IS in `headertemplate-left` (an `<img>` with an `upload.wikimedia.org` URL). The v1 regex missed it. BeautifulSoup finds it cleanly.

## 4. Six-book extraction (correct parse)

| Book | Book QID | Author | Author QID | Year |
|---|---|---|---|---|
| গীতালি | Q94125571 | রবীন্দ্রনাথ ঠাকুর | Q7241 | 1946 |
| গোপাল ভাঁড় | Q106905880 | অজ্ঞাত লেখক (unknown) | — | 1953 |
| ঔপনিষদ ব্রহ্ম | Q107242579 | রবীন্দ্রনাথ ঠাকুর | — | 1901 |
| মাউ মাউএর দেশে | Q129483793 | রামনাথ বিশ্বাস | — | 1953 |
| বাংলাদেশ গেজেট | Q137616883 | (none) | — | 1998 |
| জোড়াসাঁকোর ধারে | Q27653435 | অবনীন্দ্রনাথ ঠাকুর | — | 1944 |

## 5. Bengali digit conversion

Publish years are Bengali digits (০১২৩৪৫৬৭৮৯). Convert:
```python
BN = "০১২৩৪৫৬৭৮৯"
year_western = int(year_bengali.translate(str.maketrans(BN, "0123456789")))
```

## 6. Recommendation (updated)

Enrich `build_catalog.py`:
1. Add `action=parse` per book (618 calls, ~10 min) + BeautifulSoup parse of `wikisource-header-template`.
2. Add to each `index.json` entry: `author`, `author_wikidata_id`, `author_page`, `author_photo_url`, `publish_year`, `translator`, `editor`, `role`, `book_wikidata_id`.
3. **Mirror author photos to R2** (`/authors/{author_qid}.jpg`) — download from `upload.wikimedia.org` (with a compliant UA) during the build, upload to R2. This avoids clients hitting `upload.wikimedia.org` directly (which 403s some IPs).
4. The `author_page` (লেখক: link) can be followed for even more (full bio, complete works list) in a future phase.

This makes the JSON API support: browse-by-year, filter translations, author pages with photos + Wikidata cross-links — a full-featured desktop reading experience.
