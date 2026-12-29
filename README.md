<p align="center">
  <img src=".github/icon.svg" alt="Bangla Library icon" width="140">
</p>

<h1 align="center">Bangla Library Catalog</h1>

<p align="center">
  Proofread Bangla books from Bengali Wikisource, as free EPUB files with a simple JSON API.
</p>

<p align="center">
  <a href="https://github.com/abusayed0206/wikisource/actions/workflows/ci.yml"><img src="https://github.com/abusayed0206/wikisource/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
  <a href="https://github.com/abusayed0206/wikisource/actions/workflows/download-epubs.yml"><img src="https://github.com/abusayed0206/wikisource/actions/workflows/download-epubs.yml/badge.svg" alt="Monthly crawl status"></a>
  <a href="https://github.com/abusayed0206/wikisource/actions/workflows/deploy-cloudflare.yml"><img src="https://github.com/abusayed0206/wikisource/actions/workflows/deploy-cloudflare.yml/badge.svg" alt="Deploy status"></a>
  <a href="https://bdlit.sayed.app/catalog/manifest.json"><img src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fbdlit.sayed.app%2Fcatalog%2Fmanifest.json&amp;query=%24.book_count&amp;label=books&amp;color=006a4e" alt="Number of books"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/code-MIT-f42a41" alt="Code licence: MIT"></a>
</p>

<p align="center">
  <a href="https://bangla-library.sayed.app"><b>Read the books</b></a> ·
  <a href="https://github.com/abusayed0206/bangla-library"><b>Apps</b></a> ·
  <a href="docs/API.md"><b>API reference</b></a> ·
  <a href="https://github.com/abusayed0206/wikisource/releases"><b>Monthly releases</b></a>
</p>

---

Once a month, this repo collects every book that [Bengali Wikisource](https://bn.wikisource.org) marks as ready for readers. It downloads each one as an EPUB, builds a catalog, and publishes both at `https://bdlit.sayed.app`. No account or API key is needed.

## Use the API

```bash
curl https://bdlit.sayed.app/catalog/index.json
curl -O https://bdlit.sayed.app/books/868164.epub
```

| Path | What you get |
|---|---|
| `/catalog/manifest.json` | Book count, build date and any failed downloads |
| `/catalog/index.json` | Every book: title, author, year, genres, publisher, licence, word count |
| `/catalog/authors.json` | Every author: Bangla and English names, life years, photo, books |
| `/catalog/categories.json` | Every Wikisource category and its books |
| `/details/{id}.json` | One book's chapters and opening lines |
| `/books/{id}.epub` | The book |
| `/covers/{id}.webp` | Cover from the original scan, for books with a `cover` field |
| `/authors/{author_id}.jpg` | Author photo |

All fields are described in the [API reference](docs/API.md).

## How it works

```mermaid
flowchart LR
  A[Bengali Wikisource] --> C[Monthly crawl]
  B[Wikidata] --> C
  C --> D[GitHub release]
  D --> E[Cloudflare R2]
  E --> F[Website and apps]
```

1. **[Crawl](.github/workflows/download-epubs.yml)** runs on the 1st of each month. It gathers book and author data, downloads the EPUBs through [WSexport](https://ws-export.wmcloud.org) one at a time, and publishes a release.
2. **[Deploy](.github/workflows/deploy-cloudflare.yml)** starts by itself afterwards and copies that release to Cloudflare R2.

Safeguards:

- A download that is not a valid EPUB is rejected, and the copy already online stays.
- A new export with the same text keeps the old file, so checksums only change when a book does.
- A crawl that finds fewer than 90% of the books already online stops without publishing.

## Repository layout

| Path | Contents |
|---|---|
| `scripts/build_catalog.py` | The crawler |
| `scripts/test_build_catalog.py` | Offline self-check, run by CI and before every crawl |
| `.github/workflows/` | CI, monthly crawl and deploy |
| `docs/API.md` | API reference and client guide |
| `docs/research/` | Early research notes, kept as history |

## Run it yourself

The self-check needs Python 3.12 or newer and no network:

```bash
pip install beautifulsoup4 pillow
python scripts/test_build_catalog.py
```

Start the workflows with the GitHub CLI:

```bash
gh workflow run download-epubs.yml -f limit=5   # small test, publishes nothing
gh workflow run download-epubs.yml              # full crawl, then deploy
gh workflow run deploy-cloudflare.yml           # deploy the newest release again
```

<details>
<summary>Set up your own copy</summary>

1. Create a Cloudflare R2 bucket and connect a public custom domain.
2. Create an R2 API token with read and write access to that bucket.
3. Add these repository secrets: `KEY` (access key ID), `SECRET` (secret access key) and `S3` (the R2 S3 endpoint URL).
4. Replace `bdlit.sayed.app` with your domain in `scripts/build_catalog.py`, and the domain and bucket name in `deploy-cloudflare.yml`.
5. Change the contact address in the crawler's `UA` value to your own.
6. The crawler reads the live catalog first, so upload `{"books": []}` as `/catalog/index.json` and `{"authors": []}` as `/catalog/authors.json`.
7. Run the full crawl.

</details>

## Licence

- **Code:** [MIT](LICENSE).
- **Books:** not covered by the MIT licence. Each EPUB carries Wikisource's CC BY-SA 3.0 and GFDL notice and a credits page. Keep both when you share a book.
- **Source texts:** the `license` field gives the status of each original text, taken from its Wikisource tags. Most are in the public domain, a few are CC BY or CC BY-SA 4.0, and a few are marked uncertain. "Public domain in India" may not apply in your country, so check before you reuse a book.

Thanks to the volunteers of Bengali Wikisource, who transcribed and proofread every book here.

## Maintainer

Maintained by [Sayed](https://sayed.app).

Found a problem or a rights issue? [Open an issue](https://github.com/abusayed0206/wikisource/issues) or write to [hello@sayed.app](mailto:hello@sayed.app).
