#!/usr/bin/env python3
"""Takes the location (GPS) out of pictures, in place, without re-encoding them.

Usage:
    python3 Remove-PhotoGps.py photos --check       # change nothing: list them, exit 1 if there are any
    python3 Remove-PhotoGps.py photos               # a folder and its subfolders, or single files
    python3 Remove-PhotoGps.py --git                # every picture git has or would add, in this repository

It reads JPEG, PNG, WebP, HEIC/HEIF, AVIF, TIFF, DNG, GIF, JPEG XL, PSD and SVG,
in both places where a location is kept:

    EXIF    the GPS block's entries and the values they point to are zeroed, and its entry count is set to 0
    XMP     every GPS property is overwritten with spaces

The file keeps its size. The date taken, the orientation and everything else
stay. A picture with no location is left byte for byte alone.

What can't be stripped safely (compressed XMP, the video inside a motion photo)
is listed by name and exits 1: save that picture again without its location.
Videos, and places written as words (a city in a caption), aren't checked.

Ported from Vraki Atlas (Deovandski/vraki-atlas, tools/strip-gps.ts), which the
Deovandski repo template has too. The PowerShell Remove-PhotoGps reads JPEG EXIF
only. Needs Python 3.8 or newer, and nothing else.
"""
import argparse
import binascii
import os
import re
import subprocess
import sys
import zlib

PICTURE = re.compile(r"\.(jpe?g|jpe|jfif|png|apng|webp|hei[cf]|hif|avif|tiff?|dng|gif|jxl|psd|svg)$", re.I)
SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}  # bytes per EXIF value type
GPS_POINTER = 0x8825
PNG = b"\x89PNG\r\n\x1a\n"


class Result:
    """found: the picture held a location. stuck: why some of it is still there, or None."""

    def __init__(self, found=False, stuck=None):
        self.found, self.stuck = found, stuck

    def add(self, other):
        self.found = self.found or other.found
        self.stuck = self.stuck or other.stuck


# ------------------------------------------------------------------ EXIF

def strip_tiff(buf, at, end):
    """Strips the GPS block of the EXIF (TIFF) data starting at `at`, in place. Nothing past `end` is touched."""
    size = end - at
    order = "little" if buf[at] == 0x49 else "big"  # "II" or "MM"

    def u16(o):
        return int.from_bytes(buf[at + o:at + o + 2], order) if o + 2 <= size else 0

    def u32(o):
        return int.from_bytes(buf[at + o:at + o + 4], order) if o + 4 <= size else 0

    result, seen, ifd = Result(), set(), u32(4)
    while ifd >= 8 and ifd + 2 <= size and ifd not in seen and len(seen) < 16:
        seen.add(ifd)
        entries = u16(ifd)
        for i in range(entries):
            pointer = ifd + 2 + i * 12
            if u16(pointer) != GPS_POINTER or u16(pointer + 2) not in (4, 13):
                continue
            gps = u32(pointer + 8)
            count = u16(gps)
            # GPS tags are 0 to 31. Anything else is picture data that happens to look like EXIF.
            if not count or count > 64 or u16(gps + 2) > 31:
                continue
            result.found = True
            for j in range(count):
                e = gps + 2 + j * 12
                if e + 12 > size:
                    result.stuck = "its EXIF is cut short"
                    break
                length, value = SIZES.get(u16(e + 2), 1) * u32(e + 4), u32(e + 8)
                if length > 4 and (value + length > size or length > 4096):
                    result.stuck = "its EXIF is damaged"
                elif length > 4:
                    buf[at + value:at + value + length] = bytes(length)
                buf[at + e:at + e + 12] = bytes(12)
            buf[at + gps:at + gps + 2] = bytes(2)
        ifd = u32(ifd + 2 + entries * 12)
    return result


def strip_exif(buf):
    """Every EXIF block in the file, whatever the format: its header is the same everywhere, including inside the
    extra pictures a phone puts after the main one."""
    result = Result()
    for header in (b"II*\0", b"MM\0*"):
        at = buf.find(header)
        while at >= 0:
            # In a JPEG, the block ends where its segment does: FF E1, two bytes of length, "Exif\0\0", the header.
            jpeg = at >= 10 and buf[at - 10:at - 8] == b"\xff\xe1" and buf[at - 6:at] == b"Exif\0\0"
            end = min(len(buf), at - 8 + int.from_bytes(buf[at - 8:at - 6], "big")) if jpeg else len(buf)
            result.add(strip_tiff(buf, at, end))
            at = buf.find(header, at + 1)
    return result


# ------------------------------------------------------------------ XMP

XMP_GPS = [
    re.compile(rb"""\s[\w.-]+:GPS[A-Z]\w+\s*=\s*(?:"[^"]*"|'[^']*')"""),                         # exif:GPSLatitude="..."
    re.compile(rb"<([\w.-]+:GPS[A-Z]\w+)\b[^>]*?(?:/>|>[\s\S]{0,4000}?</\1\s*>)"),               # <exif:GPSLatitude>...
]
XMP_LEFT = re.compile(rb":GPS[A-Z][a-z]{3}")
OVERFLOW = b"http://ns.adobe.com/xmp/extension/\0"


def strip_xmp(buf):
    if b"G\0P\0S\0L\0a\0" in buf:
        return Result(True, "its XMP is UTF-16")
    if not XMP_LEFT.search(buf):
        return Result()
    # A JPEG's overflow XMP carries a checksum of itself, so it can't be edited in place.
    overflow = buf.find(OVERFLOW)
    if overflow >= 0 and XMP_LEFT.search(buf, overflow):
        return Result(True, "its XMP is split over several blocks")
    for pattern in XMP_GPS:
        for m in list(pattern.finditer(bytes(buf))):
            buf[m.start():m.end()] = b" " * (m.end() - m.start())
    return Result(True, "its XMP is written in a way this script does not know" if XMP_LEFT.search(buf) else None)


# ------------------------------------------------------------------ what can only be found, not stripped

def png_chunks(buf):
    """(type, start of the type, start of the data, end of the data) of each chunk."""
    i = 8
    while i + 12 <= len(buf):
        end = i + 8 + int.from_bytes(buf[i:i + 4], "big")
        if end + 4 > len(buf):
            return
        yield bytes(buf[i + 4:i + 8]), i + 4, i + 8, end
        i = end + 4


def inflate(data):
    """Unpacks a text chunk, and never more than 64 MB of it."""
    return zlib.decompressobj().decompress(bytes(data), 64 << 20)


def hidden_in_png(buf):
    """PNG text chunks can be compressed or hex: unpack a copy to look inside."""
    for kind, _, start, end in png_chunks(buf):
        if kind not in (b"tEXt", b"zTXt", b"iTXt"):
            continue
        name, _, body = bytes(buf[start:end]).partition(b"\0")
        try:
            if kind == b"zTXt":
                body = inflate(body[1:])
            elif kind == b"iTXt":
                compressed = body[:1] == b"\1"
                body = body[2:].split(b"\0", 2)[2]  # after the language and the translated keyword
                if compressed:
                    body = inflate(body)
            if name.startswith(b"Raw profile type"):  # ImageMagick: name, length, then hex
                digits = re.sub(rb"\s+", b"", re.sub(rb"^\s*\S+\s+\d+\s", b"", body))
                body = binascii.unhexlify(digits[:len(digits) // 2 * 2])
        except (zlib.error, IndexError, ValueError):
            continue  # not readable by any viewer either
        copy = bytearray(body)
        if strip_exif(copy).found or strip_xmp(copy).found:
            return True
    return False


VIDEO_PLACE = re.compile(rb"\xa9xyz[\s\S]{4}[+-]\d|location\.ISO6709[\s\S]{0,4000}?[+-]\d+\.\d+[+-]\d+\.\d+")


def hidden(buf):
    if buf[:8] == PNG and hidden_in_png(buf):
        return "its location is in a compressed or hex text block"
    if VIDEO_PLACE.search(buf):
        return "the video inside it (a motion photo) has a location"
    if b"JXL " in buf[:64] and re.search(rb"brob(?:Exif|xml )", buf[:1 << 20]):
        return "its details are compressed, so they cannot be read"
    return None


# ------------------------------------------------------------------ files

def strip(buf):
    """Strips the location from a picture held in a bytearray, in place."""
    if buf[:19] == b"version https://git":
        return Result(True, "only its Git LFS pointer is here: run `git lfs pull` first")
    before = bytes(buf)
    result = strip_exif(buf)
    result.add(strip_xmp(buf))
    if result.found and buf[:8] == PNG:  # each chunk ends with a checksum: write it again for the ones that changed
        for _, kind, _, end in png_chunks(buf):
            if buf[kind:end] != before[kind:end]:
                buf[end:end + 4] = zlib.crc32(buf[kind:end]).to_bytes(4, "big")
    why = hidden(buf)
    if why:
        result.add(Result(True, why))
    return result


def git_files():
    root = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, encoding="utf-8", errors="replace", check=True).stdout.strip()
    out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                         cwd=root, capture_output=True, check=True).stdout
    return [os.path.join(root, os.fsdecode(f)) for f in out.split(b"\0") if f]


def pictures(paths, recurse):
    for p in paths:
        if os.path.isdir(p):
            for d, dirs, files in os.walk(p):
                dirs[:] = sorted(x for x in dirs if x != ".git") if recurse else []
                yield from (os.path.join(d, f) for f in sorted(files))
        else:
            yield p


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="*", help="Folders (with their subfolders) or single pictures")
    ap.add_argument("--git", action="store_true",
                    help="Every picture git has or would add, in the repository you are in, instead of paths")
    ap.add_argument("--check", action="store_true", help="Change nothing; exit 1 when a picture has a location")
    ap.add_argument("--no-recurse", action="store_true", help="Only the folders themselves, not their subfolders")
    args = ap.parse_args()
    if bool(args.paths) == args.git:
        ap.error("name folders or pictures, or use --git")
    missing = [p for p in args.paths if not os.path.exists(p)]
    if missing:
        print(f"Not found: {', '.join(missing)}", file=sys.stderr)
        return 2
    try:
        listed = git_files() if args.git else pictures(args.paths, not args.no_recurse)
    except (OSError, subprocess.CalledProcessError):
        print("--git needs git, and has to be run inside a repository.", file=sys.stderr)
        return 2
    files = [f for f in dict.fromkeys(listed) if PICTURE.search(f) and os.path.isfile(f) and not os.path.islink(f)]

    found = stuck = 0
    here = os.getcwd() + os.sep
    for f in files:
        name = f[len(here):] if f.startswith(here) else f
        try:
            with open(f, "rb") as fh:
                buf = bytearray(fh.read())
            before = bytes(buf)
            result = strip(buf)
            if not result.found:
                continue
            found += 1
            if not args.check and buf != before:
                with open(f, "wb") as fh:
                    fh.write(buf)
        except OSError as e:  # locked or read-only: left as it was
            stuck += 1
            print(f"can't be opened or written ({e.strerror}): {name}", file=sys.stderr)
            continue
        if result.stuck:
            stuck += 1
            print(f"can't be stripped ({result.stuck}): {name}", file=sys.stderr)
        else:
            print(f"{'has a location' if args.check else 'location removed'}: {name}")

    if args.check and found:
        print(f"{found} of {len(files)} pictures carry a location. Run it again without --check.")
    elif stuck:
        print(f"{stuck} of {len(files)} pictures still need you: save them again without their location.")
    elif found:
        print(f"Removed the location from {found} of {len(files)} pictures.")
    else:
        print(f"{len(files)} pictures checked: none carries a location.")
    return 1 if stuck or (args.check and found) else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
