#!/usr/bin/env python3
"""Gathers data from other repositories into one folder at build time, never commits it, and notes which commits it came from.

Usage (run it in the repository that needs the data, before the build):
    python3 Import-RepoData.py import-data.json                          # the newest commits on GitHub
    python3 Import-RepoData.py import-data.json --local lore=../lore     # a clone on this computer, as it is right now
    python3 Import-RepoData.py import-data.json --list                   # what is in the folder now, and from which commits

One fact has one home. This repository never keeps a second copy: a town that
moves in the other repository is in this one at its next build. A config file
(see example-import-data.json) says which files to take, which fields to keep,
and which files the build can do without.

Files are only ever copied. Nothing from the other repositories is run. The
folder is put together beside the old one and swapped in at the end, so a
failed run leaves what was there. It has to be in .gitignore.

Needs Python 3.8 or newer and git.

Ported from The Lenders of Vraki (tools/world.ts), which gathers its map, towns,
people and prices from #HusbandOutWorld and Vraki Atlas this way. When the data
should be reviewed before it counts, use Sync-RepoData instead: it keeps a
checked copy and opens a pull request.
"""
import argparse
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

INDEX = "index.json"       # written into the folder: where everything came from. A folder without it is never replaced


class Broken(Exception):
    """Something isn't right, in words for a person."""


def git(*words):
    run = subprocess.run(["git", *words], capture_output=True, env={**os.environ, "GIT_LFS_SKIP_SMUDGE": "1"})
    if run.returncode:
        raise Broken(f"git {' '.join(words[:3])} failed: {run.stderr.decode('utf-8', 'replace').strip()}")
    return run.stdout.decode("utf-8", "replace").strip()


def wipe(folder):
    """Deletes a temporary clone. Git's own files are read-only, which Windows wouldn't delete."""
    if os.name == "nt":
        for d, _, names in os.walk(folder):
            for n in names:
                os.chmod(os.path.join(d, n), 0o666)
    shutil.rmtree(folder, ignore_errors=True)


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            config = json.load(f)
    except (OSError, ValueError) as e:
        raise Broken(f"{path}: {e}")
    wrong = []

    def inside(p):
        return bool(p) and not p.startswith("/") and "\\" not in p and ":" not in p and not {"..", ""} & set(p.rstrip("/").split("/"))
    if not inside(config.get("folder", "")) or config["folder"].rstrip("/") == ".":
        wrong.append('"folder": where the data goes, inside this repository, such as "game/world"')
    if not config.get("sources") or any("repo" not in s for s in config["sources"].values()):
        wrong.append('"sources": {"name": {"repo": "owner/name"}}')
    if not config.get("files"):
        wrong.append('"files": at least one')
    for f in config.get("files", []):
        where = f"{f.get('from')} to {f.get('to')}"
        if f.get("source") not in config.get("sources", {}):
            wrong.append(f"{where}: its source is one of the names under sources")
        if not inside(f.get("from", "")) or not inside(f.get("to", "")):
            wrong.append(f"{where}: both are paths inside their folders, with /")
    if wrong:
        raise Broken(f"{path} isn't whole:\n  " + "\n  ".join(wrong))
    return config


class Source:
    """One of the other repositories: a clone on this computer, or a small clone of the newest commit with only the wanted
    files. One clone and not a download per file: a hundred downloads in a row make GitHub answer "429 Too Many Requests"."""

    def __init__(self, name, about, wanted, local):
        self.name, self.repo, self.temp = name, about["repo"], None
        if local:
            if not os.path.isdir(local):
                raise Broken(f"{name}: {local} isn't a folder")
            self.dir = local
        else:
            self.dir = self.temp = tempfile.mkdtemp(prefix=f"import-{name}-")
            url = f"https://github.com/{self.repo}" if re.fullmatch(r"[\w.-]+/[\w.-]+", self.repo) else self.repo
            ref = ["--branch", about["ref"]] if about.get("ref") else []
            try:
                git("clone", "--quiet", "--depth", "1", "--filter=blob:none", "--no-checkout", *ref, "--", url, self.dir)
                git("-C", self.dir, "sparse-checkout", "set", "--no-cone", *(f"/{w}" for w in wanted))
                git("-C", self.dir, "checkout", "--quiet")
            except Broken:
                self.done()
                raise
        self.commit = git("-C", self.dir, "rev-parse", "HEAD")
        # A clone on this computer can have work in it that isn't in any commit: the index says so.
        self.edited = bool(local) and bool(git("-C", self.dir, "status", "--porcelain", "--", *wanted))

    def path(self, p):
        full = os.path.join(self.dir, *p.split("/"))
        if os.path.realpath(full) != os.path.join(os.path.realpath(self.dir), *p.split("/")):
            raise Broken(f"{self.name}: {p} is a link, or inside one")
        return full

    def done(self):
        if self.temp:
            wipe(self.temp)


def keep(value, fields):
    """Only the fields the build reads. {"towns": ["id", "x"]} keeps the list `towns`, and two fields of each line in it;
    {"scale": {"km_per_px": true}} goes a level down; true keeps something whole."""
    if fields is True:
        return value
    if isinstance(value, list):
        return [keep(v, fields) for v in value]
    if not isinstance(value, dict):
        return value
    if isinstance(fields, list):
        return {k: value[k] for k in fields if k in value}
    return {k: keep(value[k], f) for k, f in fields.items() if k in value}


def missing(value, fields, at=""):
    """Fields the config asks for that the file doesn't have at its top: a renamed field shouldn't vanish quietly."""
    if fields is True or not isinstance(value, dict):
        return []
    return [f"{at}{k}" for k in fields if k not in value] + [
        m for k, f in (fields.items() if isinstance(fields, dict) else []) for m in missing(value.get(k), f, f"{at}{k}.")]


def take(source, f, out):
    """Copies one line of the config's files. Returns how many files that was."""
    start, to = f["from"].rstrip("/"), os.path.join(out, *f["to"].rstrip("/").split("/"))
    full = source.path(start)
    if os.path.isdir(full):
        only, found = f.get("only", ["*"]), []
        for d, _, names in os.walk(full):
            for n in names:
                p = os.path.relpath(os.path.join(d, n), full).replace(os.sep, "/")
                if any(fnmatch.fnmatchcase(p, o) for o in only):
                    found.append((source.path(f"{start}/{p}"), os.path.join(to, *p.split("/")), f"{start}/{p}"))
    else:
        found = [(full, to, start)] if os.path.isfile(full) else []
    if not found:
        raise FileNotFoundError(start)
    for here, there, name in sorted(found):
        with open(here, "rb") as fh:
            data = fh.read()
        if data.startswith(b"version https://git-lfs"):
            raise Broken(f"{source.name}: {name} is only a Git LFS pointer, not the file")
        if name.lower().endswith(".json"):
            try:
                value = json.loads(data.decode("utf-8-sig"))
            except ValueError as e:
                raise Broken(f"{source.name}: {name} isn't JSON: {e}")
            if "format" in f and (value.get("format") if isinstance(value, dict) else None) != f["format"]:
                raise Broken(f"{source.name}: {name} isn't format {f['format']}, the one this repository reads")
            if "keep" in f:
                gone = missing(value, f["keep"])
                if gone:
                    raise Broken(f"{source.name}: {name} has no {', '.join(gone)}")
                data = (json.dumps(keep(value, f["keep"]), ensure_ascii=False, separators=(",", ":")) + "\n").encode()
        if os.path.exists(there) or there == os.path.join(out, INDEX):
            raise Broken(f"two files want to be {os.path.relpath(there, out)}")
        os.makedirs(os.path.dirname(there), exist_ok=True)
        with open(there, "wb") as fh:
            fh.write(data)
    return len(found)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("config", help="The config file, such as import-data.json")
    ap.add_argument("--local", action="append", default=[], metavar="NAME=FOLDER",
                    help="Take a source from a clone on this computer, as it is right now (repeat for more)")
    ap.add_argument("--list", action="store_true", help="Only say what is in the folder now")
    args = ap.parse_args()
    sources, new = {}, None
    try:
        config = load(args.config)
        root = git("-C", os.path.dirname(os.path.realpath(args.config)), "rev-parse", "--show-toplevel")
        out = os.path.join(root, *config["folder"].rstrip("/").split("/"))
        if args.list:
            if not os.path.exists(os.path.join(out, INDEX)):
                raise Broken(f"nothing was gathered into {config['folder']} yet")
            with open(os.path.join(out, INDEX), encoding="utf-8") as fh:
                print(fh.read().strip())
            return 0
        local = dict(x.split("=", 1) if "=" in x else (x, "") for x in args.local)
        unknown = set(local) - set(config["sources"])
        if unknown:
            raise Broken(f"--local: no source is called {', '.join(sorted(unknown))}")

        # Never committed, and never somebody's own folder.
        ignored = subprocess.run(["git", "-C", root, "check-ignore", "-q", os.path.join(out, INDEX)]).returncode == 0
        if not ignored:
            raise Broken(f"{config['folder']}/ isn't ignored by git. Add this line to .gitignore first:\n  /{config['folder'].rstrip('/')}/")
        if os.path.lexists(out) and (not os.path.isdir(out) or (os.listdir(out) and not os.path.exists(os.path.join(out, INDEX)))):
            raise Broken(f"{config['folder']} has something in it that this script didn't put there, so it is left alone. "
                         "Move it, or give the data a folder of its own")

        os.makedirs(os.path.dirname(out), exist_ok=True)
        new = tempfile.mkdtemp(prefix=f".{os.path.basename(out)}-", dir=os.path.dirname(out))
        os.chmod(new, 0o755)
        for name, about in config["sources"].items():
            wanted = [f["from"] for f in config["files"] if f["source"] == name]
            if wanted:
                sources[name] = Source(name, about, wanted, local.get(name))
        count, without = 0, []
        for f in config["files"]:
            try:
                count += take(sources[f["source"]], f, new)
            except FileNotFoundError as e:
                if "without" not in f:
                    raise Broken(f"{f['source']}: there is no {e}")
                without.append(f["to"])
                print(f"::warning::{f['source']} has no {e}: {f['without']}" if os.environ.get("GITHUB_ACTIONS")
                      else f"(!) {f['source']} has no {e}: {f['without']}")
        index = {"_about": "Written by Import-RepoData.py: where everything in this folder came from. Don't edit anything here.",
                 "sources": {n: {"repo": s.repo, "commit": s.commit, **({"edited": True} if s.edited else {})} for n, s in sources.items()},
                 "without": without}
        with open(os.path.join(new, INDEX), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(index, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
        shutil.rmtree(out, ignore_errors=True)
        os.replace(new, out)
        new = None
        print(f"{config['folder']}/: {count} files from " + " and ".join(
            f"{s.repo} {s.commit[:7]}{' with changes of your own' if s.edited else ''}" for s in sources.values()))
        return 0
    except Broken as e:
        print(e, file=sys.stderr)
        return 2
    finally:
        for s in sources.values():
            s.done()
        if new:
            shutil.rmtree(new, ignore_errors=True)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
