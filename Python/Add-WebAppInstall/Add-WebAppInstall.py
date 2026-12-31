#!/usr/bin/env python3
"""Make a built static site an installable web app (PWA) that keeps working offline.

Run it on the build output (the folder you deploy), after the pages are written:

    python3 Add-WebAppInstall.py _site --config webapp.json --inject

Writes into the site folder:
    manifest.webmanifest           name, colours, icons and shortcuts, so browsers offer "Install"
    sw.js                          the service worker, from sw-template.js next to this script
    icons/icon-192.png, icon-512.png, icon-maskable-512.png (extra margin for Android's circle crop),
    icons/apple-touch-icon.png, icons/shortcut-<n>-96.png   (only when the config names a logo or shortcut images)
With --inject it also puts the <head> lines into every .html page: the manifest link, the theme colour, the
home-screen icon and a small script that registers the worker once the page has loaded and the browser is idle.
Without --inject it prints those lines for you to add to your page template.
Running it again replaces what it wrote before. Source images are only read, never changed.

Adapted from Deovandski/HusbandOutWorld tools/pwa.py (itself from the Deovandski site, PR #160), turned into a
command with a config file. Needs Pillow only when the config names a logo or shortcut images.
Exit codes: 0 done, 2 bad config or missing site folder.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SW_TEMPLATE = os.path.join(HERE, 'sw-template.js')
MARK_START, MARK_END = '<!-- web-app-install -->', '<!-- /web-app-install -->'
COLOR = re.compile(r'^#[0-9a-fA-F]{6}$')

DEFAULTS = {
    'base': '', 'name': '', 'short_name': '', 'description': '', 'lang': 'en',
    'theme_color': '#000000', 'background_color': '#ffffff', 'logo': None, 'shortcuts': [],
    'homes': ['/'], 'cache_prefix': 'site', 'version': 'v1', 'save_visited_pages': True,
    'extra_files': [], 'skip_files': [], 'offline_colors': ['#ffffff', '#111111', '#0645ad'],
}


def head_tags(base, theme_color):
    """The <head> lines every page needs. base is '' or '/repo' (no trailing slash)."""
    return (
        f'{MARK_START}\n'
        f'<link rel="manifest" href="{base}/manifest.webmanifest">\n'
        f'<meta name="theme-color" content="{theme_color}">\n'
        f'<link rel="apple-touch-icon" href="{base}/icons/apple-touch-icon.png">\n'
        # registers once the page has loaded and the browser is idle, so it never competes with the page
        "<script>if('serviceWorker' in navigator){addEventListener('load',function(){"
        "(window.requestIdleCallback||setTimeout)(function(){"
        f"navigator.serviceWorker.register('{base}/sw.js',{{scope:'{base}/'}}).catch(function(){{}});"
        "},{timeout:4000});});}</script>\n"
        f'{MARK_END}'
    )


def rgb(hex_color):
    h = hex_color.lstrip('#')
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def fit(Image, img, size, scale, background=None):
    """img centred on a size x size canvas, taking `scale` of its width; transparent unless background."""
    canvas = Image.new('RGBA', (size, size), (*rgb(background), 255) if background else (0, 0, 0, 0))
    art = img.copy()
    art.thumbnail((round(size * scale), round(size * scale)), Image.LANCZOS)
    canvas.alpha_composite(art, ((size - art.width) // 2, (size - art.height) // 2))
    return canvas.convert('RGB') if background else canvas


def load_config(path):
    with open(path, encoding='utf-8') as f:
        cfg = {**DEFAULTS, **json.load(f)}
    here = os.path.dirname(os.path.abspath(path))
    problems = []
    if not cfg['name']:
        problems.append('"name" is required')
    for key in ('theme_color', 'background_color'):
        if not COLOR.match(cfg[key]):
            problems.append(f'"{key}" must look like #1a2b3c')
    if len(cfg['offline_colors']) != 3 or not all(COLOR.match(c) for c in cfg['offline_colors']):
        problems.append('"offline_colors" must be three colours like #1a2b3c: background, text, link')
    if cfg['base'] and not re.match(r'^/[^/].*[^/]$|^/[^/]$', cfg['base']):
        problems.append('"base" must be "" or start with / and have no trailing slash, like "/my-repo"')
    # images are relative to the config file
    if cfg['logo']:
        cfg['logo'] = os.path.join(here, cfg['logo'])
        if not os.path.isfile(cfg['logo']):
            problems.append(f'logo not found: {cfg["logo"]}')
    for sc in cfg['shortcuts']:
        if not sc.get('name') or not sc.get('url'):
            problems.append('every shortcut needs "name" and "url"')
        if sc.get('image'):
            sc['image'] = os.path.join(here, sc['image'])
            if not os.path.isfile(sc['image']):
                problems.append(f'shortcut image not found: {sc["image"]}')
    return cfg, problems


def main():
    ap = argparse.ArgumentParser(description='Make a built static site an installable web app (PWA).')
    ap.add_argument('site', help='the built site folder (what you deploy), e.g. _site or dist')
    ap.add_argument('--config', required=True, help='JSON file with the app\'s name, colours, logo... '
                                                    '(see example-webapp.json)')
    ap.add_argument('--inject', action='store_true', help='also put the <head> lines into every .html page')
    ap.add_argument('--dry-run', action='store_true', help='check the config and list what would change')
    args = ap.parse_args()

    site = os.path.abspath(args.site)
    if not os.path.isdir(site):
        print(f'No site folder at {site}: build the site first.', file=sys.stderr)
        return 2
    try:
        cfg, problems = load_config(args.config)
    except (OSError, ValueError) as e:
        print(f'Can\'t read the config: {e}', file=sys.stderr)
        return 2
    if problems:
        for p in problems:
            print(f'config: {p}', file=sys.stderr)
        return 2

    base_path = cfg['base'].rstrip('/')
    base = base_path + '/'                       # "/" or "/repo/", for the manifest and the worker
    files = ['manifest.webmanifest', 'sw.js']
    extra = ['manifest.webmanifest']             # what the worker saves besides pages, CSS and scripts
    icons, shortcuts = [], []
    Image = ImageOps = None
    if cfg['logo'] or any(sc.get('image') for sc in cfg['shortcuts']):
        try:
            from PIL import Image, ImageOps
        except ImportError:
            print('Pillow is needed for the icons: pip install Pillow', file=sys.stderr)
            return 2

    icons_dir = os.path.join(site, 'icons')
    if cfg['logo']:
        art = Image.open(cfg['logo']).convert('RGBA')
        if art.width != art.height:
            print(f'warning: the logo is {art.width}x{art.height}, not square; it will be centred with margins',
                  file=sys.stderr)
        if max(art.size) < 512:
            print('warning: the logo is under 512 px, so the 512 px icons will look soft', file=sys.stderr)
        made = {
            'icon-192.png': lambda: fit(Image, art, 192, 1.0),
            'icon-512.png': lambda: fit(Image, art, 512, 1.0),
            # Android crops "maskable" icons to a circle or squircle: keep the art inside the safe zone
            'icon-maskable-512.png': lambda: fit(Image, art, 512, 0.72, cfg['background_color']),
            # iOS fills transparency with black, so the touch icon gets the background colour behind it
            'apple-touch-icon.png': lambda: fit(Image, art, 180, 0.86, cfg['background_color']),
        }
        if not args.dry_run:
            os.makedirs(icons_dir, exist_ok=True)
            for name, draw in made.items():
                draw().save(os.path.join(icons_dir, name))
        for size in (192, 512):
            icons.append({'src': f'{base}icons/icon-{size}.png', 'sizes': f'{size}x{size}', 'type': 'image/png',
                          'purpose': 'any'})
        icons.append({'src': f'{base}icons/icon-maskable-512.png', 'sizes': '512x512', 'type': 'image/png',
                      'purpose': 'maskable'})
        extra += [f'icons/{n}' for n in made]
        files += [f'icons/{n}' for n in made]
    else:
        print('warning: no "logo" in the config, so the app has no icons and most browsers won\'t offer Install',
              file=sys.stderr)

    for i, sc in enumerate(cfg['shortcuts'], 1):
        entry = {'name': sc['name'], 'short_name': sc.get('short_name', sc['name']),
                 'url': base + sc['url'].lstrip('/')}
        if sc.get('description'):
            entry['description'] = sc['description']
        if sc.get('image'):
            fname = f'shortcut-{i}-96.png'
            if not args.dry_run:
                os.makedirs(icons_dir, exist_ok=True)
                ImageOps.fit(Image.open(sc['image']).convert('RGB'), (96, 96), Image.LANCZOS).save(
                    os.path.join(icons_dir, fname))
            entry['icons'] = [{'src': f'{base}icons/{fname}', 'sizes': '96x96', 'type': 'image/png'}]
            extra.append(f'icons/{fname}')
            files.append(f'icons/{fname}')
        shortcuts.append(entry)

    manifest = {
        'id': base, 'name': cfg['name'], 'short_name': cfg['short_name'] or cfg['name'],
        'description': cfg['description'], 'lang': cfg['lang'], 'start_url': base, 'scope': base,
        'display': 'standalone', 'background_color': cfg['background_color'], 'theme_color': cfg['theme_color'],
        'icons': icons, 'shortcuts': shortcuts,
    }
    with open(SW_TEMPLATE, encoding='utf-8') as f:
        sw = f.read()
    for key, value in {
        '__VERSION__': cfg['version'], '__PREFIX__': cfg['cache_prefix'],
        '__SAVE_VISITED__': 'true' if cfg['save_visited_pages'] else 'false',
        '__HOMES__': json.dumps([h.lstrip('/') for h in cfg['homes']]),
        '__EXTRA__': json.dumps(extra + [p.lstrip('/') for p in cfg['extra_files']]),
        '__SKIP__': json.dumps([p.lstrip('/') for p in cfg['skip_files']]),
        '__OFFLINE_COLORS__': json.dumps(cfg['offline_colors']),
    }.items():
        sw = sw.replace(key, value)
    if not args.dry_run:
        with open(os.path.join(site, 'manifest.webmanifest'), 'w', encoding='utf-8', newline='\n') as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
            f.write('\n')
        with open(os.path.join(site, 'sw.js'), 'w', encoding='utf-8', newline='\n') as f:
            f.write(sw)

    tags = head_tags(base_path, cfg['theme_color'])
    changed = skipped = same = 0
    if args.inject:
        block = re.compile(re.escape(MARK_START) + r'.*?' + re.escape(MARK_END), re.S)
        for root, _, names in os.walk(site):
            for name in names:
                if not name.endswith('.html'):
                    continue
                path = os.path.join(root, name)
                with open(path, encoding='utf-8', errors='surrogateescape') as f:
                    text = f.read()
                if MARK_START in text:
                    new = block.sub(lambda _: tags, text, count=1)
                elif re.search(r'</head\s*>', text, re.I):
                    new = re.sub(r'(</head\s*>)', lambda m: tags + '\n' + m.group(1), text, count=1, flags=re.I)
                else:
                    skipped += 1
                    continue
                if new == text:
                    same += 1
                else:
                    changed += 1
                    if not args.dry_run:
                        with open(path, 'w', encoding='utf-8', errors='surrogateescape', newline='') as f:
                            f.write(new)

    verb = 'would write' if args.dry_run else 'wrote'
    print(f'{verb}: ' + ', '.join(files))
    if args.inject:
        print(f'{"would add" if args.dry_run else "added"} the <head> lines to {changed} page(s)'
              + (f'; {same} page(s) already had them' if same else '')
              + (f'; {skipped} .html file(s) have no </head> and were left alone' if skipped else ''))
    else:
        print('Put these lines in every page\'s <head> (or run again with --inject):\n' + tags)
    if args.dry_run:
        print('DRY RUN, nothing written')
    return 0


if __name__ == '__main__':
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    sys.exit(main())
