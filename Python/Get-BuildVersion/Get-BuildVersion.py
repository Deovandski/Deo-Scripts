#!/usr/bin/env python3
"""Works out a build's version: MAJOR.MINOR from a file in the repo, PATCH counted from the merges since it last changed.

Usage:
    python3 Get-BuildVersion.py --file game/project.godot             # prints e.g. 0.2.41
    python3 Get-BuildVersion.py --file VERSION --preset plain         # a file holding just "1.4"
    python3 Get-BuildVersion.py --file game/project.godot --check     # CI: the file holds only MAJOR.MINOR
    python3 Get-BuildVersion.py --file game/project.godot --stamp \\
        --godot-presets game/export_presets.cfg                      # CI, before a build (don't commit it)
    python3 Get-BuildVersion.py --file src/App/App.csproj --preset csproj --code   # an always-growing number

People set MAJOR.MINOR by hand in a pull request, like any other change. PATCH
is never written in the repo: it is the number of commits on the main line
(first-parent, so one per merged pull request) since the commit that last
changed the version line. Every merge gets the next number by itself, two pull
requests never fight over it, and no bot has to push a commit.

In a GitHub Actions pull_request build the version gets "-pr" after it
(0.2.42-pr). The checkout needs the history: actions/checkout with
fetch-depth: 0. Without git (or with a shallow clone) PATCH falls back to 0.

--code prints MAJOR x 1,000,000 + MINOR x 10,000 + PATCH, which always grows:
Android's versionCode, or any store that wants a single number.

Ported from Sinoi the Fisherman (Deovandski/Sinoi-the-fisherman: tools/version.py, issue #97).
"""
import argparse
import os
import re
import subprocess
import sys

PRESETS = {
    "godot": r'^config/version="([^"]*)"',
    "csproj": r"<Version(?:Prefix)?>([^<]*)</Version(?:Prefix)?>",
    "pyproject": r'^version\s*=\s*"([^"]*)"',
    "plain": r"^\s*(\S+)\s*$",
}


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, encoding="utf-8", errors="replace", check=True).stdout.strip()


def read_base(path, pattern):
    with open(path, encoding="utf-8") as fh:
        m = pattern.search(fh.read())
    return m.group(1) if m else ""


def base_at(repo, commit, rel, pattern):
    """MAJOR.MINOR in the file at a commit, or None when the file isn't there."""
    try:
        m = pattern.search(git(repo, "show", f"{commit}:{rel}"))
    except subprocess.CalledProcessError:
        return None
    return m.group(1) if m else ""


def count_patch(repo, path, pattern):
    """Main-line commits since the one that last changed MAJOR.MINOR."""
    try:
        if git(repo, "rev-parse", "--is-shallow-repository") == "true":
            print("warning: shallow clone, so the patch number can't be counted (use fetch-depth: 0)", file=sys.stderr)
            return 0
        top = git(repo, "rev-parse", "--show-toplevel")
        rel = os.path.relpath(os.path.realpath(path), os.path.realpath(top)).replace(os.sep, "/")
        # Main-line commits that touched the file, newest first; the first whose version differs from its parent's.
        for commit in git(top, "log", "--first-parent", "--format=%H", "HEAD", "--", rel).split():
            if base_at(top, commit, rel, pattern) != base_at(top, commit + "^", rel, pattern):
                return int(git(top, "rev-list", "--count", "--first-parent", f"{commit}..HEAD"))
        return 0
    except (subprocess.CalledProcessError, FileNotFoundError, ValueError):
        return 0


def version_code(version):
    nums = [int(n) for n in re.findall(r"\d+", version)[:3]] + [0, 0, 0]
    return nums[0] * 1_000_000 + nums[1] * 10_000 + min(nums[2], 9_999)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--file", required=True, help="The file that holds MAJOR.MINOR")
    ap.add_argument("--preset", choices=sorted(PRESETS), default="godot",
                    help="How to find the version in the file. Default godot (config/version=\"0.2\")")
    ap.add_argument("--pattern", help="Your own regular expression instead of a preset; group 1 is the version")
    ap.add_argument("--repo", default=".", help="The git repository. Default: the current folder")
    ap.add_argument("--check", action="store_true", help="Exit 1 unless the file holds exactly MAJOR.MINOR")
    ap.add_argument("--stamp", action="store_true", help="Write the full version into the file (for a build; don't commit it)")
    ap.add_argument("--godot-presets", help="With --stamp: also set version/name and version/code in this export_presets.cfg")
    ap.add_argument("--code", action="store_true", help="Print the always-growing version code instead")
    args = ap.parse_args()

    pattern_text = args.pattern or PRESETS[args.preset]
    pattern = re.compile(pattern_text, re.M)
    if pattern.groups < 1:
        sys.exit("--pattern needs a group around the version, like version=\"([^\"]*)\"")
    if not os.path.isfile(args.file):
        sys.exit(f"No such file: {args.file}")

    base = read_base(args.file, pattern)
    if args.check:
        if not re.fullmatch(r"\d+\.\d+", base):
            print(f'{args.file}: the version must be "MAJOR.MINOR" (like "0.2"), not "{base}". '
                  "The build adds the patch number by itself.")
            return 1
        print(f"version: {base} (patch added by the build)")
        return 0
    if not re.fullmatch(r"\d+\.\d+", base):
        sys.exit(f'{args.file}: expected "MAJOR.MINOR" (like "0.2"), found "{base}"')

    version = f"{base}.{count_patch(args.repo, args.file, pattern)}"
    if os.environ.get("GITHUB_EVENT_NAME") == "pull_request":
        version += "-pr"

    if args.stamp:
        with open(args.file, encoding="utf-8") as fh:
            text = fh.read()
        m = pattern.search(text)
        text = text[: m.start(1)] + version + text[m.end(1):]
        with open(args.file, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        if args.godot_presets:
            with open(args.godot_presets, encoding="utf-8") as fh:
                presets = fh.read()
            presets = re.sub(r'^version/name="[^"]*"', f'version/name="{version}"', presets, flags=re.M)
            presets = re.sub(r"^version/code=\d+", f"version/code={version_code(version)}", presets, flags=re.M)
            with open(args.godot_presets, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(presets)
        print(f"stamped {version} (version code {version_code(version)})")
        return 0

    print(version_code(version) if args.code else version)
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
