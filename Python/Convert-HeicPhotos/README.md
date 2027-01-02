# Convert-HeicPhotos

Finds iPhone HEIC photos in a folder and converts them to real JPEGs. Many image tools and site builders can't read HEIC, and an iPhone photo sometimes arrives as HEIC with a `.jpg` name (AirDrop and some uploads do that), so the script goes by each file's first bytes, not its name. A HEIC named `.jpg`, `.jpeg` or `.png` is converted in place and keeps its name; a `.heic` or `.heif` file gets a `.jpg` next to it.

It comes from the Deovandski site, where it runs before every build (`scripts/convert-heic.mjs` in [Deovandski/Deovandski](https://github.com/Deovandski/Deovandski)). That one was Node; this is the same logic in Python, with a dry run and options.

> [!IMPORTANT]
> Nothing to change in the script. Start with `--dry-run`. A HEIC with a `.jpg` name is **replaced** by the JPEG (that's the point: the name was already wrong), so keep a copy if you want the HEIC. The JPEG keeps the photo's EXIF data, **GPS included**: run [Remove-PhotoGps](../../PowerShell/Remove-PhotoGps/) afterwards if the photos go somewhere public.

> [!NOTE]
> **Not tried on photos straight from an iPhone yet.** Its tests use HEIC files made by pillow-heif. Try it on copies of a few of your photos first, and check that they look right and still have their date.

## What it does / what it touches

- Looks at every `.jpg`, `.jpeg`, `.png`, `.heic` and `.heif` file under the folder and its subfolders (skipping `.git`). A file is HEIC when bytes 4-8 read `ftyp` followed by a HEIC brand (`heic`, `heix`, `hevc`, `hevx`, `heim`, `heis`, `mif1`, `msf1`).
- **HEIC named `.jpg`/`.jpeg`/`.png`:** rewritten in place as a JPEG, same name. (A `.png` name stays `.png` but holds a JPEG; the script says so, so you can rename it.)
- **`.heic`/`.heif`:** writes `name.jpg` next to it and leaves the original, unless you pass `--delete-heic`. If `name.jpg` already exists, the file is skipped.
- Keeps EXIF (date taken, camera, GPS) and the colour profile. Quality 90 by default.
- Never touches real JPEGs or PNGs. Writes to a temporary `.converting` file first, so a failed conversion leaves the original as it was.

## Requirements

- Python 3.8 or newer.
- [Pillow](https://pypi.org/project/pillow/) and [pillow-heif](https://pypi.org/project/pillow-heif/): `python3 -m pip install pillow pillow-heif` (wheels for Windows, macOS and Linux). `--dry-run` works without them.
- Runs on Windows, macOS and Linux in [the repository's checks](../../.github/checks/), with HEIC files made by pillow-heif.

## Setup

Install the two libraries above. Nothing else.

## How to run it

**Option A: see what it would convert (safe, writes nothing)**

```bash
python3 Convert-HeicPhotos.py ~/Pictures/trip --dry-run
```

**Option B: convert**

```bash
python3 Convert-HeicPhotos.py ~/Pictures/trip
```

**Option C: convert and delete the `.heic` originals**

```bash
python3 Convert-HeicPhotos.py ~/Pictures/trip --delete-heic
```

**Option D: before a site build** (as the Deovandski site does in npm's `prebuild`)

```json
"scripts": { "prebuild": "python3 tools/Convert-HeicPhotos.py content" }
```

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `folder` | the current folder | Folder to search, with its subfolders |
| `--quality` | `90` | JPEG quality, 1 to 95 |
| `--delete-heic` | off | Delete each `.heic`/`.heif` once its `.jpg` is written |
| `--dry-run` | off | Only list what it would convert |

## Reading the results

- One line per file: `converted: <file> -> <jpg>`, `skip (already has a .jpg)` or `failed: <file>: <reason>`.
- A last line with the counts.
- Exit code 1 when any file failed; the others are still converted.

## How to modify it

- **Which brands count as HEIC:** `HEIC_BRANDS` at the top. AVIF (`avif`) is deliberately left out.
- **Which extensions it looks at:** `EXTS`.
- **What the JPEG keeps:** `convert()`, the `extra` dictionary (EXIF and ICC profile). To drop EXIF entirely, remove the `exif` line, but you lose the date taken too; Remove-PhotoGps removes only the location.

## Photos for a website or repo

Convert-HeicPhotos, then [Resize-Photos](../../PowerShell/Resize-Photos/), then [Remove-PhotoGps](../../PowerShell/Remove-PhotoGps/).
