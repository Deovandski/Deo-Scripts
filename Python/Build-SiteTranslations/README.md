# Build-SiteTranslations

Publishes a built static website in more languages, from translations written ahead of time and kept in your repository. It cuts every built page into pieces (a paragraph, a heading, a button, a picture's description), looks each one up in the translation files, and writes one full copy of the site per language, with the links, the address tags and the language tags that search engines expect. It doesn't translate by itself: `todo` hands out only the pieces that are new or changed, a person or an AI fills them in, and `apply` saves them.

It comes from Vraki Atlas and the [Deovandski repo template](https://github.com/Deovandski/Deovandski-repo-template) (`tools/i18n.ts`), which have it from [#HusbandOutWorld](https://github.com/Deovandski/HusbandOutWorld) (`tools/i18n.py`). Their translation files work here as they are.

> [!IMPORTANT]
> Copy `example/i18n.json` and change it first: `site` (your address), `base` (such as `/MyRepo` for a GitHub Pages project site, or empty), `built` (where your build writes), `out`, `store` and `languages`. The `out` folder is replaced at every build, so give it a name of its own and add it to `.gitignore`. The script refuses to replace a folder it didn't write.

## What it does / what it touches

- **Reads** every `.html` page of the built site. The build itself is never changed.
- **`build` writes the `out` folder:** the original site, and beside it one folder per language (`/pt/`, `/ja/`) with every page. Pictures, styles and scripts aren't copied again; the pages point to the one copy.
- **What gets translated:** every element that holds text directly, the attributes `alt`, `title`, `aria-label`, `placeholder`, `data-alt` and `data-date-label`, and the page's title and description, also those for link previews.
- **What never does:** anything with `translate="no"`, and `<script>`, `<style>`, `<svg>`, `<code>`, `<pre>`, `<textarea>`, `<template>` and `<noscript>`.
- **A piece with no translation yet stays in the original language** and is marked with `lang`, so a screen reader still says it right. A half-translated site works.
- **On each translated page:** links to other pages stay in the language, `lang`, `dir`, the canonical address and `og:url` are set, and an optional line under the header says it is a translation and links to the original.
- **For search engines:** a page that is at least 90% translated is announced with `hreflang` links. Below that it is marked `noindex`.
- Everything else on a page stays as it was, character for character.

Text is known by a short hash of its original, so moving a page or changing its design costs nothing; only changed words come up again.

## Requirements

- Python 3.8 or newer. Nothing to install.
- Runs on Windows, macOS and Linux in [the repository's checks](../../.github/checks/), on small made-up files, at every change.

## Files

| File | What it is |
|---|---|
| [`Build-SiteTranslations.py`](Build-SiteTranslations.py) | The script |
| [`example/i18n.json`](example/i18n.json) | An example config |
| [`example/site/`](example/site/) | A made-up two-page site, standing in for your build |
| [`example/i18n/`](example/i18n/) | Its translations, in two pretend languages: English with accents (`en-XA`, complete) and one that runs right to left (`ar-XB`, barely started) |

## Setup

1. Copy the script into your repository (for example `tools/`), and `example/i18n.json` beside your project's other settings. Paths in it start from the config file.
2. For each language, write `<store>/<code>/meta.json`:

   ```json
   {
    "name": "Português",
    "html_lang": "pt-BR",
    "dir": "ltr",
    "banner": "Text of the line under the header, in this language. Leave it out for no line."
   }
   ```

   `dir` is `rtl` for a language that runs right to left. `banner` is put on the page as HTML; style it with the class `i18n-banner`.
3. If you like, add `<store>/<code>/glossary.json`: names and words that should always be translated the same way. `todo` names it in the work file for whoever translates.

## How to run it

**Option A: try the example**

```bash
python3 Build-SiteTranslations.py example/i18n.json status
python3 Build-SiteTranslations.py example/i18n.json build      # writes example/out
```

**Option B: translate what is new**

```bash
python3 tools/Build-SiteTranslations.py i18n.json todo --lang pt --out work-pt.json
# fill in every "t" in work-pt.json (the file says how)
python3 tools/Build-SiteTranslations.py i18n.json apply work-pt.json
```

**Option C: in the build, after your site's own**

```bash
npm run build
python3 tools/Build-SiteTranslations.py i18n.json build         # then publish the "out" folder
```

**Option D: tidy up, looking first**

```bash
python3 tools/Build-SiteTranslations.py i18n.json prune --dry-run
python3 tools/Build-SiteTranslations.py i18n.json prune
```

## Parameters / options

| Command | What it does |
|---|---|
| `status` | How much of each language is translated |
| `todo --lang CODE` | The pieces still waiting, as a work file. `--page notes/` for pages whose path starts so, `--max-words 2000` for a batch, `--out FILE` to save it |
| `apply FILE...` | Saves the filled-in `t` fields, and names the pieces whose tags or links differ from the original |
| `build` | Writes the site with every language |
| `prune` | Drops translations whose original is gone. `--dry-run` only counts them |

| In the config | Default | What it is |
|---|---|---|
| `site` | (required) | The site's address, such as `https://example.com` |
| `languages` | (required) | Their codes, such as `["pt", "ja"]`. Each is a folder of the published site |
| `base` | empty | The path the site is served under, such as `/MyRepo` |
| `built`, `out`, `store` | `dist`, `_site`, `content/i18n` | The folders of the build, the published site and the translations |
| `source` | English | The original's `code` and `name` |
| `skip` | none | Pages to leave out, such as `["drafts/*"]` |
| `ready_at` | `0.9` | How much of a page has to be translated before search engines are told about it |
| `shared_pages` | `5` | A piece on this many pages is kept in `_shared.json` instead of with one page |

## Reading the results

- `build` prints the number of pages and languages, and how much of each language is translated.
- `apply` prints how many translations it saved, and a "look at" line for each one whose tags don't match the original. It is saved anyway, so check those.
- Exit code 0 when it worked; 2 when the config, a translation file or the built site isn't right, with the reason.

## How to modify it

- **Which attributes are translated:** `ATTRS` at the top. **Which tags are skipped:** `SKIP`.
- **What goes in `_shared.json`:** `SHARED`, or put `class="i18n-shared"` on the element.
- **What makes two texts the same:** `norm()`. Changing it changes every hash; the stored translations are found again by their saved original, so nothing is lost.
- **Your own link attributes** (a photo viewer's, for example): `LINKS`.
- **Text your scripts show** isn't in the pages, so it isn't found. Put it in the HTML (for example a hidden `<div class="i18n-shared">`) and let the script read it from there.
- **How it was checked:** on the template's 5 pages in 15 languages it gives the same pages as the original tool. The one difference is a class and a data attribute on the link in the line under the header, which belong to the template's language menu.
