# New-MsixLogos

Makes every logo image a Windows app package (MSIX) needs, at every scale and size, plus the 300x300 tile for the Microsoft Store listing, from one square picture. The names match what [Build-MsixStorePackage](../../PowerShell/Build-MsixStorePackage/) and its manifest template expect, so the two work together: make the logos once, then build the package.

It comes from Deo's Framework 16 LED Matrix Manager ([Deovandski/Deo-s-Framework16-LED-Matrix-Manager](https://github.com/Deovandski/Deo-s-Framework16-LED-Matrix-Manager), `tools/make_store_assets.py`), which drew its own icon in code. This one takes any picture.

> [!IMPORTANT]
> Use a square PNG of **512x512 or larger**, ideally with a transparent background. A smaller or non-square picture works, with a warning. The script **overwrites** files of the same names in the output folders.

## What it does / what it touches

Writes into `packaging/Assets` (or `--out`):

| Files | Size |
|---|---|
| `StoreLogo.scale-100/200/400.png` | 50, 100, 200 px |
| `Square44x44Logo.scale-100/200/400.png` | 44, 88, 176 px |
| `Square44x44Logo.targetsize-16/24/32/48/256.png` | taskbar and Start list |
| `Square44x44Logo.targetsize-*_altform-unplated.png` | the same, shown without the accent-colour plate |
| `Square150x150Logo.scale-100/200/400.png` | 150, 300, 600 px, the logo at 2/3 size, centred |
| `Wide310x150Logo.scale-100/200/400.png` | 310x150, 620x300, 1240x600, the logo at 2/3 of the height, centred |

and `StoreListing/AppTileIcon-300x300.png` next to that folder (or `--listing`), which you upload in Partner Center; it isn't part of the package. The source picture is only read.

## Requirements

- Python 3.8 or newer and [Pillow](https://pypi.org/project/pillow/): `python3 -m pip install pillow`.
- Runs on Windows, macOS and Linux in [the repository's checks](../../.github/checks/), on small made-up files, at every change. There, on Windows, Build-MsixStorePackage also packs its logos into a real `.msix`.

## Setup

None. Run it from your project's folder, so `packaging/Assets` lands where Build-MsixStorePackage looks.

## How to run it

**Option A: see the files it would write (safe)**

```bash
python3 New-MsixLogos.py art/logo.png --dry-run
```

**Option B: write them**

```bash
python3 New-MsixLogos.py art/logo.png
```

**Option C: coloured tiles and other folders**

```bash
python3 New-MsixLogos.py art/logo.png --background "#202028" --out src/App/packaging/Assets --listing store/listing
```

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `source` | (required) | The square source picture |
| `--out` | `packaging/Assets` | Folder for the package's logos |
| `--listing` | `StoreListing` next to `--out` | Folder for the Store listing tile |
| `--background` | transparent | Fill colour for the Square150x150 and Wide310x150 tiles, like `#202028` or `#202028ff` |
| `--dry-run` | off | List the files, write nothing |

## Reading the results

One line per file with its size, then the count. Exit code 0, or an error message when Pillow is missing, the picture can't be opened or the colour isn't valid.

## How to modify it

- **Which sizes:** `SCALES` and `TARGET_SIZES`, and `plan()`, which lists every file as (name, canvas width, canvas height, logo size) at 100%.
- **How big the logo sits in the tiles:** the `round(100 * f)` in the Square150x150 and Wide310x150 lines of `plan()`.
- **Which files get the background:** the `is_tile` test in `main()`.
