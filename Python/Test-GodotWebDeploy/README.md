# Test-GodotWebDeploy

Rehearses a deploy of a Godot 4 web game in a real (headless) Chrome, on your own computer, before players see it. It serves a copy of the built site the way GitHub Pages does, lets the game's service worker install, then fakes a new export and checks that the next visit runs the new game, that the saved copies update, that the game still opens offline and that the landing page stays outside the game's worker.

It comes from Sinoi the Fisherman (`tools/check_fresh_deploy.py`, issue #18; gassy-donkey has a copy). The game's name and folder are options here, and the crash-mark check is optional.

> [!IMPORTANT]
> Run [Update-GodotWebExport](../Update-GodotWebExport/) on the export first. With Godot's own cache-first worker the first two checks fail, and that's the problem this pair fixes. Pass `--app-path` if the game isn't in `play/`.

## What it does / what it touches

- Copies the site to a temporary folder, so your build is never changed, and deletes the copy at the end.
- Serves it on `127.0.0.1` with `Cache-Control: max-age=600`, like GitHub Pages, under a path like a project site (`/my-site/`). Nothing is sent anywhere else.
- Opens the game in a fresh browser profile, waits for the worker, then changes the copy the way every export does: the page, `<name>.js` and the worker's `CACHE_VERSION`.

The checks:

| Check | Passes when |
|---|---|
| 1st visit after a deploy runs the new page | The page right after the deploy is the new one |
| 1st visit after a deploy runs the new script | ... and so is the engine script |
| After the worker updates, saved copies are new | Every saved `<name>.js` is the new one |
| Offline: the new game still opens | With the network off, the new page and script load |
| Landing page isn't controlled by the game's worker | Only when the site has an `index.html` above the game |
| Coming back after a deploy isn't taken for a crash | Only with `--running-key`: the game's "running" mark in local storage is gone when the next page starts |

## Requirements

- Python 3.8 or newer.
- Playwright for Python: `pip install playwright`.
- Chrome or Chromium: `--chrome PATH`, or Playwright's own (`python -m playwright install chromium`), or an installed Google Chrome, tried in that order.
- About a minute per run: it waits for the worker several times.
- Not run in a browser yet: there was no Chrome where it was written. Its options, its folder checks and the fake deploy were tested on Linux against a stand-in export built from Godot 4.7.2's own templates. The browser part is the same as Sinoi's working check, with names made generic.

## Setup

1. Copy `Test-GodotWebDeploy.py` into your repository (for example as `tools/Test-GodotWebDeploy.py`).
2. `pip install playwright`, then `python -m playwright install chromium` unless Chrome is already installed.

## How to run it

**Option A: game in `play/` under the site**

```bash
python3 Test-GodotWebDeploy.py site
```

**Option B: the game is the whole site, with a crash mark**

```bash
python3 Test-GodotWebDeploy.py build/web --app-path . --running-key my-game-running
```

**Option C: in GitHub Actions (Ubuntu runners have Chrome)**

```yaml
- run: pip install playwright
- run: python3 tools/Test-GodotWebDeploy.py site --chrome /usr/bin/google-chrome
```

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `site` | (required) | The built site folder |
| `--app-path` | `play` | The game's folder inside the site; `.` when the game is the whole site |
| `--name` | found from `<name>.service.worker.js` | The export's file name without extension |
| `--base-path` | `/my-site/` | The path the copy is served under |
| `--chrome` | Playwright's Chromium, then Google Chrome | Path to Chrome or Chromium |
| `--running-key` | none | The local-storage key your game sets while it runs |

## Reading the results

- A Markdown table: for each step, which page and script ran (`v1` before the deploy, `v2` after), whether the saved copies are new, and whether the worker controls the page.
- A `PASS` or `FAIL` line per check.
- Exit code 0 when every check passes, 1 when one fails, 2 when the folder or files are missing or there's no browser.

## How to modify it

- **What the fake deploy changes:** `fake_deploy()`. If your build renames more files each export, change them there too.
- **What's read from the page:** `state_js()`.
- **Waits:** the `wait_for_timeout` calls in `run()`. Raise them for a large game on a slow machine.
- **The crash mark:** your game sets a local-storage key while it runs and removes it on a clean exit. The check passes when a deploy doesn't leave that key behind for the next page.
