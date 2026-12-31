# Get-GodotVerified

Downloads the Godot editor, and its export templates if you ask, and installs a file only when its SHA-512 matches a checksum you keep in your repository. A plain `curl` of a Godot release runs whatever the download returns. With this, a swapped, damaged or cut-off download stops the build and is deleted, and changing the Godot version becomes a change to one small file that you review like any other. It works on a build server and on your own Windows, macOS or Linux machine.

It comes from Sinoi the Fisherman's build ([#366](https://github.com/Deovandski/Sinoi-the-fisherman/pull/366)), where both GitHub Actions workflows use it.

> [!IMPORTANT]
> `godot.sha512` in this folder pins **Godot 4.7.2**. For another version, run `python3 Get-GodotVerified.py --pin <version>` (for example `--pin 4.7.3-stable`), then compare the new lines with the release's `SHA512-SUMS.txt` on [Godot's releases page](https://github.com/godotengine/godot/releases) before you commit them. `--pin` is the one moment the script trusts the network.

## What it does / what it touches

- Reads the checksum file. Its file names carry the Godot version, so that file is the one place the version is written.
- Downloads the editor for the machine it runs on from `github.com/godotengine/godot/releases`, hashes it, and compares. On a mismatch it deletes the download, installs nothing and exits 1.
- Unpacks the editor into `~/godot` under a fixed name: `godot` (Linux), `godot.exe` and `godot_console.exe` (Windows) or `Godot.app` (macOS). It replaces what was there.
- With `--templates`, does the same for the export templates and puts the kinds you named where Godot looks for them (for example `~/.local/share/godot/export_templates/4.7.2.stable/`).
- Keeps downloads in a temporary folder while it works and deletes them afterwards, unless you pass `--keep`. A kept download is hashed again before it is reused.
- It does not put Godot on your `PATH`.

## Requirements

- Python 3.8 or newer. Nothing to install.
- A connection to github.com.
- macOS: the system's `unzip` (it's there by default).
- Tested on Linux, Windows and macOS in GitHub Actions: on each, the editor it installed starts. Export templates were only tried on Linux.

## Files

| File | What it is |
|---|---|
| `Get-GodotVerified.py` | The script |
| `godot.sha512` | The checksum file, pinned to Godot 4.7.2 (editors for Linux, Windows and macOS, and the export templates) |

## Setup

1. Copy both files into your repository, for example into `tools/`. The script looks for `godot.sha512` next to itself (or pass `--sums`).
2. Pin your Godot version: `python3 tools/Get-GodotVerified.py --pin 4.7.2-stable`. Compare the lines with the release page, then commit the file.

## How to run it

**Option A: check the checksum file only (safe, no download)**

```bash
python3 Get-GodotVerified.py --check
```

**Option B: the editor for this machine**

```bash
python3 Get-GodotVerified.py
~/godot/godot --version
```

**Option C: the editor and export templates**

```bash
python3 Get-GodotVerified.py --templates web android
```

**Option D: in GitHub Actions, cached under a key made from the checksum file**

```yaml
- uses: actions/cache@v4
  id: godot-cache
  with:
    path: |
      ~/godot
      ~/.local/share/godot/export_templates
    key: godot-${{ hashFiles('tools/godot.sha512') }}-web
- if: steps.godot-cache.outputs.cache-hit != 'true'
  run: python3 tools/Get-GodotVerified.py --templates web
- run: ~/godot/godot --headless --path game --import
```

A new Godot version changes the checksum file, so it gets a new cache: only a checked download is ever cached.

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `--sums` | `godot.sha512` next to the script | The checksum file |
| `--dest` | `~/godot` | Where the editor goes |
| `--templates KIND ...` | none | Export templates to install too: `web`, `android`, `linux`, `windows`, `macos`, `ios`, or `all` |
| `--no-editor` | off | Only the export templates |
| `--cache` | the system's temporary folder, `godot-downloads` | Where downloads are kept while it works |
| `--keep` | off | Keep the downloads afterwards (the templates are about 1.2 GB) |
| `--version` | | Print the pinned version (`4.7.2-stable`) and stop |
| `--check` | | Check the checksum file is well formed and stop |
| `--pin VERSION` | | Write the checksum file for that release and stop |

## Reading the results

- One line per file: `downloading`, then `checksum OK`, or `already downloaded, checksum OK`.
- `CHECKSUM MISMATCH` prints the expected and the actual SHA-512. Nothing was installed. If you didn't change the version, treat the download as bad: try again later, and if it still differs, check the release page.
- Exit code 0 when Godot is ready; 1 for a mismatch, a file with no pinned checksum, a malformed checksum file or a failed download.
- `sha512sum --check godot.sha512` checks files you downloaded by hand against the same file.

## How to modify it

- **Which files `--pin` writes down:** `PIN_FILES` at the top (the standard editors and the templates). Add `mono_linux_x86_64.zip` and friends for the .NET build, and change `editor_asset()` to pick them.
- **Where things are installed:** `install_editor()` and `templates_dir()`.
- **Another download site:** `RELEASES`. Keep it `https`, and keep the check before the unpacking: `verified()` is the only function that hands back a file, and it never returns one that didn't match.
- The same script lives in Sinoi the Fisherman as `tools/get_godot.py`, and in TypeScript in Deovandski-repo-template as `tools/godot.ts`. A fix here goes there too.
