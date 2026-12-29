# How the catalog is made

For people who want to change the crawler or run their own copy. To use the books and data, see the [README](../README.md).

## How it works

```mermaid
flowchart LR
  A[Bengali Wikisource] --> C[Monthly crawl]
  B[Wikidata] --> C
  C --> D[GitHub release]
  D --> E[Cloudflare R2]
  E --> F[Website and apps]
```

1. **[Crawl](../.github/workflows/download-epubs.yml)** runs on the 1st of each month. It gathers book and author data, downloads the EPUBs through [WSexport](https://ws-export.wmcloud.org) one at a time, and publishes a release.
2. **[Deploy](../.github/workflows/deploy-cloudflare.yml)** starts by itself afterwards and copies that release to Cloudflare R2.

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

## Set up your own copy

1. Create a Cloudflare R2 bucket and connect a public custom domain.
2. Create an R2 API token with read and write access to that bucket.
3. Add these repository secrets: `KEY` (access key ID), `SECRET` (secret access key) and `S3` (the R2 S3 endpoint URL).
4. Replace `bdlit.sayed.app` with your domain in `scripts/build_catalog.py`, and the domain and bucket name in `deploy-cloudflare.yml`.
5. Change the contact address in the crawler's `UA` value to your own.
6. The crawler reads the live catalog first, so upload `{"books": []}` as `/catalog/index.json` and `{"authors": []}` as `/catalog/authors.json`.
7. Run the full crawl.
