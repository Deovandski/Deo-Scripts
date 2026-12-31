#!/usr/bin/env python3
"""List every place a website (and a Godot game) contacts or links to another site.

It answers three questions about the files in a folder, without running them:

1. LOADS    What does a page fetch from another site by itself? Scripts, styles,
            fonts, images, frames, media and forms that point at another host
            (HTML tags, and `@import` / `url()` in CSS).
2. CALLS    Which code makes network requests or opens links? `fetch`,
            `XMLHttpRequest`, `sendBeacon`, `WebSocket`, `EventSource` and
            `importScripts` in JavaScript; `HTTPRequest`, `HTTPClient` and the
            socket classes in GDScript; and code that opens a link, moves the
            page or opens the share sheet (`window.open`, `location = ...`,
            `navigator.share`, `OS.shell_open`). A request to a written-out address
            on another host is flagged; any other is listed for you to read.
3. LINKS    Which other sites can a visitor reach by pressing a link? Every
            `<a href>` to another host, and every address in the data files you
            name (for example the JSON a game reads its links from).

    python3 Find-OutboundContacts.py site                      # report on a website folder
    python3 Find-OutboundContacts.py site game/scripts         # several folders (HTML, CSS, JS, GDScript)
    python3 Find-OutboundContacts.py site tools/worker.py      # a file named by itself is read as code, whatever its type
    python3 Find-OutboundContacts.py site --own https://example.com/
    python3 Find-OutboundContacts.py site --data game/data/credits.json
    python3 Find-OutboundContacts.py site --json               # the same report as JSON
    python3 Find-OutboundContacts.py --config outbound.json --check   # for CI: exit 1 on anything not agreed

With --check and a config file the report becomes a rule that CI keeps:

    {
      "root": ".",
      "scan": ["site", "game/scripts"],
      "skip": ["site/play"],
      "own": ["https://example.com/my-site/"],
      "data": ["game/data/credits.json"],
      "policy": "PRIVACY.md",
      "hosts": {"github.com": "GitHub", "www.amazon.com": "Amazon"},
      "calls": {"site/debug/debug.js": {"request": 2, "note": "stats.json on this site"},
                "game/scripts/credits.gd": {"open": 3}}
    }

- a file loaded from another site fails, always;
- a request to a written-out address on another host fails, always;
- a link to a host that isn't in "hosts" fails; and when "policy" names a file
  (your privacy policy), each host's name must appear in it;
- a file's requests and link-opening calls must match the counts in "calls", so
  new network code can't slip in without someone reading it and updating the count
  (a "note" beside the counts says what the code does; the check ignores it).

Paths in the config are relative to the config file, or to "root" (itself
relative to the config file, for example ".." when the config sits in tools/).

Needs Python 3.8 or newer and nothing else. It reads source text: it can't see what a minified bundle or
a server does, so treat it as a check on your own code, not a proof.
"""
import argparse
import html.parser
import json
import pathlib
import re
import sys
import urllib.parse

# tag -> attributes that make the browser fetch something (or send a form somewhere) without a press on a link.
LOAD_ATTRS = {
    "script": ["src"], "img": ["src", "srcset"], "iframe": ["src"], "frame": ["src"], "embed": ["src"],
    "audio": ["src"], "video": ["src", "poster"], "source": ["src", "srcset"], "track": ["src"],
    "object": ["data"], "input": ["src"], "form": ["action"], "use": ["href", "xlink:href"], "image": ["href", "xlink:href"],
}
# <link rel="..."> values that fetch or connect; canonical, alternate and the like only name an address.
LOAD_RELS = {"stylesheet", "preload", "modulepreload", "prefetch", "preconnect", "dns-prefetch", "icon",
             "apple-touch-icon", "manifest", "prerender", "shortcut"}
REQUEST = re.compile(r"\b(fetch|importScripts)\s*\(|\bnew\s+(XMLHttpRequest|WebSocket|EventSource|Worker|SharedWorker)\b|"
                     r"\bnavigator\.(sendBeacon)\s*\(|\b(HTTPRequest|HTTPClient|WebSocketPeer|WebSocketMultiplayerPeer|"
                     r"ENetMultiplayerPeer|ENetConnection|WebRTCPeerConnection|StreamPeerTCP|StreamPeerTLS|PacketPeerUDP|TCPServer|UDPServer)\b")
# Opening a link, moving the page or opening the share sheet. A bare `location = ...` only counts in JavaScript
# files: in GDScript it's an ordinary name (save.location), so there it needs its window. or document. in front.
_OPEN = r"\bwindow\.open\s*\(|\bOS\.shell_open\s*\(|\bnavigator\.share\s*\(|\b(?:window|document|self|top|parent)\.location(?:\.href)?\s*=(?!=)|\b(?:window\.|document\.)?location\.(?:assign|replace)\s*\("
OPEN_GD = re.compile(_OPEN)
OPEN = re.compile(_OPEN + r"|(?<![\w.$])location(?:\.href)?\s*=(?!=)")
URL = re.compile(r"""(?:https?:)?//[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?::\d+)?[^\s"'<>)\\]*""")
CSS_URL = re.compile(r"""@import\s+(?:url\()?\s*["']?([^"')\s;]+)|url\(\s*["']?([^"')\s]+)""")
COMMENT_LINE = re.compile(r"^\s*(//|\*|/\*|#)")
CODE = {".js", ".mjs", ".ts", ".gd"}


def host_of(url: str) -> str:
    return (urllib.parse.urlsplit(url if not url.startswith("//") else "https:" + url).hostname or "").lower()


class Site:
    def __init__(self, own: list):
        self.own = [o.rstrip("/") for o in own]
        self.loads, self.calls, self.links, self.guessed_own = [], [], {}, set()

    def outside(self, url: str) -> bool:
        """True for an absolute address that isn't one of the site's own."""
        url = url.strip()
        if not re.match(r"^(https?:)?//", url, re.I):
            return False                       # relative, data:, mailto:, #anchor: nothing leaves the site
        full = ("https:" + url if url.startswith("//") else url).rstrip("/")
        return not any(full == o or full.startswith(o + "/") or full.startswith(o + "?") or full.startswith(o + "#") for o in self.own)

    def link(self, url: str, where: str) -> None:
        self.links.setdefault(host_of(url), []).append({"url": url, "where": where})


class Page(html.parser.HTMLParser):
    def __init__(self, site: Site, rel: str):
        super().__init__(convert_charrefs=True)
        self.site, self.rel, self.in_style, self.in_script = site, rel, False, False

    def where(self) -> str:
        return f"{self.rel}:{self.getpos()[0]}"

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        self.in_style, self.in_script = tag == "style", tag == "script" and "src" not in a
        if tag in ("a", "area") and self.site.outside(a.get("href", "")):
            self.site.link(a["href"], self.where())
        if tag == "link":
            rels = set(a.get("rel", "").lower().split())
            if rels & LOAD_RELS and self.site.outside(a.get("href", "")):
                self.site.loads.append({"where": self.where(), "what": f"<link rel=\"{a.get('rel', '')}\">", "url": a["href"]})
        if tag == "meta" and a.get("http-equiv", "").lower() == "refresh":
            m = re.search(r"url\s*=\s*(\S+)", a.get("content", ""), re.I)
            if m and self.site.outside(m.group(1)):
                self.site.loads.append({"where": self.where(), "what": "<meta refresh>", "url": m.group(1)})
        for attr in LOAD_ATTRS.get(tag, []):
            for part in a.get(attr, "").split(",") if attr == "srcset" else [a.get(attr, "")]:
                url = part.strip().split(" ")[0]
                if self.site.outside(url):
                    self.site.loads.append({"where": self.where(), "what": f"<{tag} {attr}>", "url": url})
        if a.get("style"):
            css(self.site, a["style"], self.rel, self.getpos()[0])

    handle_startendtag = handle_starttag

    def handle_endtag(self, tag):
        self.in_style = self.in_script = False

    def handle_data(self, data):
        if self.in_style:
            css(self.site, data, self.rel, self.getpos()[0])
        elif self.in_script:
            code(self.site, data, self.rel, self.getpos()[0])


def css(site: Site, text: str, rel: str, first_line: int = 1) -> None:
    for m in CSS_URL.finditer(text):
        url = m.group(1) or m.group(2)
        if site.outside(url):
            site.loads.append({"where": f"{rel}:{first_line + text.count(chr(10), 0, m.start())}", "what": "CSS", "url": url})


def code(site: Site, text: str, rel: str, first_line: int = 1) -> None:
    """Requests and link-opening calls in JavaScript or GDScript (also JavaScript kept in a GDScript string)."""
    opens = OPEN_GD if rel.endswith(".gd") else OPEN
    for n, line in enumerate(text.split("\n")):
        if COMMENT_LINE.match(line):
            continue
        for kind, pattern in (("request", REQUEST), ("open", opens)):
            for m in pattern.finditer(line):
                rest = line[m.end():]
                literal = re.match(r"""\s*["'`]([^"'`]*)["'`]""", rest)
                to = "another site" if literal and site.outside(literal.group(1)) else "this site" if literal else "worked out in code"
                site.calls.append({"where": f"{rel}:{first_line + n}", "file": rel, "kind": kind, "to": to,
                                   "code": line.strip()[:140], "url": literal.group(1) if literal else None})


def scan(site: Site, root: pathlib.Path, folders: list, skip: list) -> int:
    count = 0
    for folder in folders:
        base = root / folder
        if not base.exists():
            sys.exit(f"Find-OutboundContacts: nothing at {base}")
        files = [base] if base.is_file() else sorted(p for p in base.rglob("*") if p.is_file())
        for path in files:
            rel = path.relative_to(root).as_posix()
            if any(rel == s or rel.startswith(s.rstrip("/") + "/") for s in skip) or "/node_modules/" in "/" + rel or "/.git/" in "/" + rel:
                continue
            ext = path.suffix.lower()
            if ext not in CODE | {".html", ".htm", ".css"} and not base.is_file():
                continue                       # a file named by itself is read as code, whatever its type
            text = path.read_text(encoding="utf-8", errors="replace")
            count += 1
            if ext in (".html", ".htm"):
                for m in re.finditer(r"""<link[^>]*rel=["']canonical["'][^>]*href=["']([^"']+)""", text, re.I):
                    site.guessed_own.add("https://" + host_of(m.group(1)))
                page = Page(site, rel)
                page.feed(text)
            elif ext == ".css":
                css(site, text, rel)
            else:
                code(site, text, rel)
    return count


def data_links(site: Site, root: pathlib.Path, files: list) -> None:
    for name in files:
        text = (root / name).read_text(encoding="utf-8", errors="replace")
        for n, line in enumerate(text.split("\n"), 1):
            for m in URL.finditer(line):
                if site.outside(m.group(0)):
                    site.link(m.group(0).rstrip(".,;"), f"{name}:{n}")


def problems(site: Site, config: dict, root: pathlib.Path) -> list:
    out = [f"{l['where']}: {l['what']} loads {l['url']} from another site" for l in site.loads]
    out += [f"{c['where']}: a request to another site: {c['code']}" for c in site.calls if c["kind"] == "request" and c["to"] == "another site"]
    hosts = config.get("hosts", {})
    policy = (root / config["policy"]).read_text(encoding="utf-8") if config.get("policy") else None
    for host, places in sorted(site.links.items()):
        if host not in hosts:
            out.append(f"{places[0]['where']}: a link to {host}, which isn't in \"hosts\" ({len(places)} links). "
                       "Add it there, and name it in the privacy policy")
        elif policy is not None and hosts[host].lower() not in policy.lower():
            out.append(f"{config['policy']} doesn't name \"{hosts[host]}\" ({host}), but {places[0]['where']} links to it")
    counted = {}
    for c in site.calls:
        counted.setdefault(c["file"], {}).setdefault(c["kind"], 0)
        counted[c["file"]][c["kind"]] += 1
    agreed = config.get("calls", {})
    for name in sorted(set(counted) | set(agreed)):
        said = {k: v for k, v in agreed.get(name, {}).items() if k in ("request", "open")}   # "note" is for people
        if counted.get(name, {}) != said:
            out.append(f"{name}: network code changed: found {json.dumps(counted.get(name, {}))}, \"calls\" says "
                       f"{json.dumps(said)}. Read the new code, then update the count")
    return out


def report(site: Site, files: int) -> None:
    print(f"Read {files} files. Own addresses: {', '.join(site.own) or '(none given)'}\n")
    print(f"LOADS from another site: {len(site.loads)}")
    for l in site.loads:
        print(f"  {l['where']}  {l['what']}  {l['url']}")
    print(f"\nCALLS in code: {len(site.calls)}")
    for c in site.calls:
        print(f"  {c['where']}  {c['kind']:7}  to {c['to']:18}  {c['code']}")
    total = sum(len(v) for v in site.links.values())
    print(f"\nLINKS to other sites: {total} links to {len(site.links)} hosts")
    for host, places in sorted(site.links.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        print(f"  {host}  ({len(places)})  first at {places[0]['where']}")


def main() -> None:
    ap = argparse.ArgumentParser(description="List every place a website or Godot game contacts or links to another site.")
    ap.add_argument("folders", nargs="*", help="folders or files to read (HTML, CSS, JS, GDScript)")
    ap.add_argument("--own", action="append", default=[], help="an address that is this site (repeat for more); default: the hosts of the pages' canonical links")
    ap.add_argument("--skip", action="append", default=[], help="a folder or file to leave out (repeat for more), for example a built game engine")
    ap.add_argument("--data", action="append", default=[], help="a data file whose addresses are links the app opens (repeat for more)")
    ap.add_argument("--config", type=pathlib.Path, help="a JSON file with scan, skip, own, data, policy, hosts and calls")
    ap.add_argument("--check", action="store_true", help="exit 1 when something isn't agreed in the config")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    args = ap.parse_args()

    config = json.loads(args.config.read_text(encoding="utf-8")) if args.config else {}
    root = (args.config.resolve().parent / config.get("root", ".")).resolve() if args.config else pathlib.Path.cwd()
    folders = args.folders or config.get("scan", [])
    if not folders:
        ap.error("name a folder to read, or a --config with \"scan\"")
    site = Site(args.own + config.get("own", []))
    guess = not site.own
    if guess:                                   # first pass only to find the canonical hosts
        probe = Site([])
        scan(probe, root, folders, args.skip + config.get("skip", []))
        site.own = sorted(probe.guessed_own)
    files = scan(site, root, folders, args.skip + config.get("skip", []))
    data_links(site, root, args.data + config.get("data", []))

    if args.json:
        print(json.dumps({"own": site.own, "loads": site.loads, "calls": site.calls, "links": site.links}, indent=2))
    elif not args.check:
        report(site, files)
        if guess:
            print("\n(Own addresses were taken from the pages' canonical links; pass --own to set them.)")
    if args.check:
        found = problems(site, config, root)
        if found:
            print("Outside contacts that aren't agreed:")
            print("\n".join("  " + p for p in found))
            sys.exit(1)
        print(f"Outside contacts: {files} files read, nothing loaded from another site, "
              f"{sum(len(v) for v in site.links.values())} links to {len(site.links)} agreed hosts, "
              f"{len(site.calls)} network or link-opening calls, all as agreed.")


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    main()
