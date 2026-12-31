# Resize-Photos

Shrinks JPEG and PNG pictures so their long side is at most 2400 px (or any size you choose), in place or into another folder. Photos from a phone or camera are often 4000 to 8000 px and several MB each, far more than a website or a git repository needs. Each picture is turned upright, resized with high-quality filtering, and saved in its own format, keeping the date taken and dropping the location (GPS). A `-Check` mode lists what's too big and changes nothing.

> [!IMPORTANT]
> **Without `-OutDir`, it replaces your pictures in place, and resizing can't be undone.** Run it with `-Check` first, and use `-OutDir` (or make a copy) when the full-size originals matter to you. There's nothing to change in the script before you run it; the defaults are `-MaxSize 2400` and `-Quality 88`.

## What it does

For every `.jpg`, `.jpeg` and `.png` in the folder and its subfolders whose long side is over `-MaxSize`:

- **Turns it upright** first, if its EXIF says the camera was held sideways, so it never ends up rotated.
- **Resizes** it with high-quality bicubic filtering so its long side is exactly `-MaxSize`.
- **Saves** a JPEG as JPEG at `-Quality`, and a PNG as PNG (lossless, transparency kept).
- **Copies the EXIF** (date taken, camera, colour profile) with the orientation reset to upright and the pixel size updated. The GPS location and the old embedded thumbnail are left out; `-KeepGps` keeps the location.
- **Keeps the result only if it's smaller** than the original. Otherwise the picture is left alone.

Pictures already within `-MaxSize` are not touched (with `-OutDir`, they're not copied either). To remove the location from those, run [Remove-PhotoGps](../Remove-PhotoGps/) on the same folder. WebP, HEIC, GIF and TIFF files are skipped.

Each file is read into memory and closed before anything is written, so Windows never refuses the write because the file is still open.

If the pictures are in a git repository, the full-size versions stay in its history: [Remove-GitHistoryFiles](../Remove-GitHistoryFiles/) removes them once the resized copies are committed and pushed.

## Requirements

- Windows PowerShell 5.1 (comes with Windows 10 and 11) or PowerShell 7 on Windows
- Uses System.Drawing (GDI+), part of Windows: nothing to install. It doesn't work on macOS or Linux.
- No admin rights

## Files

| File | What it is |
|---|---|
| [`Resize-Photos.ps1`](Resize-Photos.ps1) | The script |
| [`Resize-Photos_Runner.cmd`](Resize-Photos_Runner.cmd) | Double-click launcher. You can also drag a folder onto it. |

## Setup (once)

Put both files in the same folder, anywhere. If you always want a different size or quality, change the defaults in the `param()` block (see *How to modify it*).

## How to run it

### Option A: double-click the runner (easiest)

Double-click **`Resize-Photos_Runner.cmd`** and give it the folder when it asks, or drag the folder onto the runner. This resizes **in place**. To check first, or to write copies instead, run it from a command prompt:

```bat
Resize-Photos_Runner.cmd "D:\Photos\Trip" -Check
Resize-Photos_Runner.cmd "D:\Photos\Trip" -OutDir "D:\Photos\Trip-web"
```

### Option B: run it from PowerShell

```powershell
Unblock-File .\Resize-Photos.ps1
powershell -ExecutionPolicy Bypass -File .\Resize-Photos.ps1 -Path 'D:\Photos\Trip' -Check                        # safe: lists, changes nothing
powershell -ExecutionPolicy Bypass -File .\Resize-Photos.ps1 -Path 'D:\Photos\Trip' -OutDir 'D:\Photos\Trip-web'  # copies
powershell -ExecutionPolicy Bypass -File .\Resize-Photos.ps1 -Path 'C:\Code\my-site\content'                      # in place
```

### Parameters

| Parameter | What it does |
|---|---|
| `-Path <folder or file>` | The folder to resize (with its subfolders), or one picture. Asked for if left out. |
| `-MaxSize <px>` | The longest side allowed. Default `2400`. |
| `-Quality <1-100>` | JPEG quality. Default `88`, which looks the same as the original on a screen. PNGs are always lossless. |
| `-OutDir <folder>` | Write the resized copies here, in the same subfolders, and leave the originals alone. |
| `-KeepGps` | Keep the location in resized JPEGs (dropped by default). |
| `-Check` | Report only: list pictures over `-MaxSize` and exit 1 if there are any. |
| `-NoRecurse` | Only the folder itself, not its subfolders. |

## Reading the results

One line per resized picture with its size before and after, then a total. With `-Check`, one line per picture that's too big, with its pixel size.

| Exit code | Meaning |
|---|---|
| `0` | Done, or nothing to do |
| `1` | `-Check` found pictures over `-MaxSize` |
| `2` | Bad path, or `-OutDir` is the same folder as `-Path` |
| `3` | Some pictures failed (listed in red, left as they were), for example a damaged file or one open in another program |

`not smaller, left as it was` means the picture was already well compressed (common for PNG screenshots and drawings): resizing it would have made the file bigger.

## How to modify it

- **Defaults:** `$MaxSize` and `$Quality` in the `param()` block.
- **Which files:** the `'^\.(jpe?g|png)$'` filter in the *main* part. Only formats GDI+ can both read and write belong there (BMP and TIFF work; WebP and HEIC don't).
- **What's copied from the EXIF:** `Test-SkipProperty`. GPS entries are ids `0x0000` to `0x001F` plus the pointer `0x8825`; thumbnails are `0x5000` to `0x5FFF`.
- **Resize quality:** the `$g.*Mode` lines in `Convert-Picture`. `HighQualityBicubic` is the best GDI+ has; for an even sharper result, a tool like ImageMagick or sharp (Lanczos) is the next step.
- **Always write, even when bigger:** remove the `if ($new.Length -ge $bytes.Length)` block.

Ported from `scripts/photos-resize.mjs` in [Deovandski/Deovandski](https://github.com/Deovandski/Deovandski) (which uses Node and sharp; this version needs nothing installed). It runs in Windows PowerShell 5.1 in [the repository's checks](../../.github/checks/) at every change, on made-up pictures.
