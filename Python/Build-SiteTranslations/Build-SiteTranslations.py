#!/usr/bin/env python3
"""Publishes a built website in more languages, from translations written ahead of time and kept in your repository.

Usage (build the site first; i18n.json is a copy of example-i18n.json):
    python3 Build-SiteTranslations.py i18n.json status                       # how much of each language is translated
    python3 Build-SiteTranslations.py i18n.json todo --lang pt --out work.json   # only the pieces that still need translating
    python3 Build-SiteTranslations.py i18n.json apply work.json              # save the "t" fields of a filled-in work file
    python3 Build-SiteTranslations.py i18n.json build                        # write the site with every language
    python3 Build-SiteTranslations.py i18n.json prune --dry-run              # translations whose original is gone

It doesn't translate by itself: a person or an AI fills in the work file.

Each built page is split into pieces: every element that holds text directly (a
paragraph, a heading, a button), and a few attributes such as alt. A piece is
known by a short hash of its original HTML, so text that doesn't change is never
translated twice, and only new or edited text shows up in `todo`. A piece with
no translation yet stays in the original language and is marked so, which means a
half-translated site still works. Everything else on the page stays as it was,
character for character.

Anything with translate="no" is left alone, and so are <script>, <style>,
<svg>, <code>, <pre>, <textarea>, <template> and <noscript>.

Needs Python 3.8 or newer, and nothing else.

Ported from Vraki Atlas and the Deovandski repo template (tools/i18n.ts), which
have it from #HusbandOutWorld (tools/i18n.py). Their translation files work here.
"""
import argparse
import fnmatch
import hashlib
import html
import json
import os
import posixpath
import re
import shutil
import sys

ATTRS = ("alt", "title", "aria-label", "placeholder", "data-alt", "data-date-label")   # the words a page keeps in attributes
OG = ("og:title", "og:description", "og:image:alt")
SKIP = {"script", "style", "svg", "noscript", "template", "code", "pre", "textarea"}
SHARED = {"header", "footer", "dialog", "nav"}     # pieces in these, or in class="i18n-shared", are kept in _shared.json
MARKER = ".built-by-i18n"                          # in the output folder: only a folder with it is ever replaced


class Broken(Exception):
    """Something isn't right, in words for a person."""


# ------------------------------------------------------------------ reading a page, with the place of everything in it

TOKEN = re.compile(r"""<!--.*?-->|<![^>]*>|<\?[^>]*>|<(?P<end>/?)(?P<name>[a-zA-Z][^\s/>]*)(?P<rest>(?:[^>"']|"[^"]*"|'[^']*')*)>""", re.S)
ATTR = re.compile(r"""(?P<name>[^\s"'<>/=]+)(?:\s*=\s*(?P<value>"[^"]*"|'[^']*'|[^\s"'<>`]+))?""")
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
RAW = {"script", "style", "textarea", "title", "iframe", "noembed", "noframes", "xmp"}
LETTER = re.compile(r"[^\W\d_]")
# Closing tags HTML lets a page leave out: which open element ends when this one starts, and where the search stops.
_BLOCKS = ("address article aside blockquote details div dl fieldset figcaption figure footer form h1 h2 h3 h4 h5 h6 "
           "header hgroup hr main menu nav ol p pre search section table ul").split()
CLOSES = {**{b: ({"p"}, {"button", "td", "th", "table", "template", "object"}) for b in _BLOCKS},
          "li": ({"li"}, {"ul", "ol", "menu"}), "dt": ({"dt", "dd"}, {"dl"}), "dd": ({"dt", "dd"}, {"dl"}),
          "option": ({"option"}, {"select", "datalist"}), "optgroup": ({"option", "optgroup"}, {"select"}),
          "td": ({"td", "th"}, {"table", "tr"}), "th": ({"td", "th"}, {"table", "tr"}), "tr": ({"tr"}, {"table"}),
          "tbody": ({"thead", "tbody"}, {"table"}), "tfoot": ({"thead", "tbody"}, {"table"})}


class Element:
    def __init__(self, name, start, inner, parent):
        self.name, self.start, self.inner, self.parent = name, start, inner, parent   # where its tag starts, and its inside
        self.inner_end = inner
        self.children, self.attrs, self.text = [], {}, False      # text: it holds words directly
        self.after_name = start + 1 + len(name)

    def get(self, name):
        a = self.attrs.get(name)
        return None if a is None else a[0]

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()


def attributes(raw, offset):
    """{name: (value, start, end)}: start and end are where the value stands in the page, with its quotes."""
    out = {}
    for m in ATTR.finditer(raw):
        name, value = m["name"].lower(), m["value"]
        if name in out:
            continue
        at = (m.end("name"),) * 2 if value is None else m.span("value")
        plain = "" if value is None else value[1:-1] if value[0] in "\"'" else value
        out[name] = (html.unescape(plain), offset + at[0], offset + at[1])
    return out


def parse(src):
    """The page as a tree. Everything in it knows where it stands in the text, so changes go in without touching the rest."""
    root = Element("#page", 0, 0, None)
    root.inner_end = len(src)
    open_, at = [root], 0

    def words(start, end):
        if not open_[-1].text and LETTER.search(html.unescape(src[start:end])):
            open_[-1].text = True

    def close(depth, where):
        while len(open_) > depth:
            open_.pop().inner_end = where
    while True:
        m = TOKEN.search(src, at)
        if not m:
            break
        words(at, m.start())
        at = m.end()
        if not m["name"]:
            continue
        name = m["name"].lower()
        if m["end"]:
            depth = next((i for i in range(len(open_) - 1, 0, -1) if open_[i].name == name), None)
            if depth:
                close(depth, m.start())
            continue
        drawing = any(e.name in ("svg", "math") for e in open_)
        if name in CLOSES and not drawing:
            ends, stops = CLOSES[name]
            for i in range(len(open_) - 1, 0, -1):
                if open_[i].name in ends:
                    close(i, m.start())
                    break
                if open_[i].name in stops:
                    break
        e = Element(name, m.start(), m.end(), open_[-1])
        e.attrs = attributes(m["rest"], m.start("rest"))
        open_[-1].children.append(e)
        if name in VOID or (drawing and m["rest"].endswith("/")):
            continue
        open_.append(e)
        if name in RAW and not drawing:
            stop = re.compile(rf"</{name}(?=[\s/>])", re.I).search(src, at)
            end = stop.start() if stop else len(src)
            words(at, end)
            at = end
    words(at, len(src))
    close(1, len(src))
    return root


# ------------------------------------------------------------------ pieces

# Astro's generated style ids. They change when a component moves or Astro is updated, with not a word different, so they
# aren't part of a piece's hash. Other builders don't have them.
STYLE_IDS = re.compile(r' data-astro-cid-[a-z0-9]+(?:="[^"]*")?')
TAG = re.compile(r'<[a-z][\w-]*(?:\s+[^\s=>"]+(?:="[^"]*")?)*\s*/?>', re.I)
WORDY = re.compile(r' (?:%s)="[^"]*"' % "|".join(ATTRS))
ENTITY = re.compile(r"&(?:#\d+|#x[0-9a-f]+|[a-z][a-z0-9]*);", re.I)
SPELLED = {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}


def norm(s):
    """Whitespace, quote style and how a letter is spelled in HTML don't change what a piece says, so they don't change its hash."""
    s = ENTITY.sub(lambda m: SPELLED.get(html.unescape(m[0]), html.unescape(m[0])), STYLE_IDS.sub("", s))
    s = s.replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"\s+", " ", s).strip()


def key(original):
    return hashlib.sha1(norm(original).encode("utf-8")).hexdigest()[:12]


def words_in(s):
    return len(re.sub(r"<[^>]+>", " ", s).split())


def pieces(root, src):
    """(element, attribute or None, original) of everything on a page that can be translated."""
    for e in root.walk():
        if e.name == "meta" and (e.get("name") == "description" or e.get("property") in OG) and e.get("content"):
            yield e, "content", e.get("content")

    def look(e):
        if e.name in SKIP or e.get("translate") == "no":
            return
        for a in ATTRS:
            if e.get(a) and LETTER.search(e.get(a)):
                yield e, a, e.get(a)
        if e.text and e.name not in ("#page", "html", "head", "body"):
            yield e, None, src[e.inner:e.inner_end]    # an alt inside a paragraph is part of that paragraph
            return
        for c in e.children:
            yield from look(c)
    yield from look(root)


def shared(e):
    while e:
        if e.name in SHARED or "i18n-shared" in (e.get("class") or "").split():
            return True
        e = e.parent
    return False


def with_style_ids(saved, now):
    """A stored translation with today's style ids: each tag takes the ids its twin has in the original on the page."""
    original, t = saved["en"], saved["t"]
    if not original or original == now:
        return t

    def twin(tag):   # the same tag in both languages: its ids and its translated attributes don't count
        return WORDY.sub("", STYLE_IDS.sub("", tag))
    ids = {}
    for tag in TAG.findall(now):
        ids.setdefault(twin(tag), []).append("".join(STYLE_IDS.findall(tag)))

    def put(m):
        left = ids.get(twin(m[0]), [""])
        id = left.pop(0) if len(left) > 1 else left[0]
        return re.sub(r"\s*/?>$", lambda end: id + end[0], STYLE_IDS.sub("", m[0]))
    return TAG.sub(put, t)


# ------------------------------------------------------------------ the site and its store

class Site:
    def __init__(self, config_path):
        try:
            with open(config_path, encoding="utf-8") as f:
                c = json.load(f)
        except OSError as e:
            raise Broken(f"{config_path}: {e.strerror}")
        except ValueError as e:
            raise Broken(f"{config_path}: {e}")
        if not c.get("site") or not c.get("languages"):
            raise Broken(f'{config_path} needs "site", its address, and "languages", a list of codes such as ["pt", "ja"]')
        odd = [x for x in c["languages"] if not re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*", x)]
        if odd:
            raise Broken(f"{config_path}: {', '.join(odd)} isn't a language code")
        here = os.path.dirname(os.path.realpath(config_path))
        self.built, self.out, self.store = (os.path.realpath(os.path.join(here, c.get(k, d)))
                                            for k, d in (("built", "dist"), ("out", "_site"), ("store", "content/i18n")))
        self.base = c.get("base", "").rstrip("/")       # "" or "/my-site"
        self.address = c["site"].rstrip("/") + self.base
        self.source = c.get("source", {"code": "en", "name": "English"})
        self.languages, self.skip = c["languages"], c.get("skip", [])
        self.ready_at, self.shared_pages = c.get("ready_at", 0.9), c.get("shared_pages", 5)

    # ---- the store: <store>/<code>/meta.json, _shared.json and pages/<page>.json

    def meta(self, code):
        return read_json(os.path.join(self.store, code, "meta.json"))

    def files(self, code):
        base = os.path.join(self.store, code)
        out = [os.path.join(base, "_shared.json")]
        for d, dirs, names in os.walk(os.path.join(base, "pages")):
            dirs.sort()
            out += [os.path.join(d, n) for n in sorted(names) if n.endswith(".json")]
        return [p for p in out if os.path.exists(p)]

    def translations(self, code):
        """{hash: {"en": original, "t": translation}}. The hash is worked out from the original again, so a find and replace
        that also touched the stored original loses nothing."""
        return {key(v["en"]) if v.get("en") else h: v
                for p in self.files(code) for h, v in read_json(p).items() if isinstance(v, dict) and v.get("t")}

    # ---- the built pages

    def pages(self):
        if not os.path.isdir(self.built):
            raise Broken(f"No {self.built}: build the site first.")
        out = []
        for d, _, names in os.walk(self.built):
            for n in names:
                p = os.path.relpath(os.path.join(d, n), self.built).replace(os.sep, "/")
                if p.endswith(".html") and p.split("/")[0] not in self.languages and not any(fnmatch.fnmatchcase(p, s) for s in self.skip):
                    out.append(p)
        return sorted(out)

    def read(self, page):
        """A page's text, or None for a file that isn't a whole page (such as Google's verification file)."""
        with open(os.path.join(self.built, *page.split("/")), encoding="utf-8", errors="surrogateescape", newline="") as f:
            src = f.read()
        return src if re.search(r"<html[\s>]", src, re.I) and re.search(r"</head\s*>", src, re.I) else None

    def inventory(self):
        """{hash: {"en", "words", "pages", "shared"}} of every piece of every page."""
        out = {}
        for page in self.pages():
            src = self.read(page)
            if src is None:
                continue
            for e, _, original in pieces(parse(src), src):
                s = out.setdefault(key(original), {"en": original, "words": words_in(original), "pages": [], "shared": False})
                if page not in s["pages"]:
                    s["pages"].append(page)
                s["shared"] = s["shared"] or shared(e)
        for s in out.values():
            s["shared"] = s["shared"] or len(s["pages"]) >= self.shared_pages
        return out

    # ---- addresses

    def path(self, page):
        """"notes/index.html" is served at "/notes/"."""
        return "/" + re.sub(r"(^|/)index\.html$", r"\1", page)

    def url(self, page, code=None):
        return self.address + (f"/{code}" if code else "") + self.path(page)

    def link(self, href, page, code):
        """A link to another page stays in the language. A file (a picture, a script) has one copy, in the original's folder."""
        if not href or re.match(r"[a-z][a-z0-9+.-]*:|//|[#?]", href, re.I):
            return href
        bare = re.split(r"[?#]", href)[0]
        file = re.search(r"\.[a-z0-9]+$", bare, re.I) and not re.search(r"\.html?$", bare, re.I)
        if href.startswith("/"):
            if href != self.base and not href.startswith(self.base + "/"):
                return href
            rest = href[len(self.base):]
            first = rest.split("/")[1] if "/" in rest else ""
            return href if file or first.startswith("_") or re.split(r"[?#]", first)[0] in self.languages else f"{self.base}/{code}{rest}"
        if not file:
            return href     # "../notes/" leads to the page in the same language by itself
        return self.base + posixpath.normpath(posixpath.join("/", posixpath.dirname(page), bare)) + href[len(bare):]

    def srcset(self, value, page, code):
        return re.sub(r"(^|,\s+)([^\s,]\S*)", lambda m: m[1] + self.link(m[2], page, code), value)


def read_json(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8-sig") as f:
        try:
            return json.load(f)
        except ValueError as e:
            raise Broken(f"{path}: {e}")


def write_json(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(value, f, ensure_ascii=False, indent=1)
        f.write("\n")


# ------------------------------------------------------------------ writing a page

class Edits:
    """Changes to a page's text, by where they go. Nothing else on the page moves."""

    def __init__(self, src):
        self.src, self.list = src, []

    def put(self, start, end, text):
        self.list.append((start, end, len(self.list), text))

    def set(self, e, name, value):
        quoted = '"' + value.replace("&", "&amp;").replace('"', "&quot;") + '"'
        if name in e.attrs:
            _, start, end = e.attrs[name]
            self.put(start, end, ("=" if start == end else "") + quoted)
        else:
            self.put(e.after_name, e.after_name, f" {name}={quoted}")

    def done(self):
        out, at = [], 0
        for start, end, _, text in sorted(self.list):
            out += [self.src[at:start], text]
            at = end
        return "".join(out) + self.src[at:]


LINKS = (("href", "link"), ("src", "link"), ("action", "link"), ("poster", "link"), ("data-full", "link"), ("srcset", "srcset"))


def relink(site, e, edits, page, code):
    if e.name == "link" and e.get("rel") in ("canonical", "alternate"):
        return
    for name, how in LINKS:
        old = e.get(name)
        if old:
            new = getattr(site, how)(old, page, code)
            if new != old:
                edits.set(e, name, new)


def translate(site, src, root, page, code, meta, store):
    """(the page in another language as edits, how much of it is translated)."""
    edits, total, done, replaced = Edits(src), 0, 0, set()
    for e, attr, original in pieces(root, src):
        n = words_in(original) or 1
        total += n
        saved = store.get(key(original))
        if not saved:
            if not attr and "lang" not in e.attrs:     # still the original: say so, for screen readers and right to left pages
                edits.set(e, "lang", site.source["code"])
                if meta.get("dir") == "rtl" and "dir" not in e.attrs:
                    edits.set(e, "dir", "ltr")
            continue
        done += n
        t = with_style_ids(saved, original)
        if attr:
            edits.set(e, attr, t)
            continue
        inner = Edits(t)
        for x in parse(t).walk():
            relink(site, x, inner, page, code)
        edits.put(e.inner, e.inner_end, inner.done())
        replaced.update(id(x) for c in e.children for x in c.walk())
    for e in root.walk():
        if id(e) not in replaced:
            relink(site, e, edits, page, code)
    top = next(e for e in root.walk() if e.name == "html")
    for name, value in (("lang", meta.get("html_lang", code)), ("dir", meta.get("dir", "ltr")), ("data-lang", code)):
        edits.set(top, name, value)
    for e in root.walk():
        if e.name == "link" and e.get("rel") == "canonical" and "href" in e.attrs:
            edits.set(e, "href", site.url(page, code))
        if e.name == "meta" and e.get("property") == "og:url" and "content" in e.attrs:
            edits.set(e, "content", site.url(page, code))
    if meta.get("banner"):
        note = (f'<div class="i18n-banner" role="note">{meta["banner"]} <a href="{site.base}{site.path(page)}" '
                f'hreflang="{site.source["code"]}" lang="{site.source["code"]}" translate="no">{html.escape(site.source["name"])}</a></div>')
        header = next((e for e in root.walk() if e.name == "header"), None)
        body = next((e for e in root.walk() if e.name == "body"), None)
        after = re.compile(r"</header\s*>", re.I).match(src, header.inner_end) if header else None
        if after or body:
            edits.put(*[after.end() if after else body.inner] * 2, note)
    return edits, done / total if total else 1


def head_extras(site, src, root, edits, page, coverage, code=None):
    """Tells search engines and scripts which languages are ready."""
    ready = [c for c in site.languages if coverage.get(c, 0) >= site.ready_at]
    lines = []
    if ready:
        lines = [f'<link rel="alternate" hreflang="{site.source["code"]}" href="{site.url(page)}">']
        lines += [f'<link rel="alternate" hreflang="{c}" href="{site.url(page, c)}">' for c in ready]
        lines.append(f'<link rel="alternate" hreflang="x-default" href="{site.url(page)}">')
    if code and code not in ready:
        lines.append('<meta name="robots" content="noindex">')
    end = re.search(r"</head\s*>", src, re.I).start()
    edits.put(end, end, "".join(lines))
    edits.set(next(e for e in root.walk() if e.name == "html"), "data-langs", " ".join(ready))


# ------------------------------------------------------------------ the commands

def inside(folder, other):
    try:
        return os.path.commonpath([folder, other]) == folder
    except ValueError:      # two drives, on Windows
        return False


def short(path):
    """A path as a person would type it from here, when it's under this folder."""
    path = os.path.realpath(path)
    return os.path.relpath(path).replace(os.sep, "/") if inside(os.path.realpath("."), path) else path


def cmd_build(site, args):
    if inside(site.out, site.built) or inside(site.out, site.store) or inside(site.built, site.out):
        raise Broken('"out" needs a folder of its own, apart from "built" and "store"')
    if os.path.isdir(site.out) and os.listdir(site.out) and not os.path.exists(os.path.join(site.out, MARKER)):
        raise Broken(f"{site.out} has something in it that this script didn't write, so it is left alone. "
                     "Delete it yourself, or give \"out\" another name")
    pages = site.pages()
    stores = {c: site.translations(c) for c in site.languages}
    metas = {c: site.meta(c) for c in site.languages}
    shutil.rmtree(site.out, ignore_errors=True)
    shutil.copytree(site.built, site.out)
    with open(os.path.join(site.out, MARKER), "w", encoding="utf-8") as f:
        f.write("Written by Build-SiteTranslations.py. The whole folder is replaced at each build.\n")
    sums, count = dict.fromkeys(site.languages, 0), 0

    def write(folder, page, text):
        to = os.path.join(folder, *page.split("/"))
        os.makedirs(os.path.dirname(to), exist_ok=True)
        with open(to, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
            f.write(text)
    for page in pages:
        src = site.read(page)
        if src is None:
            continue
        count += 1
        root = parse(src)
        made = {c: translate(site, src, root, page, c, metas[c], stores[c]) for c in site.languages}
        coverage = {c: cov for c, (_, cov) in made.items()}
        original = Edits(src)
        head_extras(site, src, root, original, page, coverage)
        write(site.out, page, original.done())
        for c, (edits, cov) in made.items():
            head_extras(site, src, root, edits, page, coverage, c)
            write(os.path.join(site.out, c), page, edits.done())
            sums[c] += cov
    print(f"{short(site.out)}: {count} pages in {len(site.languages) + 1} languages")
    print(" · ".join(f"{c} {100 * sums[c] / max(1, count):.0f}%" for c in site.languages))
    return 0


def cmd_status(site, args):
    found = site.inventory()
    words = sum(s["words"] for s in found.values())
    print(f"{site.source['name']}: {len(site.pages())} pages, {len(found)} pieces, {words:,} words")
    for c in site.languages:
        have = site.translations(c)
        done = sum(s["words"] for h, s in found.items() if h in have)
        waiting = sum(h not in have for h in found)
        print(f"{c}: {100 * done / max(1, words):.0f}% · {waiting} pieces waiting")
    return 0


def cmd_todo(site, args):
    if args.lang not in site.languages:
        raise Broken(f"{args.lang} isn't one of the languages: {', '.join(site.languages)}")
    have, items, left = site.translations(args.lang), [], args.max_words or float("inf")
    for h, s in site.inventory().items():
        if h in have or (args.page and not any(p.startswith(args.page) for p in s["pages"])):
            continue
        if items and s["words"] > left:
            break
        left -= s["words"]
        items.append({"h": h, "page": s["pages"][0], "en": s["en"], "t": ""})
    glossary = os.path.join(site.store, args.lang, "glossary.json")
    work = {"lang": args.lang, **({"glossary": short(glossary)} if os.path.exists(glossary) else {}),
            "rules": 'Translate "en" into "t". Keep every HTML tag and attribute exactly as it is: only the words people read or '
                     'hear change (text, alt, title, aria-label). Write names as the glossary says. Leave "t" empty to skip one.',
            "items": items}
    if args.out:
        write_json(os.path.abspath(args.out), work)
    else:
        print(json.dumps(work, ensure_ascii=False, indent=1))
    print(f"{len(items)} pieces, {sum(words_in(i['en']) for i in items)} words", file=sys.stderr)
    return 0


def shape(s):
    """The tags of a piece, and where they lead: both have to be the same in the translation."""
    return sorted(re.findall(r"</?[a-z][a-z0-9-]*", s.lower())), sorted(re.findall(r'\s(?:href|src|id|class)="[^"]*"', STYLE_IDS.sub("", s)))


def cmd_apply(site, args):
    found = site.inventory()
    for file in args.work:
        work = read_json(file)
        if work.get("lang") not in site.languages:
            raise Broken(f'{file}: its "lang" isn\'t one of the languages: {", ".join(site.languages)}')
        base, shards, saved, odd = os.path.join(site.store, work["lang"]), {}, 0, 0
        for item in work.get("items", []):
            t, original = (item.get("t") or "").strip(), item["en"]
            if not t:
                continue
            if shape(t) != shape(original):
                odd += 1
                print(f"look at {item['h']} ({item['page']}): its tags or links differ from the original", file=sys.stderr)
            h = key(original)
            s = found.get(h, {"pages": [item["page"]], "shared": False})
            slug = re.sub(r"(^|/)index$", "", re.sub(r"\.html$", "", s["pages"][0])) or "home"
            path = os.path.normpath(os.path.join(base, "_shared.json" if s["shared"] else os.path.join("pages", *f"{slug}.json".split("/"))))
            if not inside(os.path.realpath(base), os.path.realpath(path)):
                raise Broken(f"{file}: {item['page']} isn't a page of this site")
            shard = shards.setdefault(path, read_json(path))
            for old in [k for k, v in shard.items() if k != h and isinstance(v, dict) and v.get("en") and key(v["en"]) == h]:
                del shard[old]          # the same text under an older hash
            shard[h] = {"en": original, "t": t}
            saved += 1
        for path, shard in shards.items():
            write_json(path, dict(sorted(shard.items())))
        print(f"{work['lang']}: saved {saved} translations into {len(shards)} files" + (f", {odd} to look at" if odd else ""))
    return 0


def cmd_prune(site, args):
    found = site.inventory()
    for c in site.languages:
        dropped = 0
        for path in site.files(c):
            old = read_json(path)
            kept = {h: v for h, v in old.items() if (key(v["en"]) if v.get("en") else h) in found}
            dropped += len(old) - len(kept)
            if len(kept) != len(old) and not args.dry_run:
                if kept:
                    write_json(path, kept)
                else:
                    os.remove(path)
        print(f"{c}: {dropped} translations whose original is gone{' would be' if args.dry_run and dropped else ''}{' dropped' if dropped else ''}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("config", help="The config file, such as i18n.json")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="How much of each language is translated")
    todo = sub.add_parser("todo", help="The pieces that still need translating, as a work file")
    todo.add_argument("--lang", required=True)
    todo.add_argument("--page", help="Only pages whose path starts like this, such as notes/")
    todo.add_argument("--max-words", type=int, help="Stop after about this many words")
    todo.add_argument("--out", help="Write the work file here instead of printing it")
    sub.add_parser("apply", help="Save filled-in work files").add_argument("work", nargs="+")
    sub.add_parser("build", help="Write the site with every language")
    sub.add_parser("prune", help="Drop translations whose original is gone").add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    try:
        return {"status": cmd_status, "todo": cmd_todo, "apply": cmd_apply, "build": cmd_build, "prune": cmd_prune}[args.command](Site(args.config), args)
    except (Broken, OSError) as e:
        print(e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
