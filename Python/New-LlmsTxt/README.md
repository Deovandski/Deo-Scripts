# New-LlmsTxt

Writes the files that let AI tools and search engines read a static website: an `llms.txt` index of every page, a Markdown copy of each page next to its `index.html`, all pages in one `llms-full.txt`, a `sitemap.xml` and, for a site at a domain root, a `robots.txt`. Run it on the built site, after every other build step.

It comes from the Deovandski repo template (`tools/llms.ts`) and the Deovandski site (`scripts/llms.mjs`, [#150](https://github.com/Deovandski/Deovandski/pull/150)). Those read the template's own config and translation folders and need Node with `linkedom`; this one is plain Python and takes the site's address as an option.

> [!IMPORTANT]
> Pass your site's real public address with `--url`, including the repo name for a GitHub project site (`https://<user>.github.io/<repo>`). Every link in the files it writes is built from it.

## What it does / what it touches

Writes into the site folder you pass (the build output, never your source):

| File | What's in it |
|---|---|
| `llms.txt` | An index per [llmstxt.org](https://llmstxt.org/): one line per page with its title and description, linked to its Markdown copy. Pages under a folder (`notes/first-note/`) get that folder's own section. |
| `<page>/index.md` | The page's main content as Markdown, under a short header with the page's address. One per page. |
| `llms-full.txt` | Every page, one after another. Past 200 KB, `llms.txt` tells readers to prefer the single pages, because many tools cut long files off. |
| `sitemap.xml` | Every page that isn't marked `noindex`, translations included, plus the files above. |
| `robots.txt` | Only when `--url` has no path (crawlers only read it at a domain root) and the site doesn't already have one. |

What goes into the Markdown:

- Only the page's `<main>`, or `<body>` when there's no `<main>`. So headers, footers and menus outside `<main>` are left out.
- Left out inside it: scripts, styles, SVG, forms, buttons, dialogs, iframes, video, audio, and anything with the `hidden` attribute, `aria-hidden="true"` or `data-llms-skip`.
- The first `<h1>` is dropped, because the copy's own heading is the page title.
- Pages with `<meta name="robots" content="noindex">` are left out of everything.

Top folders named like a language (`pt`, `es`, `pt-BR`) are taken as translations. They get no Markdown copies, but `llms.txt` names them and the sitemap lists them, unless they're marked `noindex`.

Running it again overwrites the files it wrote before.

## Requirements

- Python 3.8 or newer. Nothing to install.
- Runs on Windows, macOS and Linux in [the repository's checks](../../.github/checks/), on small made-up files, at every change.

## Setup

1. Copy `New-LlmsTxt.py` into your repository (for example as `tools/New-LlmsTxt.py`).
2. Add `data-llms-skip` to anything on your pages whose text means nothing read aloud, such as a clock's digits or a decorative counter.

## How to run it

**Option A: see what it would write**

```bash
python3 New-LlmsTxt.py dist --url https://you.github.io/my-site --dry-run
```

**Option B: write the files**

```bash
python3 New-LlmsTxt.py dist --url https://you.github.io/my-site
```

**Option C: in GitHub Actions, after the build and before the upload**

```yaml
- run: python3 tools/New-LlmsTxt.py _site --url https://${{ github.repository_owner }}.github.io/${{ github.event.repository.name }} --skip play
```

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `site` | (required) | The built site folder |
| `--url` | (required) | The site's public address, with its base path for a project site |
| `--lang-dirs` | folders named like a language | Comma-separated top folders that hold translations. `--lang-dirs ""` means none. |
| `--skip` | none | Comma-separated top folders to leave out entirely, such as a game in `play/` |
| `--no-robots` | off | Never write `robots.txt` |
| `--dry-run` | off | List the files and their sizes, write nothing |

## Reading the results

- One summary line: pages, sections, translations, the size of `llms-full.txt`, the number of Markdown copies and sitemap addresses, and what happened to `robots.txt`.
- A warning when `llms-full.txt` is over 200 KB.
- Exit code 0 when done, 2 when the folder is missing or holds no `index.html` pages.
- A site under a base path gets no `robots.txt`. Submit `sitemap.xml` in Google Search Console and Bing Webmaster Tools instead.

## How to modify it

- **What's left out of the Markdown:** `SKIP_TAGS` and `skipped()`. To leave out an element by its class, add a test on `n.attrs.get('class')` in `skipped()`.
- **How elements turn into Markdown:** `to_md()`, one branch per tag.
- **Which part of the page is read:** `main()` looks for `main`, then `body`.
- **When `llms-full.txt` counts as long:** `FULL_WARN_KB`.
- The HTML reader (`Builder`) is forgiving but small: it closes an unclosed `<p>` or `<li>` when the next one starts, and a closing tag closes everything opened after its match. Unusual markup can still nest oddly, so read a few `index.md` files after the first run.
