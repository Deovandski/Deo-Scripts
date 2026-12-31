#!/usr/bin/env python3
"""Finish a Godot 4 web (PWA) export so players get each new deploy at once and the game still works offline.

Run it after every web export, on the export folder:

    python3 Update-GodotWebExport.py site/play --app-id /my-game/ --short-name "My Game" \\
        --description "A short game about fishing." --theme-color "#10243a" --site-manifest

What it changes (each step is skipped if it's already done, so running it twice is safe):
1. Service worker, network first. Godot's worker answers from its saved copy first, so after a deploy players
   keep the old game until they tap "update", and its install step fetches through the browser's own cache
   (GitHub Pages lets browsers keep files for 10 minutes), so a new worker can even save the old files. After
   this step:
   - the page and every game file come from the network first, fetched with cache: 'no-cache' (a cheap
     "not modified" when nothing changed); the saved copy is used only offline (or, for the page, after 4 s);
   - installing saves the whole game (the .wasm and .pck too), so one online visit is enough for offline play;
   - a new worker takes over at once, so no "new version ready" prompt shows for a game that's already new;
   - the folder address (/play/) falls back to the saved page offline.
   Godot gives every export a new CACHE_VERSION, so old saved copies are dropped when the new worker starts.
2. Manifest (<name>.manifest.json): adds the options you pass: a stable id, a short home-screen name, a
   description, the theme colour, the language and the "games" category.
3. Landing page (--site-manifest): writes manifest.webmanifest in the folder above the export, the same app seen
   from the site root, so "Install" works there too. Both manifests then share one id and one scope (the whole
   site), so installing from either page gives the same app, which opens straight into the game.
4. Game page (<name>.html): loads <name>.js as <name>.js?v=<CACHE_VERSION>, a new address each export, so the
   browser's in-memory copy of the old script can't run with a new page; replaces Godot's bare <noscript> line
   with what the page is and a link home; adds the meta description.
5. Engine (--expose-as NAME, optional): makes Godot's file system and audio objects reachable from the page as
   window.NAME, so the page can save the game to the browser's storage at once and pause the sound when the app
   goes to the background (the browser stops Godot's frames there, so Godot can't do either itself).

Adapted from Deovandski/Sinoi-the-fisherman tools/web_postexport.py (issue #18), with the game's own loading
screen left out and everything game-specific turned into options. Written against Godot 4.7's web export: if
Godot's template changes, the script stops with a message naming the step instead of guessing.
Standard library only. Exit codes: 0 done, 1 Godot's template has changed (nothing written), 2 bad folder.
"""
import argparse
import glob
import html
import json
import os
import re
import sys
import urllib.parse

SW_PATCHES = [
    # (what Godot writes, what we want, why)
    ("event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.addAll(CACHED_FILES)));",
     "event.waitUntil(caches.open(CACHE_NAME)\n\t\t.then((cache) => cache.addAll(FULL_CACHE.map((name) => "
     "new Request(name, { cache: 'no-cache' }))))\n\t\t.then(() => self.skipWaiting()));",
     "install saves the whole game, skipping the browser's cache, and takes over at once"),
    ("return ('navigationPreload' in self.registration) ? self.registration.navigationPreload.enable() : "
     "Promise.resolve();",
     "return ('navigationPreload' in self.registration) ? self.registration.navigationPreload.disable() : "
     "Promise.resolve();\n\t}).then(function () {\n\t\treturn self.clients.claim();",
     "no navigation preload (it could use the browser's cache); takes over open pages"),
]

# Godot's fetch handler (cache first) is replaced as a whole, from this line up to the 'message' handler.
SW_FETCH_START = "self.addEventListener(\n\t'fetch',"
SW_FETCH_END = "self.addEventListener('message'"
SW_FETCH_MARK = "Update-GodotWebExport: network first"
SW_FETCH = """// Update-GodotWebExport: network first. The page and the game files come from the network with
// cache: 'no-cache' (a cheap 304 when nothing changed), so the first visit after a deploy runs the new game.
// The saved copy is used only offline, or for the page after NETWORK_TIMEOUT_MS.
// Game files have no timeout: they're big and must match the page.
const NETWORK_TIMEOUT_MS = 4000;

function fetchFresh(cache, url, key, timeout) {
	const fresh = fetch(url, { cache: 'no-cache', credentials: 'same-origin' }).then((response) => {
		if (response.ok) {
			cache.put(key, response.clone());
		}
		return response;
	});
	if (!timeout) {
		return fresh;
	}
	const late = new Promise((resolve, reject) => setTimeout(() => reject(new Error('network timeout')), timeout));
	return Promise.race([fresh, late]);
}

self.addEventListener('fetch', (event) => {
	const isNavigate = event.request.mode === 'navigate';
	const scope = self.registration.scope;
	const url = event.request.url || '';
	if (!url.startsWith(scope)) {
		return;
	}
	const local = url.slice(scope.length).split('#')[0].split('?')[0];
	if (!isNavigate && !FULL_CACHE.includes(local)) {
		return;
	}
	// A navigation request can't be copied with new options, hence its URL.
	const key = isNavigate ? CACHED_FILES[0] : local;
	event.respondWith((async () => {
		const cache = await caches.open(CACHE_NAME);
		try {
			return await fetchFresh(cache, url, key, isNavigate ? NETWORK_TIMEOUT_MS : 0);
		} catch (e) {
			const saved = await cache.match(key);
			if (saved) {
				return saved;
			}
			if (isNavigate) {
				const offline = await caches.match(OFFLINE_URL);
				if (offline) {
					return offline;
				}
			}
			throw e;
		}
	})());
});

"""

GODOT_NOSCRIPT = "Your browser does not support JavaScript."
NOSCRIPT_MARK = "data-godot-noscript"
ENGINE_HOOK_BEFORE = "var GodotOS={request_quit"


class TemplateChanged(Exception):
    pass


def patch_service_worker(text):
    notes = []
    if "const ENSURE_CROSSORIGIN_ISOLATION_HEADERS = false;" not in text:
        raise TemplateChanged("service worker: this export adds cross-origin isolation headers (a threads export, "
                              "or 'Ensure Cross Origin Isolation Headers' is on); the network-first worker doesn't "
                              "add them. Export without threads, or turn that option off.")
    for before, after, why in SW_PATCHES:
        if after in text:
            notes.append(f"service worker: already done ({why})")
            continue
        if text.count(before) != 1:
            raise TemplateChanged(f"service worker: expected one '{before}'; Godot's template changed, so this script needs updating for your Godot version")
        text = text.replace(before, after)
        notes.append(f"service worker: {why}")
    if SW_FETCH_MARK in text:
        notes.append("service worker: already network first")
    else:
        start, end = text.find(SW_FETCH_START), text.find(SW_FETCH_END)
        if start < 0 or end < start:
            raise TemplateChanged("service worker: couldn't find Godot's fetch handler; Godot's template changed, so this script needs updating for your Godot version")
        text = text[:start] + SW_FETCH + text[end:]
        notes.append("service worker: page and game files network first (no-cache), saved copy offline")
    return text, notes


def patch_page(text, name, version, noscript_html, description):
    notes = []
    tag = f'<script src="{name}.js"></script>'
    if f'src="{name}.js?v=' in text:
        notes.append(f"game page: {name}.js already versioned")
    elif text.count(tag) != 1:
        raise TemplateChanged(f"game page: expected Godot's '{tag}'; Godot's template changed, so this script needs updating for your Godot version")
    else:
        text = text.replace(tag, f'<script src="{name}.js?v={urllib.parse.quote(version, safe="")}"></script>', 1)
        notes.append(f"game page: {name}.js loads with this export's version")
    if NOSCRIPT_MARK in text:
        notes.append("game page: <noscript> message already set")
    elif text.count(GODOT_NOSCRIPT) != 1:
        raise TemplateChanged(f"game page: expected Godot's '{GODOT_NOSCRIPT}'; Godot's template changed, so this script needs updating for your Godot version")
    else:
        text = text.replace(GODOT_NOSCRIPT, noscript_html, 1)
        notes.append("game page: <noscript> says what the page is, with a link home")
    if description:
        if re.search(r'<meta\s+name="description"', text):
            notes.append("game page: meta description already set")
        elif text.count("</title>") != 1:
            raise TemplateChanged("game page: expected one </title>")
        else:
            text = text.replace("</title>", f'</title>\n\t\t<meta name="description" '
                                            f'content="{html.escape(description)}">', 1)
            notes.append("game page: added the meta description")
    return text, notes


def main():
    ap = argparse.ArgumentParser(description="Finish a Godot 4 web (PWA) export: network-first service worker, "
                                             "manifest details, versioned script, landing-page manifest.")
    ap.add_argument("folder", help="the web export folder (holds <name>.html, .js, .service.worker.js ...)")
    ap.add_argument("--name", help="the export's file name without extension (default: found from the folder)")
    ap.add_argument("--app-id", help="the app's id, e.g. /my-game/. Must be unique on the site's domain and never "
                                     "change once players have installed it")
    ap.add_argument("--short-name", help="the name under the home-screen icon")
    ap.add_argument("--description", help="one line about the game (manifest, meta description, <noscript>)")
    ap.add_argument("--theme-color", help="browser bar colour, like #10243a")
    ap.add_argument("--lang", default="en", help="the game's language (default: en)")
    ap.add_argument("--site-manifest", action="store_true",
                    help="the app covers the folder above the export too: write its manifest.webmanifest")
    ap.add_argument("--home-link", default="../", help="where the <noscript> link goes (default: ../)")
    ap.add_argument("--expose-as", metavar="NAME",
                    help="make Godot's file system and audio reachable from the page as window.NAME")
    ap.add_argument("--dry-run", action="store_true", help="show what would change, write nothing")
    args = ap.parse_args()

    folder = os.path.abspath(args.folder)
    if not os.path.isdir(folder):
        print(f"No export folder at {folder}.", file=sys.stderr)
        return 2
    name = args.name
    if not name:
        found = glob.glob(os.path.join(folder, "*.service.worker.js"))
        if len(found) != 1:
            print("Can't tell the export's name: there should be one <name>.service.worker.js (export with "
                  "Progressive Web App on), or pass --name.", file=sys.stderr)
            return 2
        name = os.path.basename(found[0])[:-len(".service.worker.js")]
    paths = {k: os.path.join(folder, name + ext) for k, ext in
             (("page", ".html"), ("engine", ".js"), ("sw", ".service.worker.js"), ("manifest", ".manifest.json"))}
    missing = [p for p in paths.values() if not os.path.isfile(p)]
    if missing:
        print("Missing from the export (is Progressive Web App on in the export preset?): "
              + ", ".join(os.path.basename(p) for p in missing), file=sys.stderr)
        return 2
    if args.theme_color and not re.match(r"^#[0-9a-fA-F]{6}$", args.theme_color):
        print("--theme-color must look like #10243a", file=sys.stderr)
        return 2
    if not args.app_id:
        print("warning: no --app-id. Browsers then use the start address as the app's identity; on a shared domain "
              "like github.io, pass an id that's yours, such as /my-game/, and never change it.", file=sys.stderr)

    read = lambda p: open(p, encoding="utf-8").read()
    out, notes = {}, []
    try:
        sw, n = patch_service_worker(read(paths["sw"]))
        out[paths["sw"]] = sw
        notes += n

        manifest = json.loads(read(paths["manifest"]))
        game_name = manifest.get("name") or name
        extra = {"lang": args.lang, "categories": ["games"]}
        for key, value in (("id", args.app_id), ("short_name", args.short_name),
                           ("description", args.description), ("theme_color", args.theme_color)):
            if value:
                extra[key] = value
        if args.site_manifest:
            extra["scope"] = "../"
        manifest.update(extra)
        out[paths["manifest"]] = json.dumps(manifest, indent=2) + "\n"
        notes.append("manifest: " + ", ".join(sorted(extra)))

        if args.site_manifest:
            prefix = os.path.basename(folder) + "/"
            site = dict(manifest)
            site["start_url"] = prefix + manifest.get("start_url", f"./{name}.html").removeprefix("./")
            site["scope"] = "./"
            site["icons"] = [dict(icon, src=prefix + icon["src"]) for icon in manifest.get("icons", [])]
            site_path = os.path.join(os.path.dirname(folder), "manifest.webmanifest")
            out[site_path] = json.dumps(site, indent=2) + "\n"
            notes.append(f"landing page: {os.path.relpath(site_path)} (start_url {site['start_url']}); link it from "
                         "the landing page with <link rel=\"manifest\" href=\"manifest.webmanifest\">")

        version = re.search(r"const CACHE_VERSION = '([^']*)';", sw)
        if not version:
            raise TemplateChanged("game page: no CACHE_VERSION in the service worker; Godot's template changed, so this script needs updating for your Godot version")
        about = f"{html.escape(game_name)}: {html.escape(args.description)} " if args.description \
            else f"{html.escape(game_name)}: "
        noscript_html = (f'<p {NOSCRIPT_MARK} style="font-family:system-ui,sans-serif;padding:1rem">{about}This page '
                         f'runs the game, which needs JavaScript and WebGL. <a href="{html.escape(args.home_link)}">'
                         'About the game</a>.</p>')
        page, n = patch_page(read(paths["page"]), name, version.group(1), noscript_html, args.description)
        out[paths["page"]] = page
        notes += n

        if args.expose_as:
            if not re.match(r"^[A-Za-z_$][\w$]*$", args.expose_as):
                print("--expose-as must be a JavaScript name, like myGameGodot", file=sys.stderr)
                return 2
            hook = f"globalThis.{args.expose_as}={{get fs(){{return GodotFS}},get audio(){{return GodotAudio}}}};"
            engine = read(paths["engine"])
            if hook in engine:
                notes.append(f"engine: already exposes window.{args.expose_as}")
            elif engine.count(ENGINE_HOOK_BEFORE) != 1:
                raise TemplateChanged(f"engine: expected one '{ENGINE_HOOK_BEFORE}'; Godot's engine script changed, so this script needs updating for your Godot version")
            else:
                out[paths["engine"]] = engine.replace(ENGINE_HOOK_BEFORE, hook + ENGINE_HOOK_BEFORE, 1)
                notes.append(f"engine: Godot's file system and audio reachable as window.{args.expose_as}")
    except TemplateChanged as e:
        print(f"{str(e).rstrip('.')}. Nothing was written.", file=sys.stderr)
        return 1

    for path, text in out.items():
        if not args.dry_run:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
    for line in notes:
        print(line)
    if args.dry_run:
        print("DRY RUN, nothing written")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
