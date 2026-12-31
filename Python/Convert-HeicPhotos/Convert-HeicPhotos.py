#!/usr/bin/env python3
"""Finds iPhone HEIC photos in a folder by their bytes and converts them to real JPEGs.

Usage:
    python3 Convert-HeicPhotos.py content --dry-run      # list what it would convert
    python3 Convert-HeicPhotos.py content                # convert
    python3 Convert-HeicPhotos.py photos --quality 95 --delete-heic

iPhones save photos as HEIC, which many image tools and website builders can't
read, and a HEIC photo sometimes arrives with a .jpg name (AirDrop, some
upload paths). This looks at the first bytes of every .jpg, .jpeg, .png, .heic
and .heif file under the folder, so it finds HEIC whatever the name says:

- a HEIC file named .jpg, .jpeg or .png is converted in place, keeping its name;
- a .heic or .heif file gets a .jpg next to it (photo.heic -> photo.jpg). The
  original stays unless you pass --delete-heic. If the .jpg already exists, the
  file is skipped.

The JPEG keeps the photo's EXIF data (date taken, camera, and GPS if it has
it) and its color profile. Run Remove-PhotoGps afterwards if the photos go
somewhere public. Real JPEGs and PNGs are never touched.

Ported from the Deovandski site (Deovandski/Deovandski: scripts/convert-heic.mjs,
which runs before every build).
"""
import argparse
import os
import sys

HEIC_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"}
EXTS = {".jpg", ".jpeg", ".png", ".heic", ".heif"}


def is_heic(path):
    """True when the file is HEIC/HEIF, by its header: bytes 4-8 'ftyp', then a HEIC brand."""
    with open(path, "rb") as fh:
        head = fh.read(12)
    return len(head) == 12 and head[4:8] == b"ftyp" and head[8:12] in HEIC_BRANDS


def walk(root):
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x != ".git")
        for f in sorted(files):
            yield os.path.join(d, f)


def convert(src, target, quality):
    # Imported here so --help and --dry-run work without the libraries.
    from PIL import Image
    import pillow_heif

    pillow_heif.register_heif_opener()
    with Image.open(src) as im:
        extra = {}
        if im.info.get("exif"):
            extra["exif"] = im.info["exif"]
        if im.info.get("icc_profile"):
            extra["icc_profile"] = im.info["icc_profile"]
        rgb = im.convert("RGB")
        tmp = target + ".converting"
        rgb.save(tmp, "JPEG", quality=quality, optimize=True, **extra)
    os.replace(tmp, target)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder", nargs="?", default=".", help="Folder to search (with its subfolders). Default: the current folder")
    ap.add_argument("--quality", type=int, default=90, help="JPEG quality, 1-95. Default 90")
    ap.add_argument("--delete-heic", action="store_true", help="Delete a .heic/.heif file once its .jpg is written")
    ap.add_argument("--dry-run", action="store_true", help="Only list what would be converted")
    args = ap.parse_args()

    if not os.path.isdir(args.folder):
        sys.exit(f"Not a folder: {args.folder}")
    if not 1 <= args.quality <= 95:
        sys.exit("--quality must be between 1 and 95")

    converted = skipped = failed = 0
    for path in walk(args.folder):
        base, ext = os.path.splitext(path)
        ext = ext.lower()
        if ext not in EXTS:
            continue
        try:
            if not is_heic(path):
                continue
        except OSError as e:
            print(f"could not read {path}: {e}", file=sys.stderr)
            failed += 1
            continue
        in_place = ext in (".jpg", ".jpeg", ".png")
        target = path if in_place else base + ".jpg"
        if not in_place and os.path.exists(target):
            print(f"skip (already has a .jpg): {path}")
            skipped += 1
            continue
        if in_place and ext == ".png":
            note = " (stays named .png, but is now a JPEG: rename it to .jpg if a tool cares)"
        else:
            note = ""
        if args.dry_run:
            print(f"would convert: {path} -> {target}{note}")
            converted += 1
            continue
        try:
            convert(path, target, args.quality)
        except ImportError:
            sys.exit("Needs Pillow and pillow-heif: python3 -m pip install pillow pillow-heif")
        except Exception as e:  # a broken file shouldn't stop the rest
            print(f"failed: {path}: {e}", file=sys.stderr)
            failed += 1
            continue
        print(f"converted: {path} -> {target}{note}")
        converted += 1
        if args.delete_heic and not in_place:
            os.remove(path)
            print(f"deleted: {path}")

    verb = "would convert" if args.dry_run else "converted"
    print(f"{converted} HEIC photo(s) {verb}, {skipped} skipped, {failed} failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
