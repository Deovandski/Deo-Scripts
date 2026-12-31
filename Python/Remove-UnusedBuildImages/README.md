# Remove-UnusedBuildImages

Deletes the pictures in a built website's assets folder that nothing in the site uses. Site builders such as Astro copy the full-size original of every imported picture into the build (`dist/_astro/`), even when the pages only show resized copies. Phone photos of 5 to 11 MB each add up fast: on the Deovandski site they made the deploy 1.25 GB, past GitHub Pages' 1 GB limit. This reads every text file of the built site and deletes each picture in the assets folder whose name appears in none of them.

It comes from the Deovandski site ([#211](https://github.com/Deovandski/Deovandski/issues/211), `scripts/prune-originals.mjs`) and the Deovandski repo template (`tools/prune-originals.ts`), which run it after every `astro build`.

> [!IMPORTANT]
> Run it on the **build output** (`dist`, `_site`), never on your source folder. Start with `--dry-run`. The default assets folder is Astro's `_astro`; for another builder, pass `--assets` with its folder.

## What it does / what it touches

- Reads every `.html`, `.js`, `.mjs`, `.cjs`, `.css`, `.json`, `.md`, `.txt`, `.xml`, `.svg`, `.webmanifest` and `.map` file in the site.
- For each picture (`.jpg`, `.jpeg`, `.png`, `.gif`, `.webp`, `.avif`, `.heic`, `.heif`, `.tif`, `.tiff`, `.bmp`) in the assets folder, checks whether its path inside that folder, or its file name alone, appears in any of them: as is, URL-encoded, or with only spaces and such encoded. That covers `src`, `srcset`, `data-full` for a photo viewer, CSS backgrounds and scripts.
- Deletes the pictures that appear nowhere. With `--dry-run` it only lists them.
- Never touches anything outside the assets folder, and never any file that isn't a picture.
- A picture whose name is built at run time (for example `"photo-" + n + ".jpg"` in a script) looks unused: check the dry run if your site does that.

## Requirements

- Python 3.8 or newer. Nothing to install.
- Runs on Windows, macOS and Linux in [the repository's checks](../../.github/checks/), on small made-up files, at every change.

## Setup

None. To run it in every build, copy it into the repository (for example `tools/`).

## How to run it

**Option A: see what it would delete (safe)**

```bash
python3 Remove-UnusedBuildImages.py dist --dry-run
```

**Option B: delete them (Astro)**

```bash
python3 Remove-UnusedBuildImages.py dist
```

**Option C: another builder's assets folder, or the whole site**

```bash
python3 Remove-UnusedBuildImages.py _site --assets assets/img
python3 Remove-UnusedBuildImages.py _site --assets .
```

**Option D: in the build, right after the site builder** (`package.json`)

```json
"scripts": { "build": "astro build && python3 tools/Remove-UnusedBuildImages.py dist" }
```

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `site` | (required) | The built site folder |
| `--assets` | `_astro` | Folder inside the site whose pictures may be deleted; `.` for the whole site |
| `--dry-run` | off | List the unused pictures, delete nothing |

## Reading the results

- `unused: <file> (<size> MB)` for each picture (dry run only).
- A last line: how many pictures and MB it removed, and the site's size before and after.
- Exit code 2 when the site folder is missing or `--assets` points outside it; 0 otherwise.

## How to modify it

- **Which files count as pictures or as text:** `PICTURE` and `TEXT` at the top.
- **What counts as used:** `used()` inside `main()`. The Deovandski site's version speeds this up for sites with thousands of pages by indexing Astro's hashed file endings; this one searches the whole text per picture, which is fine up to a few hundred pages.
