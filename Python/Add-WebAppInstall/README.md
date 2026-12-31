# Add-WebAppInstall

Makes a built static website an installable web app (PWA): browsers offer "Install", it gets a home-screen icon and shortcuts, and pages a reader has opened keep working with no signal. It writes the app manifest, the icons and a service worker into the site, and with `--inject` puts the few `<head>` lines every page needs.

It comes from #HusbandOutWorld (`tools/pwa.py` and `site/sw.js`), which took it from the Deovandski site ([#160](https://github.com/Deovandski/Deovandski/pull/160)). There it's a module the site's build imports; here it's a command with a config file.

> [!IMPORTANT]
> Copy `example-webapp.json` and change everything in it: the name, colours, logo, shortcuts and `base`. `base` is `""` for a site at a domain root and `"/<repo>"` for a GitHub project site. Keep `cache_prefix` the same from one deploy to the next.

## What it does / what it touches

Writes into the site folder you pass (the build output, never your source):

| File | What it is |
|---|---|
| `manifest.webmanifest` | Name, short name, description, colours, icons and shortcuts, with `id`, `start_url` and `scope` set to `base` |
| `sw.js` | The service worker, from `sw-template.js` with your settings filled in |
| `icons/icon-192.png`, `icons/icon-512.png` | The logo, transparent edges kept |
| `icons/icon-maskable-512.png` | The logo with extra margin on the background colour, because Android crops it to a circle |
| `icons/apple-touch-icon.png` | The logo on the background colour, because iOS turns transparency black |
| `icons/shortcut-<n>-96.png` | One per shortcut that names an image |

With `--inject`, every `.html` file with a `</head>` gets a block between `<!-- web-app-install -->` markers: the manifest link, the theme colour, the home-screen icon and a script that registers the worker once the page has loaded and the browser is idle. Running it again replaces that block. Without `--inject` it prints the block for you to put in your page template. Your logo and shortcut pictures are only read.

What the worker does on the reader's device:

- **Saves:** the home pages with their CSS and scripts when it installs, every page the reader opens (as text), fonts, the manifest and the icons.
- **Never saves:** pictures or anything from other sites, so it can't fill a phone's storage.
- **Always the latest deploy:** pages and files whose address doesn't change come from the network first, with a 4-second fallback to the saved copy. Only files with `?v=<hash>` in their address are answered from the saved copy first, so an old copy is never paired with a new page.
- **Offline, for a page never opened:** a small "You're offline" page in your `offline_colors`, with a link home.

## Requirements

- Python 3.8 or newer.
- Pillow (`pip install Pillow`) when the config names a logo or shortcut images.
- The site served over HTTPS (GitHub Pages is), or browsers won't run the worker.
- Runs on Windows, macOS and Linux in [the repository's checks](../../.github/checks/), on small made-up files, at every change. The worker was checked for JavaScript errors, but it hasn't been installed from a real browser in this form.

## Files

| File | What it is |
|---|---|
| `Add-WebAppInstall.py` | The script |
| `sw-template.js` | The service worker it copies into the site |
| `example-webapp.json` | A config to copy and change |

## Setup

1. Copy the three files into your repository (for example under `tools/web-app/`). Keep `sw-template.js` next to the script.
2. Copy `example-webapp.json` to `webapp.json` and change it. Paths to the logo and shortcut images are relative to the config file.
3. Give the logo as a square PNG, 512 px or larger.

The config:

| Key | What it is |
|---|---|
| `base` | `""` at a domain root, `"/<repo>"` under a path |
| `name`, `short_name`, `description`, `lang` | What the install prompt and home screen show |
| `theme_color`, `background_color` | `#rrggbb`. The background is also behind the maskable and Apple icons. |
| `logo` | Square picture for the icons |
| `shortcuts` | `name`, `url`, and optionally `short_name`, `description`, `image` (a long-press menu on the app icon) |
| `homes` | Pages saved when the app installs, such as `["/", "/pt/"]` |
| `cache_prefix`, `version` | The worker's storage name. Change `version` to throw away everything saved. |
| `save_visited_pages` | `false` saves only the home pages |
| `extra_files` | More small files to keep offline, such as `/favicon.png` |
| `skip_files` | Files the worker never touches, such as a site-verification file |
| `offline_colors` | The "You're offline" page: background, text, link |

## How to run it

**Option A: check the config and see what would change**

```bash
python3 Add-WebAppInstall.py dist --config webapp.json --inject --dry-run
```

**Option B: write the files and add the `<head>` lines to every page**

```bash
python3 Add-WebAppInstall.py dist --config webapp.json --inject
```

**Option C: in GitHub Actions, after the build**

```yaml
- run: pip install Pillow
- run: python3 tools/web-app/Add-WebAppInstall.py _site --config tools/web-app/webapp.json --inject
```

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `site` | (required) | The built site folder |
| `--config` | (required) | The JSON config |
| `--inject` | off | Put the `<head>` lines into every `.html` page |
| `--dry-run` | off | Check the config and list what would change, write nothing |

## Reading the results

- `wrote:` and the files, then how many pages got the `<head>` lines, already had them, or have no `</head>`.
- Warnings when there's no logo (most browsers won't offer Install without icons), or the logo isn't square or is under 512 px.
- Exit code 0 when done, 2 when the site folder is missing or the config has a problem (each problem is printed).
- To check it in Chrome: open the deployed site, then DevTools, Application, Manifest and Service workers.

## How to modify it

- **Icon sizes and margins:** the `made` table in `main()`. The second number in each `fit()` call is how much of the icon the logo fills.
- **What the worker saves and when:** `sw-template.js`. `SAVED_KINDS` is what's saved besides pages; `NETWORK_TIMEOUT_MS` is how long a page waits for the network before using the saved copy.
- **The registration script:** `head_tags()`.
- Keep the `__PLACEHOLDERS__` in `sw-template.js`: the script fills them in by name.
