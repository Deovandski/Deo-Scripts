# Remove-PhotoGps

Removes the location (GPS coordinates) from JPEG photos, in place, without re-encoding them. Phones save where every photo was taken, and anyone who downloads the photo from a website or clones a git repository can read it. This script blanks out only the GPS block in each photo's EXIF data, so the picture, its quality, the date taken and everything else stay exactly as they were. A `-Check` mode lists the photos that still have a location and changes nothing.

> [!IMPORTANT]
> **It changes your photos in place.** Run it with `-Check` first, and keep a copy of any photo whose location you want to keep (for your own albums, for example). There's nothing to change in the script before you run it.

## What it does

- Looks at every `.jpg` and `.jpeg` file in the folder you give it, and in its subfolders (`-NoRecurse` to stay in the top folder).
- For each photo with a GPS block, zeroes every GPS entry and the values it points to, and sets the block's entry count to 0. The file keeps the same size; only those bytes change.
- Photos without a location aren't written at all.
- Doesn't look at PNG, HEIC, WebP or video files, or at the second place some editors keep a location in a JPEG (XMP). `-Check` doesn't report those either. The [Python Remove-PhotoGps](../../Python/Remove-PhotoGps/) finds both kinds of location in all the common picture formats, and can check a whole git repository; use that one before you publish pictures, if you have Python.
- Reads each file into memory and closes it before writing, so Windows never refuses the write because the file is open.

It removes the location from the **current files only**. If the photos are in a git repository, older versions in its history still have it: use [Remove-GitHistoryFiles](../Remove-GitHistoryFiles/) for that.

## Requirements

- Windows PowerShell 5.1 (comes with Windows 10 and 11) or PowerShell 7
- No admin rights, no modules

## Files

| File | What it is |
|---|---|
| [`Remove-PhotoGps.ps1`](Remove-PhotoGps.ps1) | The script |
| [`Remove-PhotoGps_Runner.cmd`](Remove-PhotoGps_Runner.cmd) | Double-click launcher. You can also drag a folder onto it. |

## Setup (once)

Put both files in the same folder, anywhere. Nothing to configure.

## How to run it

### Option A: double-click the runner (easiest)

Double-click **`Remove-PhotoGps_Runner.cmd`** and type (or paste) the folder when it asks, or drag the folder onto the runner. To check first, run it from a command prompt:

```bat
Remove-PhotoGps_Runner.cmd "D:\Photos\Trip" -Check
Remove-PhotoGps_Runner.cmd "D:\Photos\Trip"
```

### Option B: run it from PowerShell

```powershell
Unblock-File .\Remove-PhotoGps.ps1
powershell -ExecutionPolicy Bypass -File .\Remove-PhotoGps.ps1 -Path 'D:\Photos\Trip' -Check   # safe: lists, changes nothing
powershell -ExecutionPolicy Bypass -File .\Remove-PhotoGps.ps1 -Path 'D:\Photos\Trip'          # removes the locations
```

In a build or a pre-commit check, `-Check` exits with code 1 when any photo still has a location.

### Parameters

| Parameter | What it does |
|---|---|
| `-Path <folder or file>` | The folder to clean (with its subfolders), or one `.jpg`. Asked for if left out. |
| `-Check` | Report only: list photos that still have a location and exit 1 if there are any. Nothing is written. |
| `-NoRecurse` | Only the folder itself, not its subfolders. |

## Reading the results

Each photo that had a location gets a line: `location removed: <file>` (or `has a location (GPS): <file>` with `-Check`). The last line gives the total.

| Exit code | Meaning |
|---|---|
| `0` | Done, or nothing to do |
| `1` | `-Check` found photos with a location |
| `2` | The path doesn't exist |
| `3` | Some files couldn't be read or written (listed in red, left as they were). Usually a read-only file or a file open in another program. |

To check a single photo by hand: right-click it, **Properties**, **Details**. The GPS section is gone.

## How to modify it

- **Which files:** the `Where-Object { $_.Extension -match '^\.jpe?g$' }` line in the *main* part.
- **What counts as GPS:** `Remove-TiffGps` follows the EXIF pointer tag `0x8825` (GPSInfo) from the first image directory. To blank other EXIF blocks the same way, look for their pointer tag in the same loop.
- **Type sizes:** `$TypeSizes` at the top is the EXIF table of bytes per value. Don't change it.
- It never re-encodes: if you add steps that change the picture itself, use [Resize-Photos](../Resize-Photos/) instead.

Ported from `scripts/strip-gps.mjs` in [Deovandski/Deovandski](https://github.com/Deovandski/Deovandski). It runs in Windows PowerShell 5.1 in [the repository's checks](../../.github/checks/) at every change, on made-up pictures, also through the runner.
