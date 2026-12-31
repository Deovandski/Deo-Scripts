# Find-OutboundContacts

Lists every place a website, and a Godot game if you have one, contacts or links to another site, by reading the source files. It answers three questions:

1. **Loads:** what does a page fetch from another site by itself? Scripts, styles, fonts, images, frames, media and forms that point at another host.
2. **Calls:** which code makes network requests (`fetch`, `XMLHttpRequest`, `sendBeacon`, `WebSocket`, Godot's `HTTPRequest` and socket classes) or opens a link or the share sheet (`window.open`, `location = ...`, `navigator.share`, `OS.shell_open`)?
3. **Links:** which other sites can a visitor reach by pressing a link, in the pages and in the data files an app reads its links from?

With a small rule file and `--check`, the list becomes something CI keeps true: a privacy policy that says "nothing is sent anywhere, links go to these sites" stops being a promise someone has to remember.

It comes from a review of Sinoi the Fisherman ([#366](https://github.com/Deovandski/Sinoi-the-fisherman/pull/366)), where it runs in CI.

> [!IMPORTANT]
> `example-outbound.json` is Sinoi the Fisherman's rule file. For `--check`, copy it and change everything in it for your project: the folders to read, your site's own address, your privacy policy's path, the sites you link to and the counts for your own code. The plain report needs no rule file.

## What it does / what it touches

- Only reads files: `.html`, `.css`, `.js`, `.mjs`, `.ts` and `.gd` in the folders you name, plus any file you name by itself (read as code, whatever its type). It changes nothing and contacts nothing.
- An address counts as "another site" when it is absolute and doesn't start with one of your own addresses (`--own`). Relative addresses, `data:`, `mailto:` and `#anchors` stay on the site. `<link rel="canonical">`, `hreflang` and `og:` tags only name an address, so they aren't loads.
- A request whose address is written out in the code is marked "this site" or "another site". One whose address is built in code is marked "worked out in code": read it yourself.
- **What it can't see:** minified bundles, what a server does, an address put together at run time, and a Godot engine build. It checks your own source, it doesn't prove anything. Opening the pages in a browser and watching the requests is the other half.

With `--check` and a rule file it exits 1 when:

| What it found | Why it fails |
|---|---|
| A file loaded from another site | Always |
| A request to a written-out address on another site | Always |
| A link to a host that isn't in `hosts` | A new outside site needs a decision |
| A host in `hosts` whose name isn't in the `policy` file | The privacy policy must name it |
| A file whose requests or link-opening calls differ from `calls` | New network code needs reading; then update the count |

## Requirements

- Python 3.8 or newer. Nothing to install.
- Runs on Windows, macOS and Linux in [the repository's checks](../../.github/checks/), on small made-up files, at every change.

## Files

| File | What it is |
|---|---|
| `Find-OutboundContacts.py` | The script |
| `example-outbound.json` | A rule file to copy (Sinoi the Fisherman's) |

## Setup

For the report: none. For the CI check:

1. Copy the script and `example-outbound.json` into your repository, for example as `tools/Find-OutboundContacts.py` and `tools/outbound.json`.
2. Run the report (Option A) and read it. Fix anything loaded from another site.
3. Fill in the rule file: `own`, `scan`, `skip`, `data`, `policy`, then `hosts` (each outside site and the name your privacy policy uses for it) and `calls` (the counts the report shows, once you've read that code).
4. Run Option C until it passes, then add it to CI.

## How to run it

**Option A: the report (safe, read only)**

```bash
cd ~/code/my-site
python3 Find-OutboundContacts.py site --own https://example.com/my-site/
```

**Option B: a website and a Godot game, with the links the game opens**

```bash
python3 Find-OutboundContacts.py site game/scripts --own https://example.com/my-site/ --data game/data/credits.json
```

**Option C: the check, for CI**

```bash
python3 tools/Find-OutboundContacts.py --config tools/outbound.json --check
```

**Option D: the report as JSON**

```bash
python3 Find-OutboundContacts.py site --json > contacts.json
```

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `folders` | `scan` in the config | Folders or files to read |
| `--own URL` | the hosts of the pages' canonical links | An address that is this site (repeat for more) |
| `--skip PATH` | none | A folder or file to leave out, such as a built game engine (repeat for more) |
| `--data FILE` | none | A data file whose addresses are links the app opens (repeat for more) |
| `--config FILE` | none | The rule file |
| `--check` | off | Exit 1 when something isn't agreed in the rule file |
| `--json` | off | Print the report as JSON |

Rule file keys:

| Key | What it is |
|---|---|
| `root` | The project folder, relative to the rule file (`".."` when the file sits in `tools/`); default: the rule file's folder |
| `scan`, `skip`, `own`, `data` | The same as the options above, as lists |
| `policy` | Your privacy policy, as a text or Markdown file |
| `hosts` | `{"host": "name"}`: each outside site a link may go to, and the name the policy must contain |
| `calls` | `{"file": {"request": n, "open": n, "note": "..."}}`: the agreed counts per file; `note` is for people |

## Reading the results

- **LOADS** should be empty for a site that promises to load nothing from elsewhere. Each line is `file:line`, the tag and the address.
- **CALLS** lists `file:line`, `request` or `open`, where it goes, and the line of code.
- **LINKS** lists each outside host with how many links go there and the first place one is.
- `--check` prints one line per problem and exits 1, or one line saying everything is as agreed and exits 0.

## How to modify it

- **What counts as a load:** `LOAD_ATTRS` (tag and attribute) and `LOAD_RELS` (`<link rel>` values) at the top.
- **What counts as a request or a link-opening call:** the `REQUEST` and `_OPEN` patterns. In GDScript a bare `location = ...` is ignored on purpose (`save.location` is an ordinary name there).
- **Other file types:** `CODE`, and the extension list in `scan()`.
- **The rules:** `problems()`; each rule is a few lines.
- The same script lives in Sinoi the Fisherman as `tools/check_outbound.py`. A fix here goes there too.
