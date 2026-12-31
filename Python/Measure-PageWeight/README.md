# Measure-PageWeight

Measures what each page of a built website costs a visitor before they touch anything: the page itself, its render-blocking CSS, the JavaScript it runs at load and the pictures it downloads straight away. With a budget file it marks the pages that are over and exits 1, so a pull request that makes a page heavier shows up before it's merged.

It comes from the Deovandski site ([#404](https://github.com/Deovandski/Deovandski/pull/404), `scripts/perf-budget.mjs`) and the Deovandski repo template (`tools/perf-budget.ts`). Those read the site's own config files; this one takes everything as options.

> [!IMPORTANT]
> Copy `example-perf-budget.json` and set your own numbers: they are the template site's, which is small. A site served under a path (`https://<user>.github.io/<repo>/`) needs `--base /<repo>`, or the CSS and scripts aren't found and count as 0.

## What it does / what it touches

Reads the built site; changes nothing. For every `index.html` (the page's folder is its address), gzipped at level 6 like most hosts send it:

| Column | What it counts |
|---|---|
| `html` | The page itself |
| `css` | `<link rel="stylesheet">` and `<style>` in `<head>` |
| `js` | Each `<script src>`, every file it imports with a static `import` (not `import()` on demand), and inline scripts (JSON and JSON-LD left out) |
| `eager` | `<img>` with a real `src` and no `loading="lazy"`: each one downloads at load, even inside a hidden tab |

Top folders that start with `_` (such as `_astro`) are never pages. `--skip` leaves out others, such as translated copies that cost about the same as their English page.

## Requirements

- Python 3.8 or newer. Nothing to install.
- Runs on Windows, macOS and Linux in [the repository's checks](../../.github/checks/), on small made-up files, at every change.

## Files

| File | What it is |
|---|---|
| `Measure-PageWeight.py` | The script |
| `example-perf-budget.json` | A budget: limits for every page, and overrides per page |

## Setup

1. Copy the script and `example-perf-budget.json` into your repository (for example as `tools/Measure-PageWeight.py` and `perf-budget.json`).
2. Build the site, run the script without `--budget` to see where you are, then set the numbers a little above that.

The budget file: `html`, `css` and `js` are KB gzipped, `eager` is a count. `pages` keys are paths inside the site, like `index.html` or `blog/index.html`. Leave a key out for no limit.

```json
{ "default": { "html": 40, "css": 20, "js": 30, "eager": 3 },
  "pages":   { "index.html": { "js": 60, "eager": 5 } } }
```

## How to run it

**Option A: just the numbers**

```bash
python3 Measure-PageWeight.py dist
```

**Option B: against a budget (exit 1 when a page is over)**

```bash
python3 Measure-PageWeight.py dist --budget perf-budget.json
```

**Option C: in GitHub Actions, as a table on the run's page, without blocking the deploy**

```yaml
- run: python3 tools/Measure-PageWeight.py dist --base /${{ github.event.repository.name }} --skip pt,es --budget perf-budget.json --markdown >> "$GITHUB_STEP_SUMMARY"
  continue-on-error: true
```

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `site` | (required) | The built site folder |
| `--budget` | none | Budget JSON file; without it nothing fails |
| `--base` | none | Path the site is served under, such as `/MyRepo` |
| `--skip` | none | Comma-separated top folders to leave out, such as `pt,es` |
| `--markdown` | off | Print a Markdown table instead of plain lines |

## Reading the results

- One line per page: `ok` or `OVER`, the address, the four numbers, and which ones are over.
- With `--markdown`, a table with the numbers over budget in bold and the budget next to them.
- Exit code 1 when a page is over budget, 2 when the folder or its pages are missing, 0 otherwise.

## How to modify it

- **What counts:** `Site.measure()`. The patterns at the top (`LINK_CSS`, `SCRIPT_SRC`, `STATIC_IMPORT`, `IMG`) decide what is found; they are regular expressions, not a full HTML or JavaScript parser, so unusual markup can slip past.
- **Which pages:** `pages()` (every `index.html`). To measure other `.html` files, change the file name test there.
- **Compression:** `gz()`. Use `compresslevel=9` or Brotli to match a host that sends smaller files.
