#!/usr/bin/env python3
"""Download the Godot editor (and export templates), checked against pinned SHA-512 checksums.

A plain `curl` of a Godot release trusts whatever the download returns. This
script only installs a file whose SHA-512 matches the one written down in a
checksum file kept in your repo (godot.sha512), so a swapped, corrupted or
cut-off download stops the build instead of running in it. The checksum file
is also the one place the Godot version is written: its file names carry it.

    python3 Get-GodotVerified.py                          # the editor for this machine, into ~/godot
    python3 Get-GodotVerified.py --templates web          # plus the web export templates
    python3 Get-GodotVerified.py --templates web android  # several kinds
    python3 Get-GodotVerified.py --templates all          # every export template
    python3 Get-GodotVerified.py --version                # print the pinned version (4.7.2-stable)
    python3 Get-GodotVerified.py --check                  # is godot.sha512 well formed? (no download)
    python3 Get-GodotVerified.py --pin 4.7.3-stable       # write godot.sha512 for another version

godot.sha512 is in the format of `sha512sum`, so `sha512sum --check godot.sha512`
works on files you downloaded yourself:

    # comments start with a hash sign
    <128 hex characters>  Godot_v4.7.2-stable_linux.x86_64.zip
    <128 hex characters>  Godot_v4.7.2-stable_export_templates.tpz

--pin reads the release's own SHA512-SUMS.txt from GitHub and writes the lines
for the editors (Linux, Windows, macOS) and the export templates. That is the
one moment something from the network is trusted, so look at the diff, compare
it with the release page, and commit it like any other change.

Needs Python 3.8 or newer and nothing else. On macOS it uses the system's
`unzip` to keep Godot.app intact.
"""
import argparse
import hashlib
import hmac
import os
import pathlib
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

RELEASES = "https://github.com/godotengine/godot/releases/download"
# What --pin writes down: the standard editors and the export templates.
PIN_FILES = ("linux.x86_64.zip", "linux.arm64.zip", "win64.exe.zip", "windows_arm64.exe.zip",
             "macos.universal.zip", "export_templates.tpz")
LINE = re.compile(r"^([0-9a-fA-F]{128}) [ *](\S+)$")
NAME = re.compile(r"^Godot_v(\d+(?:\.\d+)+-[A-Za-z0-9]+)_(.+)$")
VERSION = re.compile(r"^\d+(?:\.\d+)+-[A-Za-z0-9]+$")


def fail(message: str) -> "NoReturn":
    sys.exit(f"Get-GodotVerified: {message}")


def read_sums(path: pathlib.Path) -> tuple:
    """(version, {file name: sha512}) from a checksum file, or exit with what's wrong with it."""
    if not path.is_file():
        fail(f"no checksum file at {path}. Make one with --pin <version>, for example --pin 4.7.2-stable")
    sums, versions = {}, set()
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = LINE.match(line)
        if not m:
            fail(f"{path}:{n} isn't '<128 hex characters>  <file name>'")
        name = NAME.match(m.group(2))
        if not name:
            fail(f"{path}:{n}: '{m.group(2)}' isn't a Godot release file (Godot_v<version>_...)")
        if m.group(2) in sums:
            fail(f"{path}:{n}: '{m.group(2)}' is listed twice")
        sums[m.group(2)] = m.group(1).lower()
        versions.add(name.group(1))
    if not sums:
        fail(f"{path} lists no files")
    if len(versions) > 1:
        fail(f"{path} mixes Godot versions ({', '.join(sorted(versions))}); it pins one version")
    return versions.pop(), sums


def editor_asset() -> str:
    """The editor download for this machine, as the release names it."""
    system, machine = platform.system(), platform.machine().lower()
    arm = machine in ("arm64", "aarch64")
    if system == "Linux":
        return "linux.arm64.zip" if arm else "linux.x86_64.zip"
    if system == "Windows":
        return "windows_arm64.exe.zip" if arm else "win64.exe.zip"
    if system == "Darwin":
        return "macos.universal.zip"
    fail(f"no Godot editor download known for {system} {machine}")


def templates_dir(version: str) -> pathlib.Path:
    """Where Godot looks for export templates on this machine (4.7.2-stable -> 4.7.2.stable)."""
    folder = version.replace("-", ".")
    system = platform.system()
    if system == "Windows":
        base = pathlib.Path(os.environ.get("APPDATA") or pathlib.Path.home() / "AppData/Roaming") / "Godot"
    elif system == "Darwin":
        base = pathlib.Path.home() / "Library/Application Support/Godot"
    else:
        base = pathlib.Path(os.environ.get("XDG_DATA_HOME") or pathlib.Path.home() / ".local/share") / "godot"
    return base / "export_templates" / folder


def sha512_of(path: pathlib.Path) -> str:
    h = hashlib.sha512()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url: str, out: pathlib.Path) -> str:
    """Download url into out; returns its SHA-512. Three tries on a network error."""
    for attempt in (1, 2, 3):
        h = hashlib.sha512()
        try:
            with urllib.request.urlopen(url, timeout=60) as r, out.open("wb") as f:
                for chunk in iter(lambda: r.read(1 << 20), b""):
                    h.update(chunk)
                    f.write(chunk)
            return h.hexdigest()
        except (urllib.error.URLError, OSError) as e:
            if attempt == 3:
                fail(f"couldn't download {url}: {e}")
            print(f"  try {attempt} failed ({e}); trying again")
            time.sleep(3 * attempt)


def verified(name: str, version: str, sums: dict, cache: pathlib.Path) -> pathlib.Path:
    """The release file `name`, downloaded into cache and matching its pinned checksum. Never returns an unchecked file."""
    full = f"Godot_v{version}_{name}"
    want = sums.get(full)
    if not want:
        fail(f"no pinned checksum for {full}. Add its line from {RELEASES}/{version}/SHA512-SUMS.txt "
             f"(or run --pin {version}) and review the change")
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / full
    if path.is_file() and hmac.compare_digest(sha512_of(path), want):
        print(f"{full}: already downloaded, checksum OK")
        return path
    part = cache / (full + ".part")
    print(f"{full}: downloading")
    got = fetch(f"{RELEASES}/{version}/{full}", part)
    if not hmac.compare_digest(got, want):
        part.unlink()
        fail(f"CHECKSUM MISMATCH for {full}\n  expected {want}\n  got      {got}\n"
             "The download was deleted and nothing was installed. If you meant to change the Godot version, "
             "update the checksum file (--pin) in a reviewed change.")
    part.replace(path)
    print(f"{full}: checksum OK")
    return path


def install_editor(archive: pathlib.Path, dest: pathlib.Path) -> pathlib.Path:
    """Unpacks the editor into dest under a fixed name (godot, godot.exe or Godot.app); returns what to run."""
    dest.mkdir(parents=True, exist_ok=True)
    system = platform.system()
    if system == "Darwin":
        shutil.rmtree(dest / "Godot.app", ignore_errors=True)
        subprocess.run(["unzip", "-q", "-o", str(archive), "-d", str(dest)], check=True)
        return dest / "Godot.app/Contents/MacOS/Godot"
    with zipfile.ZipFile(archive) as z:
        files = [i for i in z.infolist() if not i.is_dir()]
        if system == "Windows":
            run = None
            for i in files:
                out = dest / ("godot_console.exe" if "console" in i.filename.lower() else "godot.exe")
                with z.open(i) as src, out.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                run = run if "console" in i.filename.lower() else out
            return run or dest / "godot.exe"
        if len(files) != 1:
            fail(f"expected one file in {archive.name}, found {len(files)}")
        out = dest / "godot"
        with z.open(files[0]) as src, out.open("wb") as dst:
            shutil.copyfileobj(src, dst)
        out.chmod(out.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        return out


def install_templates(archive: pathlib.Path, kinds: list, version: str) -> pathlib.Path:
    """Unpacks templates/<kind>_* (or everything for "all") and version.txt where Godot looks for them."""
    out = templates_dir(version)
    out.mkdir(parents=True, exist_ok=True)
    everything = "all" in kinds
    count = 0
    with zipfile.ZipFile(archive) as z:
        for i in z.infolist():
            name = pathlib.PurePosixPath(i.filename).name
            if i.is_dir() or not i.filename.startswith("templates/") or not name:
                continue
            if not (everything or name == "version.txt" or any(name.startswith(k + "_") for k in kinds)):
                continue
            with z.open(i) as src, (out / name).open("wb") as dst:
                shutil.copyfileobj(src, dst)
            count += 1
    for k in kinds:
        if k != "all" and not any(out.glob(k + "_*")):
            fail(f"{archive.name} has no '{k}_*' templates (kinds are the start of the file names: web, android, linux, windows, macos, ios)")
    print(f"export templates: {count} files in {out}")
    return out


def pin(version: str, path: pathlib.Path) -> None:
    """Writes the checksum file for `version` from the release's own SHA512-SUMS.txt."""
    if not VERSION.match(version):
        fail(f"'{version}' isn't a release name like 4.7.2-stable")
    url = f"{RELEASES}/{version}/SHA512-SUMS.txt"
    with tempfile.TemporaryDirectory() as tmp:
        listing = pathlib.Path(tmp) / "SHA512-SUMS.txt"
        fetch(url, listing)
        lines = {}
        for line in listing.read_text(encoding="utf-8").splitlines():
            m = LINE.match(line.strip())
            if m:
                lines[m.group(2)] = m.group(1).lower()
    wanted = [f"Godot_v{version}_{name}" for name in PIN_FILES]
    found = [name for name in wanted if name in lines]
    if not found:
        fail(f"{url} lists none of the files this script uses")
    text = [f"# Godot {version}: SHA-512 of the release files this project downloads.",
            f"# From {url}",
            "# The Godot version is set here and nowhere else. To change it, run the download script with",
            "# --pin <version>, compare the lines with the release page, and commit the change.",
            "# Check files by hand with: sha512sum --check godot.sha512"]
    text += [f"{lines[name]}  {name}" for name in found]
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(text) + "\n")
    print(f"wrote {path}: {len(found)} files for Godot {version}. Review the diff before committing.")


def main() -> None:
    here = pathlib.Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description="Download Godot, checked against pinned SHA-512 checksums.")
    ap.add_argument("--sums", type=pathlib.Path, default=here / "godot.sha512", help="the checksum file (default: godot.sha512 next to this script)")
    ap.add_argument("--dest", type=pathlib.Path, default=pathlib.Path.home() / "godot", help="where the editor goes (default: ~/godot)")
    ap.add_argument("--templates", nargs="+", default=[], metavar="KIND", help="export templates to install too: web, android, linux, windows, macos, ios, or all")
    ap.add_argument("--no-editor", action="store_true", help="only the export templates")
    ap.add_argument("--cache", type=pathlib.Path, default=pathlib.Path(tempfile.gettempdir()) / "godot-downloads", help="where downloads are kept between runs")
    ap.add_argument("--keep", action="store_true", help="keep the downloaded archives in --cache afterwards")
    ap.add_argument("--version", action="store_true", help="print the pinned Godot version and stop")
    ap.add_argument("--check", action="store_true", help="check the checksum file is well formed and stop (no download)")
    ap.add_argument("--pin", metavar="VERSION", help="write the checksum file for this release (for example 4.7.3-stable) and stop")
    args = ap.parse_args()

    if args.pin:
        pin(args.pin, args.sums)
        return
    version, sums = read_sums(args.sums)
    if args.version:
        print(version)
        return
    if args.check:
        print(f"{args.sums}: Godot {version}, {len(sums)} files pinned")
        return

    used = []
    if not args.no_editor:
        archive = verified(editor_asset(), version, sums, args.cache)
        used.append(archive)
        run = install_editor(archive, args.dest)
        print(f"editor: {run}")
    if args.templates:
        archive = verified("export_templates.tpz", version, sums, args.cache)
        used.append(archive)
        install_templates(archive, args.templates, version)
    if not args.keep:
        for archive in used:
            archive.unlink(missing_ok=True)
    print(f"Godot {version} is ready.")


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    main()
