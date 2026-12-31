#!/usr/bin/env python3
"""Measures what each page of a built website costs a visitor at load, and checks it against a budget.

Usage:
    python3 Measure-PageWeight.py dist                               # table only
    python3 Measure-PageWeight.py dist --budget perf-budget.json     # exit 1 when a page is over
    python3 Measure-PageWeight.py dist --base /MyRepo --skip pt,es --markdown >> "$GITHUB_STEP_SUMMARY"

For every index.html in the site (the page's own folder is its address), it
measures, gzipped like GitHub Pages and most hosts send them:

    html    the page itself
    css     render-blocking stylesheets: <link rel="stylesheet"> and <style> in <head>
    js      every script the page runs at load: each <script src>, everything it
            imports with a static import (not import() on demand), and inline scripts
    eager   <img> tags without loading="lazy" (each one downloads at load)

The budget file (see example-perf-budget.json) gives limits in KB, and a count
for eager, with a default for every page and overrides per page:

    {"default": {"html": 60, "css": 40, "js": 120, "eager": 4},
     "pages":   {"index.html": {"js": 200}}}

Ported from the Deovandski site's scripts/perf-budget.mjs (Deovandski/Deovandski
#404) and the Deovandski repo template (tools/perf-budget.ts).
"""
import argparse
import gzip
import json
import os
import re
import sys
from urllib.parse import unquote

KEYS = ("html", "css", "js", "eager")
LINK_CSS = re.compile(r'<link\b[^>]*\brel=["\']?stylesheet["\']?[^>]*>', re.I)
HREF = re.compile(r'\bhref=["\']([^"\']+)["\']', re.I)
STYLE = re.compile(r"<style\b[^>]*>(.*?)</style>", re.I | re.S)
SCRIPT_SRC = re.compile(r'<script\b[^>]*\bsrc=["\']([^"\']+)["\']', re.I)
INLINE_SCRIPT = re.compile(r"<script\b(?![^>]*\bsrc=)([^>]*)>(.*?)</script>", re.I | re.S)
JSON_TYPE = re.compile(r'type=["\']?application/(?:ld\+)?json', re.I)
STATIC_IMPORT = re.compile(r"""(?:\bfrom|\bimport)\s*["'](\.{1,2}/[^"']+|/[^"']+)["']""")
IMG = re.compile(r"<img\b[^>]*>", re.I)
LAZY = re.compile(r'\bloading=["\']?lazy', re.I)
REAL_SRC = re.compile(r'(?<![-\w])src=["\'](?!data:)', re.I)


def gz(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return len(gzip.compress(data, compresslevel=6))


def kb(n):
    return f"{n / 1024:.0f} KB"


class Site:
    def __init__(self, root, base):
        self.root = root
        self.base = base.rstrip("/")

    def file(self, href, page_dir):
        """The file in the site that an href points to, or None (another site)."""
        if re.match(r"^[a-z][a-z0-9+.-]*:|^//", href, re.I):
            return None
        p = unquote(re.split(r"[?#]", href)[0])
        if p.startswith("/"):
            if self.base and (p == self.base or p.startswith(self.base + "/")):
                p = p[len(self.base):]
            return os.path.normpath(os.path.join(self.root, p.lstrip("/")))
        return os.path.normpath(os.path.join(page_dir, p))

    def read(self, path):
        with open(path, "rb") as fh:
            return fh.read()

    def measure(self, page):
        path = os.path.join(self.root, page)
        page_dir = os.path.dirname(path)
        html = self.read(path).decode("utf-8", errors="replace")
        end = html.lower().find("</head>")
        head = html[: end + 1] if end >= 0 else html

        css = 0
        for tag in LINK_CSS.findall(head):
            m = HREF.search(tag)
            f = m and self.file(m.group(1), page_dir)
            if f and os.path.isfile(f):
                css += gz(self.read(f))
        for body in STYLE.findall(head):
            css += gz(body)

        seen = set()
        stack = [self.file(src, page_dir) for src in SCRIPT_SRC.findall(html)]
        while stack:
            f = stack.pop()
            if not f or f in seen or not os.path.isfile(f):
                continue
            seen.add(f)
            src = self.read(f).decode("utf-8", errors="replace")
            for imp in STATIC_IMPORT.findall(src):
                stack.append(self.file(imp, os.path.dirname(f)))
        js = sum(gz(self.read(f)) for f in seen)
        for attrs, body in INLINE_SCRIPT.findall(html):
            if not JSON_TYPE.search(attrs):
                js += gz(body)

        eager = sum(1 for tag in IMG.findall(html) if not LAZY.search(tag) and REAL_SRC.search(tag))
        return {"html": gz(html), "css": css, "js": js, "eager": eager}


def pages(root, skip):
    found = []
    for d, dirs, files in os.walk(root):
        if d == root:
            dirs[:] = [x for x in dirs if x not in skip and not x.startswith("_")]
        if "index.html" in files:
            found.append(os.path.relpath(os.path.join(d, "index.html"), root).replace(os.sep, "/"))
    return sorted(found)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("site", help="The built site folder, such as dist or _site")
    ap.add_argument("--budget", help="Budget JSON file. Without it, the table is printed and nothing fails")
    ap.add_argument("--base", default="", help="The path the site is served under, such as /MyRepo. Leave it out on a custom domain")
    ap.add_argument("--skip", default="",
                    help="Comma-separated top folders to leave out, such as translated copies (pt,es). "
                         "Folders starting with _ are always left out")
    ap.add_argument("--markdown", action="store_true", help="Print a Markdown table (for a CI run's summary)")
    args = ap.parse_args()

    root = os.path.abspath(args.site)
    if not os.path.isdir(root):
        print(f"No {args.site}/ folder: build the site first.", file=sys.stderr)
        return 2
    budget = {"default": {}, "pages": {}}
    if args.budget:
        with open(args.budget, encoding="utf-8") as fh:
            budget.update(json.load(fh))

    site = Site(root, args.base)
    skip = {s.strip() for s in args.skip.split(",") if s.strip()}
    rows = []
    for page in pages(root, skip):
        limit = {**budget.get("default", {}), **budget.get("pages", {}).get(page, {})}
        got = site.measure(page)
        bad = [k for k in KEYS if limit.get(k) is not None and got[k] > (limit[k] if k == "eager" else limit[k] * 1024)]
        rows.append((page, got, limit, bad))

    if not rows:
        print("No index.html pages found.", file=sys.stderr)
        return 2
    over = sum(1 for r in rows if r[3])

    def name(page):
        return "/" + re.sub(r"index\.html$", "", page)

    def cell(got, limit, bad, k):
        v = str(got[k]) if k == "eager" else kb(got[k])
        if k not in bad:
            return v
        lim = str(limit[k]) if k == "eager" else f"{limit[k]} KB"
        return f"**{v}** (budget {lim})"

    if args.markdown:
        title = f": {over} page{'' if over == 1 else 's'} over" if over else (": all pages within budget" if args.budget else "")
        print(f"### Page weight{title}\n")
        print("| Page | HTML (gzip) | Blocking CSS (gzip) | JS at load (gzip) | Eager images |")
        print("| --- | --- | --- | --- | --- |")
        for page, got, limit, bad in rows:
            mark = "⚠️ " if bad else ""
            print(f"| {mark}`{name(page)}` | " + " | ".join(cell(got, limit, bad, k) for k in KEYS) + " |")
    else:
        for page, got, limit, bad in rows:
            status = "OVER " if bad else "ok   "
            print(f"{status} {name(page):<24} html {kb(got['html']):>7}  css {kb(got['css']):>7}  "
                  f"js {kb(got['js']):>7}  eager {got['eager']:>2}" + (f"   over: {', '.join(bad)}" if bad else ""))
        if args.budget:
            print(f"page weight: {over} page(s) over budget ({args.budget})" if over else "page weight: every page within budget")
    return 1 if over else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
