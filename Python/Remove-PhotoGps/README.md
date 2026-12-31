# Remove-PhotoGps

Takes the location (GPS coordinates) out of pictures, in place, without re-encoding them. Phones save where every photo was taken, and anyone who downloads the picture from a website or clones a repository can read it. This version reads JPEG, PNG, WebP, HEIC, AVIF, TIFF and more, in both places where a location is kept (EXIF and XMP), and can check a whole git repository before you push or in CI.

It comes from [Vraki Atlas](https://github.com/Deovandski/vraki-atlas) (`tools/strip-gps.ts`), which the [Deovandski repo template](https://github.com/Deovandski/Deovandski-repo-template) has too. On Windows without Python, the [PowerShell Remove-PhotoGps](../../PowerShell/Remove-PhotoGps/) does the EXIF of JPEG photos, with a double-click runner.

> [!IMPORTANT]
> **It changes your pictures in place.** Run it with `--check` first, and keep a copy of any photo whose location you want to keep. There's nothing to change in the script before you run it.

## What it does / what it touches

- **Files:** `.jpg`, `.jpeg`, `.jpe`, `.jfif`, `.png`, `.apng`, `.webp`, `.heic`, `.heif`, `.hif`, `.avif`, `.tif`, `.tiff`, `.dng`, `.gif`, `.jxl`, `.psd` and `.svg`.
- **EXIF:** zeroes the GPS block's entries and the values they point to.
- **XMP:** overwrites every GPS property with spaces.
- The file keeps its size, and the picture, its date, its orientation and everything else stay. A picture with no location isn't written at all.
- **What it can't strip safely is listed by name, with exit code 1:** compressed XMP, and the video inside a motion photo. Save that picture again without its location.
- **Not checked:** videos, and places written as words (a city in a caption).

It cleans the **current files only**. If the pictures are in a git repository, older versions in its history still have the location: use [Remove-GitHistoryFiles](../../PowerShell/Remove-GitHistoryFiles/) for that.

## Requirements

- Python 3.8 or newer. Nothing to install. `--git` needs git.
- Runs on Windows, macOS and Linux in [the repository's checks](../../.github/checks/), on small made-up files, at every change.

## Setup

None.

## How to run it

**Option A: look first, change nothing**

```bash
python3 Remove-PhotoGps.py photos --check
```

**Option B: take the locations out of a folder, its subfolders, or single files**

```bash
python3 Remove-PhotoGps.py photos
python3 Remove-PhotoGps.py photos/beach.jpg photos/pier.heic
```

**Option C: every picture of a git repository** (what git has or would add, not what it ignores)

```bash
python3 Remove-PhotoGps.py --git
```

**Option D: in GitHub Actions, so a photo with a location never gets merged**

```yaml
- run: python3 tools/Remove-PhotoGps.py --git --check
```

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `paths` | (this or `--git`) | Folders, with their subfolders, or single pictures |
| `--git` | off | Every picture git has or would add, in the repository you are in |
| `--check` | off | Change nothing, and exit 1 when a picture has a location |
| `--no-recurse` | off | Only the folders themselves, not their subfolders |

## Reading the results

- One line per picture: `location removed`, `has a location` (with `--check`), or `can't be stripped` with the reason. The last line has the total.
- Exit code 0 when nothing is left to do; 1 when `--check` found a location or a picture couldn't be stripped, read or written; 2 when a path doesn't exist or `--git` is used outside a repository.

## How to modify it

- **Which files:** `PICTURE` at the top.
- **EXIF:** `strip_tiff()` follows the pointer tag `GPS_POINTER`. To blank another EXIF block the same way, look for its pointer tag there. `SIZES` is the EXIF table of bytes per value; don't change it.
- It never re-encodes. To change the picture itself, use [Resize-Photos](../../PowerShell/Resize-Photos/) instead.
