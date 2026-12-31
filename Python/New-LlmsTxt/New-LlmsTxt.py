#!/usr/bin/env python3
"""Write llms.txt, Markdown copies of every page, llms-full.txt and sitemap.xml into a built static site.

Run it on the build output (the folder you deploy), after every other build step:

    python3 New-LlmsTxt.py _site --url https://example.github.io/my-site

What it writes into the site folder:
    llms.txt         an index of the site (https://llmstxt.org/): one line per page, linked to its Markdown copy
    <page>/index.md  each page's main content as Markdown, next to its index.html (a "Markdown twin")
    llms-full.txt    every page in one file
    sitemap.xml      every indexed page (translations too), plus the files above
    robots.txt       only when the site sits at a domain root and the site doesn't already have one

Why: some AI tools can't run JavaScript, skip hidden content, cut long files off or can't reach a site at all, and
search-based ones only see indexed pages. Plain Markdown at a stable address avoids all of that.

What goes into the Markdown: only the page's <main> (or <body> when there's no <main>). Scripts, styles, forms,
buttons, dialogs and media are left out, and so is anything with the hidden attribute, aria-hidden="true" or
data-llms-skip (put that on decorations whose text means nothing read aloud, like a clock's digits). The page's
first <h1> is dropped, because the twin's own heading is the page title.
A page with <meta name="robots" content="noindex"> is left out of everything.
Pages under a folder (notes/first-note/) get that folder's own section in llms.txt.
Top folders named like a language (pt, es, pt-BR) are taken as translations: no twins, but listed in llms.txt
and the sitemap when they aren't marked noindex. Use --lang-dirs to name them yourself.

Ported from the Deovandski repo template's tools/llms.ts (and the Deovandski site's scripts/llms.mjs).
Standard library only. Exit codes: 0 done, 2 no site folder or no pages.
"""
import argparse
import html.parser
import os
import re
import sys
from urllib.parse import urljoin
from xml.sax.saxutils import escape as xml_escape

FULL_WARN_KB = 200   # past this, many readers cut llms-full.txt off
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr'}
SKIP_TAGS = {'script', 'style', 'svg', 'noscript', 'template', 'dialog', 'button', 'input', 'select', 'textarea',
             'iframe', 'canvas', 'video', 'audio', 'form', 'head'}
BLOCKS = {'p', 'div', 'section', 'article', 'header', 'footer', 'aside', 'nav', 'figure', 'figcaption', 'details',
          'summary', 'table', 'tr', 'dl', 'dt', 'dd', 'main', 'address'}
LANG_DIR = re.compile(r'^[a-z]{2,3}(-[A-Za-z]{2,4})?$')


# ---------------------------------------------------------------- a small DOM

class Node:
    def __init__(self, tag=None, attrs=None, text=None, parent=None):
        self.tag, self.attrs, self.text, self.parent = tag, dict(attrs or {}), text, parent
        self.children = []

    def find(self, tag, pred=None):
        for c in self.children:
            if c.tag == tag and (pred is None or pred(c)):
                return c
            if c.tag:
                hit = c.find(tag, pred)
                if hit:
                    return hit
        return None

    def text_content(self):
        if self.tag is None:
            return self.text
        return ''.join(c.text_content() for c in self.children)


class Builder(html.parser.HTMLParser):
    """Builds a Node tree. Forgiving: a closing tag closes everything opened after its match."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node('#document')
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        if tag in ('p', 'li', 'dt', 'dd', 'tr', 'td', 'th', 'option') and self.cur.tag == tag:
            self.cur = self.cur.parent            # an implied </p>, </li> ...
        node = Node(tag, [(k, v if v is not None else '') for k, v in attrs], parent=self.cur)
        self.cur.children.append(node)
        if tag not in VOID:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(Node(tag, [(k, v if v is not None else '') for k, v in attrs], parent=self.cur))

    def handle_endtag(self, tag):
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.children.append(Node(text=data, parent=self.cur))


def parse(path):
    b = Builder()
    with open(path, encoding='utf-8', errors='replace') as f:
        b.feed(f.read())
    b.close()
    return b.root


def meta(doc, name):
    m = doc.find('meta', lambda n: n.attrs.get('name', '').lower() == name)
    return (m.attrs.get('content') or '').strip() if m else ''


def noindex(doc):
    return 'noindex' in meta(doc, 'robots').lower()


# ---------------------------------------------------------------- HTML -> Markdown

def skipped(n):
    return (n.tag in SKIP_TAGS or 'hidden' in n.attrs or 'data-llms-skip' in n.attrs
            or n.attrs.get('aria-hidden') == 'true')


def block(s):
    s = s.strip()
    return f'\n\n{s}\n\n' if s else ''


def join(nodes, page_url, depth):
    """Children -> Markdown. Sibling elements with no space between them still read as separate words."""
    out, prev_el = '', False
    for c in nodes:
        s = to_md(c, page_url, depth)
        if prev_el and c.tag and s and out and not out[-1].isspace() and not s[0].isspace():
            out += ' '
        out += s
        if c.tag and s:
            prev_el = True
        elif s.strip():
            prev_el = False
    return out


def to_md(n, page_url, depth=0):
    if n.tag is None:
        return re.sub(r'\s+', ' ', n.text)
    if skipped(n):
        return ''
    tag = n.tag

    def kids(d=depth):
        return join(n.children, page_url, d)

    def absolute(u):
        try:
            return urljoin(page_url, u)
        except ValueError:
            return u

    h = re.fullmatch(r'h([1-6])', tag)
    if h:
        return block('#' * int(h.group(1)) + ' ' + kids().strip())
    if tag in ('ul', 'ol'):
        items = [c for c in n.children if c.tag == 'li' and not skipped(c)]
        lines = []
        for i, li in enumerate(items, 1):
            text = re.sub(r'\n{2,}', '\n', join(li.children, page_url, depth + 1).strip())
            lines.append('  ' * depth + (f'{i}.' if tag == 'ol' else '-') + ' ' + text)
        return '\n' + '\n'.join(lines) if depth else block('\n'.join(lines))
    if tag == 'pre':
        return block('```\n' + n.text_content().rstrip('\n') + '\n```')
    if tag == 'blockquote':
        return block('\n'.join(('> ' + line).rstrip() for line in kids().strip().split('\n')))
    if tag == 'hr':
        return block('---')
    if tag == 'br':
        return '\n'
    if tag == 'code':
        return '`' + n.text_content() + '`'
    if tag in ('strong', 'b'):
        t = kids().strip()
        return f'**{t}**' if t else ''
    if tag in ('em', 'i'):
        t = kids().strip()
        return f'*{t}*' if t else ''
    if tag == 'img':
        alt = (n.attrs.get('alt') or '').strip()
        return f'![{alt}]({absolute(n.attrs.get("src", ""))})' if alt else ''
    if tag == 'a':
        label = kids().strip()
        href = n.attrs.get('href')
        if not label:
            return ''
        if not href or href.startswith('#') or href.startswith('javascript:'):
            return label
        return f'[{label}]({absolute(href)})'
    if tag in ('td', 'th'):
        return kids().strip() + ' · '
    if tag in BLOCKS:
        return block(kids())
    return kids()


def tidy(md):
    md = re.sub(r' ·[ \t]*(?=\n|$)', '', md)       # table rows: no separator after the last cell
    md = '\n'.join(line.rstrip() for line in md.split('\n'))
    md = re.sub(r'[ \t]+\n', '\n', md)
    return re.sub(r'\n{3,}', '\n\n', md).strip()


# ---------------------------------------------------------------- pages

def page_dirs(site, skip_top):
    """Every folder holding an index.html, relative to the site, "" for the home page. Sorted."""
    found = []
    for root, dirs, files in os.walk(site):
        dirs.sort()
        if 'index.html' in files:
            rel = os.path.relpath(root, site).replace(os.sep, '/')
            rel = '' if rel == '.' else rel
            if not (rel and rel.split('/')[0] in skip_top):
                found.append(rel)
    return sorted(found)


def main():
    ap = argparse.ArgumentParser(description='Write llms.txt, Markdown twins, llms-full.txt and sitemap.xml '
                                             'into a built static site.')
    ap.add_argument('site', help='the built site folder (what you deploy), e.g. _site or dist')
    ap.add_argument('--url', required=True,
                    help='the site\'s public address with its base path, e.g. https://you.github.io/repo')
    ap.add_argument('--lang-dirs', default=None,
                    help='comma-separated top folders that hold translations (default: folders named like pt or pt-BR)')
    ap.add_argument('--skip', default='',
                    help='comma-separated top folders to leave out entirely (e.g. play for a game)')
    ap.add_argument('--no-robots', action='store_true', help='never write robots.txt')
    ap.add_argument('--dry-run', action='store_true', help='show what would be written, write nothing')
    args = ap.parse_args()

    site = os.path.abspath(args.site)
    if not os.path.isdir(site):
        print(f'No site folder at {site}: build the site first.', file=sys.stderr)
        return 2
    site_url = args.url.rstrip('/')
    at_root = not re.sub(r'^[a-z]+://[^/]+', '', site_url)
    skip = {s.strip().strip('/') for s in args.skip.split(',') if s.strip()}

    def url_of(d):
        return f'{site_url}/{d + "/" if d else ""}'

    if args.lang_dirs is not None:
        langs = [s.strip().strip('/') for s in args.lang_dirs.split(',') if s.strip()]
    else:
        langs = [d for d in sorted(os.listdir(site))
                 if LANG_DIR.match(d) and os.path.isfile(os.path.join(site, d, 'index.html'))]
    langs = [d for d in langs if os.path.isfile(os.path.join(site, d, 'index.html')) and d not in skip]

    pages = []
    for d in page_dirs(site, skip | set(langs)):
        file = os.path.join(site, d, 'index.html')
        doc = parse(file)
        if noindex(doc):
            continue
        url = url_of(d)
        main_el = doc.find('main') or doc.find('body')
        if main_el is not None:
            h1 = main_el.find('h1')
            if h1 is not None:
                h1.parent.children.remove(h1)
        title_el = doc.find('title')
        pages.append({
            'file': file, 'dir': d, 'url': url, 'md': url + 'index.md',
            'title': (title_el.text_content().strip() if title_el else '') or d or 'Home',
            'description': meta(doc, 'description'),
            'body': tidy(to_md(main_el, url)) if main_el is not None else '',
        })
    if not pages:
        print(f'No pages (index.html files) found in {site}.', file=sys.stderr)
        return 2

    home = next((p for p in pages if p['dir'] == ''), pages[0])
    site_title = home['title']
    ready_langs = [d for d in langs if not noindex(parse(os.path.join(site, d, 'index.html')))]

    written = []

    def write(rel, text):
        written.append((rel, len(text.encode('utf-8'))))
        if not args.dry_run:
            with open(os.path.join(site, rel), 'w', encoding='utf-8', newline='\n') as f:
                f.write(text)

    # Markdown twins
    for p in pages:
        head = [f'# {p["title"]}', '']
        if p['description']:
            head.append(f'> {p["description"]}')
        head += [f'> Web page: {p["url"]}', f'> Every page of {site_title}: {site_url}/llms.txt', '']
        write(os.path.join(p['dir'], 'index.md'), '\n'.join(head + [p['body'], '']))

    # llms-full.txt
    full = [f'# {site_title}', '']
    if home['description']:
        full += [f'> {home["description"]}', '']
    full += [f'Every page of {site_url}/ as Markdown, one after another. The index is {site_url}/llms.txt.', '']
    for p in pages:
        full += [f'## {p["title"]}', '', f'URL: {p["url"]}', '']
        if p['description']:
            full += [p['description'], '']
        full += [re.sub(r'^(#{1,5}) ', r'#\1 ', p['body'], flags=re.M), '']
    full_text = '\n'.join(full)
    full_bytes = len(full_text.encode('utf-8'))
    full_kb = -(-full_bytes // 1024)
    write('llms-full.txt', full_text)

    # llms.txt
    def section_of(p):
        parts = p['dir'].split('/')
        return parts[0] if len(parts) > 1 else None

    def entry(p):
        return f'- [{p["title"]}]({p["md"]})' + (f': {p["description"]}' if p['description'] else '')

    sections = {}
    for p in pages:
        s = section_of(p)
        if s:
            sections.setdefault(s, []).append(p)

    def section_title(folder):
        idx = next((p for p in pages if p['dir'] == folder), None)
        t = idx['title'].split(' · ')[0].strip() if idx else ''
        return t or folder[:1].upper() + folder[1:].replace('-', ' ')

    index = [f'# {site_title}', '']
    if home['description']:
        index += [f'> {home["description"]}', '']
    index.append(f'Web site: {site_url}/. Every page below links to its Markdown copy; on the site, '
                 'the same page is at the address without index.md.')
    if ready_langs:
        index += ['', 'Also published in: ' + ', '.join(f'{d} ({site_url}/{d}/)' for d in ready_langs) + '.']
    index += ['', '## Pages', '']
    index += [entry(p) for p in pages if not section_of(p)]
    index.append('')
    for folder, plist in sections.items():
        index += [f'## {section_title(folder)}', ''] + [entry(p) for p in plist] + ['']
    long_note = '. Long: some readers cut it off, so prefer the pages above.' if full_kb > FULL_WARN_KB else ''
    index += ['## Optional', '', f'- [Every page in one file]({site_url}/llms-full.txt): {full_kb} KB{long_note}',
              f'- [Sitemap]({site_url}/sitemap.xml)', '']
    write('llms.txt', '\n'.join(index))

    # sitemap.xml: every indexed page, translations included
    indexed = [url_of(d) for d in page_dirs(site, skip) if not noindex(parse(os.path.join(site, d, 'index.html')))]
    urls = indexed + [f'{site_url}/llms.txt', f'{site_url}/llms-full.txt'] + [p['md'] for p in pages]
    write('sitemap.xml', '\n'.join(['<?xml version="1.0" encoding="UTF-8"?>',
                                    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
                                   + [f'  <url><loc>{xml_escape(u)}</loc></url>' for u in urls]
                                   + ['</urlset>', '']))

    # robots.txt: crawlers only read it at a domain root, so a site under a base path can't use one
    if args.no_robots:
        robots = 'not written (--no-robots)'
    elif not at_root:
        robots = 'not written (the site is under a base path)'
    elif os.path.exists(os.path.join(site, 'robots.txt')):
        robots = 'kept the existing one'
    else:
        write('robots.txt', f'User-agent: *\nAllow: /\n\nSitemap: {site_url}/sitemap.xml\n')
        robots = 'written'

    if args.dry_run:
        for rel, size in written:
            print(f'would write {rel.replace(os.sep, "/")} ({size} bytes)')
    print(f'llms.txt: {len(pages)} pages, {len(sections)} section(s), {len(ready_langs)} translation(s) · '
          f'llms-full.txt: {full_kb} KB · {len(pages)} Markdown twins · sitemap.xml: {len(urls)} URLs · '
          f'robots.txt: {robots}' + (' · DRY RUN, nothing written' if args.dry_run else ''))
    if full_kb > FULL_WARN_KB:
        print(f'llms-full.txt is {full_kb} KB; llms.txt tells readers to prefer the per-page files.', file=sys.stderr)
    return 0


if __name__ == '__main__':
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    sys.exit(main())
