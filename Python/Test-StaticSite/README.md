# Test-StaticSite

Checks a built static website before you deploy it: every picture a page shows is really there, every local link leads somewhere, and the site fits under GitHub Pages' 1 GB limit. It prints a size report by kind of file and by folder, and can add the same report to a GitHub Actions run's summary.

It comes from #HusbandOutWorld's site build ([Deovandski/HusbandOutWorld](https://github.com/Deovandski/HusbandOutWorld), `tools/check_site.py`).

> [!IMPORTANT]
> If the site is served under a path, such as `https://<user>.github.io/<repo>/`, pass `--base-path /<repo>`, or every link that starts with `/<repo>/` reads as broken.

## What it does / what it touches

- Reads every `.html` page in the folder. Changes nothing.
- **Pictures:** `<img src>`, `srcset` and `data-srcset`, `<source>`, `<video poster>`, `data-full`, and links straight to an image file. Each local one must exist in the folder, or the check fails.
- **Other local links** (`href`, `src`) that lead to no file are listed; they fail the check only with `--strict-links`. A link to a folder counts as that folder's `index.html`. Links to other sites are ignored.
- **Size:** the whole folder, the eight biggest kinds of file and the eight biggest top folders, against the limit (1 GB by default).

## Requirements

- Python 3.8 or newer. Nothing to install.
- Runs on Windows, macOS and Linux in [the repository's checks](../../.github/checks/), on small made-up files, at every change.

## Setup

None. To run it in CI, copy it into the repository (for example `tools/`).

## How to run it

**Option A: a site at a domain root**

```bash
python3 Test-StaticSite.py _site
```

**Option B: a GitHub Pages project site**

```bash
python3 Test-StaticSite.py _site --base-path /MyRepo
```

**Option C: in GitHub Actions, with the report on the run's page**

```yaml
- run: python3 tools/Test-StaticSite.py _site --base-path /${{ github.event.repository.name }} --summary "$GITHUB_STEP_SUMMARY"
```

**Option D: stricter**

```bash
python3 Test-StaticSite.py dist --strict-links --limit-gb 0.5
```

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `site` | (required) | The built site folder |
| `--base-path` | none | Path the site is served under, such as `/MyRepo` |
| `--summary` | none | Also append the report as Markdown to this file |
| `--limit-gb` | `1` | Size limit in GB |
| `--strict-links` | off | Also fail when a local link leads nowhere |

## Reading the results

- A Markdown report: total size and share of the limit, a table by kind of file, a table by folder, then how many pictures were checked and how many are missing, with up to 25 of each problem and the page it's on.
- Exit code 1 when a picture is missing, the site is over the limit, or (with `--strict-links`) a link leads nowhere; 2 when the folder doesn't exist; 0 otherwise.

## How to modify it

- **Which tags and attributes count as pictures:** `Refs.handle_starttag()`. Add your photo viewer's attribute there if it isn't `data-full`.
- **Which extensions are pictures:** `IMAGE_EXTS`.
- **How many rows the tables and lists show:** the `most_common(8)` and `[:25]` in `main()`.
