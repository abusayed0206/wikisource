<p align="center">
  <img src=".github/icon.svg" alt="" width="140">
</p>

<h1 align="center">Bangla Library Catalog</h1>

<p align="center">
  More than 650 proofread Bangla books as free EPUB files, with a simple JSON API.<br>
  No account, no API key.
</p>

<p align="center">
  <a href="https://github.com/abusayed0206/wikisource/actions/workflows/ci.yml"><img src="https://github.com/abusayed0206/wikisource/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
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

Use it to build a reading app or website, study Bangla text, or just download the books. The books come from [Bengali Wikisource](https://bn.wikisource.org), where volunteers typed and proofread them, and the collection is updated every month.

**Only want to read?** Go to [bangla-library.sayed.app](https://bangla-library.sayed.app).

**Want all the books at once?** Download them from the [newest monthly release](https://github.com/abusayed0206/wikisource/releases/latest).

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

The [API reference](docs/API.md) describes every field.

## Good to know

- **Updates:** the collection is rebuilt on the 1st of each month. `manifest.json` has the date of the last build.
- **Caching:** a book's checksum changes only when its text does, so you can keep a downloaded file until then.
- **Missing covers:** some books have no scanned cover. They have no `cover` field.

## Licence

- **Code:** [MIT](LICENSE).
- **Books:** not covered by the MIT licence. Each EPUB carries Wikisource's CC BY-SA 3.0 and GFDL notice and a credits page. Keep both when you share a book.
- **Source texts:** the `license` field gives the status of each original text, taken from its Wikisource tags. Most are in the public domain, a few are CC BY or CC BY-SA 4.0, and a few are marked uncertain. "Public domain in India" may not apply in your country, so check before you reuse a book.

Thanks to the volunteers of Bengali Wikisource, who transcribed and proofread every book here.

## Help and contributing

Made by [Sayed](https://sayed.app). [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) explains how the catalog is made and how to run your own copy.

Found a problem or a rights issue? [Open an issue](https://github.com/abusayed0206/wikisource/issues) or write to [hello@sayed.app](mailto:hello@sayed.app).
