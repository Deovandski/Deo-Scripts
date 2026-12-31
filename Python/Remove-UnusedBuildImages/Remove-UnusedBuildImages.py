#!/usr/bin/env python3
"""Deletes pictures from a built website's assets folder that no page, script or stylesheet uses.

Usage:
    python3 Remove-UnusedBuildImages.py dist --dry-run         # list them, delete nothing
    python3 Remove-UnusedBuildImages.py dist                   # delete them from dist/_astro
    python3 Remove-UnusedBuildImages.py public --assets assets # another folder inside the site

Site builders such as Astro copy the full-size original of every imported
picture into the build (dist/_astro/), even when the pages only show resized
copies. Phone photos of 5-11 MB each add up fast: on the Deovandski site they
made the deploy 1.25 GB, past GitHub Pages' 1 GB limit. This reads every text
file in the built site (.html, .js, .css, .json, .svg, .xml, .txt, .md,
.webmanifest) and deletes each picture in the assets folder whose file name
appears in none of them, as is or URL-encoded. Only the build output is
touched; your source pictures are never read or changed.

Run it after the build and before the deploy. Ported from the Deovandski site
(Deovandski/Deovandski: scripts/prune-originals.mjs, issue #211) and the
Deovandski repo template (tools/prune-originals.ts).
"""
import argparse
import os
import re
import sys
from urllib.parse import quote

PICTURE = re.compile(r"\.(jpe?g|png|gif|webp|avif|heic|heif|tiff?|bmp)$", re.I)
TEXT = re.compile(r"\.(html?|js|mjs|cjs|css|json|md|txt|xml|svg|webmanifest|map)$", re.I)


def walk(root):
    for d, _, files in os.walk(root):
        for f in files:
            yield os.path.join(d, f)


def mb(n):
    return f"{n / 1e6:.1f}" if n < 1e7 else f"{n / 1e6:.0f}"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("site", help="The built site folder, such as dist or _site")
    ap.add_argument("--assets", default="_astro",
                    help='Folder inside the site whose pictures may be deleted. Default "_astro" (Astro). '
                         'Use "." for the whole site')
    ap.add_argument("--dry-run", action="store_true", help="Only list the pictures it would delete")
    args = ap.parse_args()

    site = os.path.abspath(args.site)
    assets = os.path.normpath(os.path.join(site, args.assets))
    if not os.path.isdir(site):
        print(f"No {args.site}/ folder: build the site first.", file=sys.stderr)
        return 2
    if os.path.commonpath([site, assets]) != site:
        print("--assets must be a folder inside the site.", file=sys.stderr)
        return 2
    if not os.path.isdir(assets):
        print(f"No {os.path.relpath(assets)} folder: nothing to do.")
        return 0

    files = list(walk(site))
    before = sum(os.path.getsize(f) for f in files)
    chunks = []
    for f in files:
        if TEXT.search(f):
            with open(f, encoding="utf-8", errors="replace") as fh:
                chunks.append(fh.read())
    text = "\n".join(chunks)

    def used(name):
        # The name as is, fully URL-encoded (encodeURIComponent) or with only spaces and such encoded (encodeURI).
        return any(v in text for v in {name, quote(name, safe=""), quote(name, safe="/:@!$&'()*+,;=-._~")})

    count = removed = 0
    for f in sorted(walk(assets)):
        rel = os.path.relpath(f, assets).replace(os.sep, "/")
        if not PICTURE.search(rel):
            continue
        # The path relative to the assets folder, or just the file name if pages use another prefix.
        if used(rel) or used(os.path.basename(rel)):
            continue
        size = os.path.getsize(f)
        removed += size
        count += 1
        if args.dry_run:
            print(f"unused: {os.path.relpath(f, site)} ({mb(size)} MB)")
        else:
            os.remove(f)

    verb = "would remove" if args.dry_run else "removed"
    print(f"{verb} {count} unused picture{'' if count == 1 else 's'} ({mb(removed)} MB); "
          f"the site {'would go' if args.dry_run else 'went'} from {mb(before)} MB to {mb(before - removed)} MB.")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
