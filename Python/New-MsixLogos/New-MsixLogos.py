#!/usr/bin/env python3
"""Makes every logo image a Windows app package (MSIX) needs, plus the Store listing tile, from one square picture.

Usage:
    python3 New-MsixLogos.py logo.png                             # writes packaging/Assets and packaging/StoreListing
    python3 New-MsixLogos.py logo.png --out my-app/packaging/Assets --background "#202028"
    python3 New-MsixLogos.py logo.png --dry-run                   # list the files, write nothing

From one square source picture (a PNG with a transparent background works
best, 512x512 or larger), it writes the logos with the names Windows and the
AppxManifest template expect:

    StoreLogo.scale-100/200/400.png                     50, 100, 200 px
    Square44x44Logo.scale-100/200/400.png               44, 88, 176 px
    Square44x44Logo.targetsize-16/24/32/48/256.png      taskbar and Start list
    Square44x44Logo.targetsize-*_altform-unplated.png   the same, without the accent plate
    Square150x150Logo.scale-100/200/400.png             the logo at 2/3 size, centred
    Wide310x150Logo.scale-100/200/400.png               the logo at 2/3 of the height, centred
    ../StoreListing/AppTileIcon-300x300.png             for Partner Center (not part of the package)

--background fills the tile images (Square150x150 and Wide310x150) with a
colour instead of leaving them transparent. Pair it with Build-MsixStorePackage,
which reads packaging/Assets by default.

From Deo's Framework 16 LED Matrix Manager (Deovandski/Deo-s-Framework16-LED-Matrix-Manager:
tools/make_store_assets.py), which drew its own icon; this one takes any picture.
"""
import argparse
import os
import sys

SCALES = (100, 200, 400)
TARGET_SIZES = (16, 24, 32, 48, 256)


def plan():
    """(file name, canvas width, canvas height, logo size) for every image, at scale 1 = 100."""
    out = []
    for scale in SCALES:
        f = scale / 100
        out.append((f"StoreLogo.scale-{scale}.png", round(50 * f), round(50 * f), round(50 * f)))
        out.append((f"Square44x44Logo.scale-{scale}.png", round(44 * f), round(44 * f), round(44 * f)))
        out.append((f"Square150x150Logo.scale-{scale}.png", round(150 * f), round(150 * f), round(100 * f)))
        out.append((f"Wide310x150Logo.scale-{scale}.png", round(310 * f), round(150 * f), round(100 * f)))
    for size in TARGET_SIZES:
        out.append((f"Square44x44Logo.targetsize-{size}_altform-unplated.png", size, size, size))
        out.append((f"Square44x44Logo.targetsize-{size}.png", size, size, size))
    return out


def parse_colour(text):
    t = text.lstrip("#")
    if len(t) not in (6, 8) or any(c not in "0123456789abcdefABCDEF" for c in t):
        raise argparse.ArgumentTypeError(f'"{text}" isn\'t a colour like #202028 or #202028ff')
    vals = [int(t[i:i + 2], 16) for i in range(0, len(t), 2)]
    return tuple(vals + [255] * (4 - len(vals)))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("source", help="Square source picture (PNG, ideally 512x512 or larger)")
    ap.add_argument("--out", default=os.path.join("packaging", "Assets"),
                    help=r"Folder for the logos. Default packaging/Assets (what Build-MsixStorePackage reads)")
    ap.add_argument("--listing", help="Folder for the Store listing tile. Default: StoreListing next to --out")
    ap.add_argument("--background", type=parse_colour,
                    help="Fill colour for Square150x150 and Wide310x150 tiles, like #202028. Default: transparent")
    ap.add_argument("--dry-run", action="store_true", help="List the files, write nothing")
    args = ap.parse_args()

    try:
        from PIL import Image
    except ImportError:
        sys.exit("Needs Pillow: python3 -m pip install pillow")

    with Image.open(args.source) as im:
        src = im.convert("RGBA")
    w, h = src.size
    if w != h:
        print(f"warning: {args.source} is {w}x{h}, not square; it is centred on a square canvas.", file=sys.stderr)
        side = max(w, h)
        canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        canvas.paste(src, ((side - w) // 2, (side - h) // 2))
        src = canvas
    if src.size[0] < 400:
        print(f"warning: the source is {src.size[0]} px; the largest logos (400 px) will be blurry. "
              "Use 512 px or more.", file=sys.stderr)

    listing = args.listing or os.path.join(os.path.dirname(os.path.normpath(args.out)) or ".", "StoreListing")
    jobs = [(os.path.join(args.out, n), cw, ch, s) for n, cw, ch, s in plan()]
    jobs.append((os.path.join(listing, "AppTileIcon-300x300.png"), 300, 300, 300))

    for path, cw, ch, size in jobs:
        if args.dry_run:
            print(f"would write {path} ({cw}x{ch})")
            continue
        is_tile = os.path.basename(path).startswith(("Square150x150Logo", "Wide310x150Logo"))
        fill = args.background if (is_tile and args.background) else (0, 0, 0, 0)
        img = Image.new("RGBA", (cw, ch), fill)
        logo = src.resize((size, size), Image.LANCZOS)
        img.alpha_composite(logo, ((cw - size) // 2, (ch - size) // 2))
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        img.save(path, optimize=True)
        print(f"wrote {path} ({cw}x{ch})")
    print(f"{len(jobs)} images {'would be written' if args.dry_run else 'written'}.")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
