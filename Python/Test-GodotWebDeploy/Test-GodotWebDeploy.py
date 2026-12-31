#!/usr/bin/env python3
"""Rehearse a deploy of a Godot 4 web (PWA) game in a real browser, before players see it.

Run it on the built site, after the export and Update-GodotWebExport.py:

    python3 Test-GodotWebDeploy.py site --app-path play

It copies the site to a temp folder and serves it on this computer the way GitHub Pages does (browsers may keep
files for 10 minutes), opens the game in a fresh headless Chrome so its service worker installs, then "deploys":
changes the game page, the engine script and the worker's CACHE_VERSION, as every real export does. It checks:
  1. the first visit after the deploy runs the new page;
  2. ... and the new script;
  3. once the browser updates the worker, the saved copies are the new ones;
  4. the game still opens offline;
  5. the landing page (the site's index.html, if there is one) isn't controlled by the game's worker;
  6. with --running-key KEY: coming back after a deploy isn't taken for a crash (the game's "running" mark in local
     storage is gone when the next page starts).
Prints a table and a PASS or FAIL line per check. Nothing is sent anywhere: the server only listens on 127.0.0.1.

Adapted from Deovandski/Sinoi-the-fisherman tools/check_fresh_deploy.py (issue #18; also in gassy-donkey).
Needs Python Playwright (pip install playwright) and Chrome or Chromium: --chrome PATH, else Playwright's own
Chromium (python -m playwright install chromium), else an installed Google Chrome.
Exit codes: 0 all checks pass, 1 a check failed, 2 bad folder or no browser.
"""
import argparse
import asyncio
import functools
import glob
import http.server
import os
import pathlib
import re
import shutil
import sys
import tempfile
import threading

MARK = "__deoDeploy"


class PagesLikeHandler(http.server.SimpleHTTPRequestHandler):
    """max-age=600 and Last-Modified, like GitHub Pages."""

    def end_headers(self):
        self.send_header("Cache-Control", "max-age=600")
        super().end_headers()

    def log_message(self, *args):
        pass


def fake_deploy(app: pathlib.Path, name: str) -> None:
    """What every real export changes: the page, the engine script and the worker's CACHE_VERSION."""
    page = (app / f"{name}.html").read_text(encoding="utf-8")
    page = page.replace("</head>", '<meta name="deo-deploy" content="2"></head>', 1)
    # After Update-GodotWebExport the script is <name>.js?v=<CACHE_VERSION>, renamed by every export.
    page = re.sub(rf'src="{re.escape(name)}\.js\?v=([^"]*)"', rf'src="{name}.js?v=\1-deploy2"', page, count=1)
    (app / f"{name}.html").write_text(page, encoding="utf-8")
    with open(app / f"{name}.js", "a", encoding="utf-8") as f:
        f.write(f"\n;self.{MARK} = 2;\n")
    sw = (app / f"{name}.service.worker.js").read_text(encoding="utf-8")
    (app / f"{name}.service.worker.js").write_text(
        re.sub(r"const CACHE_VERSION = '([^']*)';", r"const CACHE_VERSION = '\1-deploy2';", sw, count=1),
        encoding="utf-8")


def state_js(name: str) -> str:
    return """async () => {
    const saved = [];
    for (const key of await caches.keys()) {
        const r = await (await caches.open(key)).match('NAME.js');
        saved.push(r ? (await r.text()).includes('MARK') : null);
    }
    return {
        page: document.querySelector('meta[name="deo-deploy"]') ? 2 : 1,
        script: self.MARK || 1,
        saved_new: saved.length > 0 && saved.every((v) => v === true),
        caches: saved.length,
        controlled: !!navigator.serviceWorker.controller,
        engine: typeof Engine !== 'undefined',
        crash_mark: self.__deoMarkAtStart || null,
    };
}""".replace("MARK", MARK).replace("NAME", name)


async def launch(p, chrome, profile):
    args = ["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
    tries = [{"executable_path": chrome}] if chrome else [{}, {"channel": "chrome"}]
    last = None
    for opts in tries:
        try:
            return await p.chromium.launch_persistent_context(profile, args=args, **opts)
        except Exception as e:  # no browser at that place: try the next
            last = e
    raise RuntimeError(f"no Chrome or Chromium to run: {str(last).splitlines()[0] if last else ''}")


async def run(base: str, app_url: str, app: pathlib.Path, name: str, chrome, profile: str,
              running_key, has_landing: bool) -> list:
    from playwright.async_api import async_playwright
    rows = []
    async with async_playwright() as p:
        ctx = await launch(p, chrome, profile)
        if running_key:
            # What the game's "running" mark was as each page started.
            await ctx.add_init_script("try { self.__deoMarkAtStart = localStorage.getItem(%r); } catch (e) {}"
                                      % running_key)
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        state = state_js(name)

        async def visit(label: str, wait=6000):
            await page.goto(app_url)
            await page.wait_for_timeout(wait)
            rows.append((label, await page.evaluate(state)))

        await page.goto(app_url)
        await page.wait_for_timeout(9000)   # the worker installs; Godot may reload once
        await visit("before the deploy")
        fake_deploy(app, name)
        await visit("1st visit after the deploy")
        await page.evaluate("navigator.serviceWorker.getRegistration().then((r) => r && r.update())")
        await page.wait_for_timeout(9000)
        await visit("after the worker updates")
        await ctx.set_offline(True)
        await visit("offline")
        await ctx.set_offline(False)
        if has_landing:
            await page.goto(base)
            await page.wait_for_timeout(1500)
            rows.append(("landing page", {"controlled": await page.evaluate("!!navigator.serviceWorker.controller")}))
        await ctx.close()
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description="Rehearse a deploy of a Godot web game in headless Chrome.")
    ap.add_argument("site", help="the built site folder (the game is in a folder inside it)")
    ap.add_argument("--app-path", default="play", help="the game's folder inside the site (default: play; "
                                                       "use . when the game is the whole site)")
    ap.add_argument("--name", help="the export's file name without extension (default: found from the folder)")
    ap.add_argument("--base-path", default="/my-site/",
                    help="the address path the site is served under, like a GitHub project site (default: /my-site/)")
    ap.add_argument("--chrome", help="path to Chrome or Chromium")
    ap.add_argument("--running-key", help="the local-storage key the game sets while it runs, to check a deploy "
                                          "isn't taken for a crash")
    args = ap.parse_args()

    src = pathlib.Path(args.site).resolve()
    if not src.is_dir():
        print(f"No site folder at {src}.", file=sys.stderr)
        return 2
    app_src = (src / args.app_path).resolve()
    if not app_src.is_dir():
        print(f"No game folder at {app_src}.", file=sys.stderr)
        return 2
    name = args.name
    if not name:
        found = glob.glob(str(app_src / "*.service.worker.js"))
        if len(found) != 1:
            print("Can't tell the export's name: there should be one <name>.service.worker.js, or pass --name.",
                  file=sys.stderr)
            return 2
        name = os.path.basename(found[0])[:-len(".service.worker.js")]
    for ext in (".html", ".js", ".service.worker.js"):
        if not (app_src / f"{name}{ext}").is_file():
            print(f"Missing {name}{ext} in {app_src}.", file=sys.stderr)
            return 2
    import importlib.util
    if importlib.util.find_spec("playwright") is None:
        print("Needs Python Playwright: pip install playwright", file=sys.stderr)
        return 2

    base_path = "/" + args.base_path.strip("/") + "/" if args.base_path.strip("/") else "/"
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="godot-deploy-"))
    root = tmp / "root"
    site = root / base_path.strip("/") if base_path != "/" else root
    shutil.copytree(src, site)
    app_rel = app_src.relative_to(src).as_posix()
    app = site / app_rel
    has_landing = app_rel != "." and (site / "index.html").is_file()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0),
                                             functools.partial(PagesLikeHandler, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}{base_path}"
    app_url = base + ("" if app_rel == "." else app_rel + "/")
    try:
        rows = asyncio.run(run(base, app_url, app, name, args.chrome, str(tmp / "profile"),
                               args.running_key, has_landing))
    except RuntimeError as e:
        print(f"{e}. Pass --chrome, or run: python -m playwright install chromium", file=sys.stderr)
        return 2
    finally:
        server.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    state = dict(rows)
    after, updated = state["1st visit after the deploy"], state["after the worker updates"]
    checks = [
        ("1st visit after a deploy runs the new page", after["page"] == 2),
        ("1st visit after a deploy runs the new script", after["script"] == 2),
        ("after the worker updates, saved copies are new", updated["saved_new"]),
        ("offline: the new game still opens", state["offline"]["engine"] and state["offline"]["script"] == 2),
    ]
    if has_landing:
        checks.append(("landing page isn't controlled by the game's worker", not state["landing page"]["controlled"]))
    if args.running_key:
        checks.append(("coming back after a deploy isn't taken for a crash",
                       not after["crash_mark"] and not updated["crash_mark"]))
    print("| Step | Page | Script | Saved copies new | Controlled |")
    print("| --- | --- | --- | --- | --- |")
    for label, s in rows:
        if "page" in s:
            print(f"| {label} | v{s['page']} | v{s['script']} | {'yes' if s['saved_new'] else 'no'} "
                  f"({s['caches']} cache) | {'yes' if s['controlled'] else 'no'} |")
        else:
            print(f"| {label} | | | | {'yes' if s['controlled'] else 'no'} |")
    print()
    for label, ok in checks:
        print(("PASS " if ok else "FAIL ") + label)
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
