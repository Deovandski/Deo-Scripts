# Update-GodotWebExport

Finishes a Godot 4 web export that has Progressive Web App turned on, so players get each new deploy on their next visit and the game still works offline. It makes Godot's service worker fetch from the network first, gives the app a stable id and a short name, loads the engine script under a new address each export, writes a manifest for the landing page above the game, and replaces Godot's bare `<noscript>` line. Run it after every web export.

It comes from Sinoi the Fisherman (`tools/web_postexport.py`, issue #18; gassy-donkey has a copy). The game's own loading screen and its name are left out, and everything game-specific is an option.

> [!IMPORTANT]
> Pass `--app-id` the first time and never change it: browsers treat a new id as a new app, so players would have to install again. On a shared domain like `github.io`, use an id that's only yours, such as `/<repo>/`. The script is written against Godot 4.7's web export and stops (writing nothing) if Godot's template has changed.

## What it does / what it touches

Changes four files in the export folder, and with `--site-manifest` writes one in the folder above it. Each step is skipped if it's already done, so running it twice is safe.

| Step | File | What changes |
|---|---|---|
| 1 | `<name>.service.worker.js` | The page and every game file come from the network first, with `cache: 'no-cache'` (a cheap "not modified" when nothing changed). The saved copy is used only offline, or for the page after 4 seconds. Installing saves the whole game, `.wasm` and `.pck` too, so one online visit is enough for offline play. A new worker takes over at once, so no "update" prompt shows for a game that's already new. |
| 2 | `<name>.manifest.json` | Adds `id`, `short_name`, `description`, `theme_color` (the ones you pass), `lang` and the `games` category |
| 3 | `manifest.webmanifest` in the folder above (`--site-manifest`) | The same app seen from the landing page, so "Install" works there too. Both manifests get the whole site as their scope, and installing from either page opens straight into the game. |
| 4 | `<name>.html` | Loads `<name>.js?v=<CACHE_VERSION>`, a new address every export, so the browser can't run the old script with a new page. `<noscript>` says what the page is and links home. Adds the meta description. |
| 5 | `<name>.js` (`--expose-as NAME`) | Makes Godot's file system and audio reachable from the page as `window.NAME`, so your page can save the game and pause the sound when the app goes to the background, which Godot can't do itself because the browser stops its frames there |

The worker keeps its own scope (the game's folder), so the landing page is never served by it.

## Requirements

- Python 3.9 or newer. Nothing to install.
- A Godot 4.7 web export with **Progressive Web App** on, and without threads or **Ensure Cross Origin Isolation Headers** (the network-first worker doesn't add those headers; the script stops if they're on).
- Tested on Linux against a stand-in export built from Godot 4.7.2's own page and service-worker templates. It hasn't been run on a real export or on Windows or macOS, and the worker hasn't been run in a browser in this form.

## Setup

1. Copy `Update-GodotWebExport.py` into your repository (for example as `tools/Update-GodotWebExport.py`).
2. Pick the app id once (`/<repo>/` is a good choice) and keep it in your build script.
3. With `--site-manifest`, add `<link rel="manifest" href="manifest.webmanifest">` to the landing page's `<head>`.

## How to run it

**Option A: see what would change**

```bash
python3 Update-GodotWebExport.py site/play --app-id /my-game/ --dry-run
```

**Option B: after every export**

```bash
python3 Update-GodotWebExport.py site/play --app-id /my-game/ --short-name "My Game" --description "A short game about fishing." --theme-color "#10243a" --site-manifest
```

**Option C: in GitHub Actions, right after the export step**

```yaml
- run: python3 tools/Update-GodotWebExport.py site/play --app-id /${{ github.event.repository.name }}/ --short-name "My Game" --description "A short game about fishing." --theme-color "#10243a" --site-manifest
```

Then run [Test-GodotWebDeploy](../Test-GodotWebDeploy/) on the site to check a deploy in a real browser.

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `folder` | (required) | The web export folder |
| `--name` | found from `<name>.service.worker.js` | The export's file name without extension |
| `--app-id` | none (a warning) | The app's id, such as `/my-game/` |
| `--short-name` | none | The name under the home-screen icon |
| `--description` | none | One line about the game, for the manifest, the meta description and `<noscript>` |
| `--theme-color` | none | Browser bar colour, `#rrggbb` |
| `--lang` | `en` | The game's language |
| `--site-manifest` | off | Write the landing page's manifest and widen the app's scope to the whole site |
| `--home-link` | `../` | Where the `<noscript>` link goes |
| `--expose-as` | off | Make Godot's file system and audio reachable as `window.NAME` |
| `--dry-run` | off | Show what would change, write nothing |

## Reading the results

- One line per step: what it changed, or `already` when it was done before.
- Exit code 0 when done; 1 when Godot's template has changed or the export adds cross-origin isolation headers (nothing is written); 2 when the folder or a file is missing.

## How to modify it

- **The worker's behaviour:** `SW_FETCH` (the fetch handler that replaces Godot's) and `SW_PATCHES` (the install and activate changes). `NETWORK_TIMEOUT_MS` is how long the page waits for the network.
- **A newer Godot:** when the script stops with "Godot's template changed", compare the quoted text with your export's file and update the matching string at the top.
- **The `<noscript>` message:** `noscript_html` in `main()`.
- **Your own loading screen:** Sinoi puts its own sprite over Godot's splash (`boot_screen()` in its `tools/web_postexport.py`). Add a step like `patch_page()` that replaces Godot's `<img id="status-splash" ...>` tag.
