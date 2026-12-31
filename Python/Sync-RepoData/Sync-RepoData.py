#!/usr/bin/env python3
"""Copies chosen files from one repository into another, checks them, and keeps one pull request open with what changed.

Usage (run it in the repository that gets the files):
    python3 Sync-RepoData.py sync-data.json --dry-run          # what would change; writes nothing
    python3 Sync-RepoData.py sync-data.json                    # copy the newest from GitHub
    python3 Sync-RepoData.py sync-data.json --from ../lore     # copy from a clone on this computer
    python3 Sync-RepoData.py sync-data.json --check            # is every copy here whole and untouched? (no network)
    python3 Sync-RepoData.py sync-data.json --offer            # GitHub Actions: copy, then open or update the pull requests

One fact has one home. The other repositories copy it, check the copy and never
edit it. This is the copying: a config file (see example-sync-data.json) lists
sets of files, and each set gets its own branch and its own pull request, so one
that is broken doesn't hold back the others.

Files are only ever copied. Nothing from the other repository is run. A set is
checked before anything is written: a broken file stops that set and changes
nothing.

Beside the config, each set gets a small lock file: which commit its files came
from and what each one's checksum is. That is how --check notices a copy
somebody edited by hand, and how a file deleted at the source is deleted here
too, without touching files that this script didn't bring.

Needs Python 3.8 or newer and git. --offer also needs the gh command, which
GitHub's runners have.

Ported from #HusbandOutWorld (.github/workflows/city-views.yml and
tools/city_views.py), which copies towns, maps and facts from Vraki Atlas.
"""
import argparse
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

MAX_MB = 20                                   # a bigger file is refused, unless the set says max_mb
TRAILER = "Sync-RepoData: "                   # the last line of every commit this script makes
BOT = ("github-actions[bot]", "41898282+github-actions[bot]@users.noreply.github.com")
CLOSED_TO_US = {".git", ".github"}            # never written, so a copy can't become a workflow


class Broken(Exception):
    """Something isn't right, in words for a person."""


def git(*words, cwd=None, check=True, data=None, env=None):
    run = subprocess.run(["git", *words], cwd=cwd, input=data, capture_output=True, env={**os.environ, **(env or {})})
    if check and run.returncode:
        raise Broken(f"git {words[0]} failed: {run.stderr.decode('utf-8', 'replace').strip()}")
    return run


def out(run):
    return run.stdout.decode("utf-8", "replace").strip()


def wipe(folder):
    """Deletes a temporary clone. Git's own files are read-only, which Windows wouldn't delete."""
    if os.name == "nt":
        for d, _, names in os.walk(folder):
            for n in names:
                os.chmod(os.path.join(d, n), 0o666)
    shutil.rmtree(folder, ignore_errors=True)


# ------------------------------------------------------------------ the config

def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            config = json.load(f)
    except (OSError, ValueError) as e:
        raise Broken(f"{path}: {e}")
    wrong, names, branches = [], set(), set()
    if not config.get("source"):
        wrong.append('"source": which repository the files come from, such as "owner/name"')
    if not config.get("sets"):
        wrong.append('"sets": at least one')
    for s in config.get("sets", []):
        name = s.get("name", "")
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) or name in names:
            wrong.append(f'the set "{name}": its name is small letters, numbers and dashes, and no other set has it')
        names.add(name)
        s.setdefault("branch", f"sync/{name}")
        s.setdefault("title", name.replace("-", " ").capitalize())
        if s["branch"] in branches:
            wrong.append(f'the set "{name}": another set has the branch {s["branch"]} too')
        branches.add(s["branch"])
        if not s.get("copy") or any("from" not in c or "to" not in c for c in s["copy"]):
            wrong.append(f'the set "{name}": "copy" is a list of {{"from": ..., "to": ...}}')
            continue
        for c in s["copy"]:
            for key in ("from", "to"):
                parts = c[key].rstrip("/").split("/")
                if c[key].startswith("/") or "\\" in c[key] or ":" in c[key] or ".." in parts or "" in parts:
                    wrong.append(f'the set "{name}": {c[key]} has to be a path inside the repository, with /')
            if c["to"].split("/")[0].lower() in CLOSED_TO_US:
                wrong.append(f'the set "{name}": {c["to"]} is a folder this script never writes to')
        for check in s.get("check", []):
            if not check.get("files"):
                wrong.append(f'the set "{name}": each check says which "files" it is about')
    if wrong:
        raise Broken(f"{path} isn't whole:\n  " + "\n  ".join(wrong))
    return config


def url(source):
    return f"https://github.com/{source}" if re.fullmatch(r"[\w.-]+/[\w.-]+", source) else source


# ------------------------------------------------------------------ reading and checking

def read(root, path):
    """A file's bytes. A link is refused: it could point anywhere on this computer."""
    full = os.path.join(root, *path.split("/"))
    if os.path.realpath(full) != os.path.join(os.path.realpath(root), *path.split("/")):
        raise Broken(f"{path} is a link, or inside one")
    with open(full, "rb") as f:
        return f.read()


def plain(data):
    """Text with one kind of line ending: git on Windows may change them, and that is no change to the file."""
    return data if b"\0" in data else data.replace(b"\r\n", b"\n")


def digest(data):
    return hashlib.sha256(plain(data)).hexdigest()


def gather(root, copies):
    """{path here: bytes} of everything a set copies from the other repository."""
    files = {}
    for c in copies:
        start, to = c["from"].rstrip("/"), c["to"].rstrip("/")
        full = os.path.join(root, *start.split("/"))
        if os.path.isdir(full) and not os.path.islink(full):
            only, leave = c.get("only", ["*"]), c.get("except", [])
            count = 0
            for d, dirs, names in os.walk(full):
                dirs.sort()
                for n in sorted(names):
                    p = os.path.relpath(os.path.join(d, n), full).replace(os.sep, "/")
                    if any(fnmatch.fnmatchcase(p, o) for o in only) and not any(fnmatch.fnmatchcase(p, x) for x in leave):
                        files[f"{to}/{p}"] = read(root, f"{start}/{p}")
                        count += 1
            if not count:
                raise Broken(f"nothing in {start}/ matches {', '.join(only)}")
        elif os.path.isfile(full):
            files[to] = read(root, start)
        else:
            raise Broken(f"{start} isn't in the other repository any more")
    odd = [p for p in files if re.search(r"[\x00-\x1f\x7f`]", p)]   # these names go into a log and a pull request
    if odd:
        raise Broken(f"a file name with a line break or a backtick: {odd[0]!r}")
    return files


SIGNS = {  # how a picture starts, by its extension
    ".png": lambda b: b[:8] == b"\x89PNG\r\n\x1a\n" and b"IEND" in b[-16:],
    ".jpg": lambda b: b[:3] == b"\xff\xd8\xff",
    ".jpeg": lambda b: b[:3] == b"\xff\xd8\xff",
    ".gif": lambda b: b[:4] == b"GIF8",
    ".webp": lambda b: b[:4] == b"RIFF" and b[8:12] == b"WEBP" and int.from_bytes(b[4:8], "little") + 8 <= len(b),
}


def named(value, steps):
    """Every value at a dotted path: "pictures.*.file" goes through every key or line of `pictures`."""
    if not steps:
        yield value
    elif steps[0] == "*":
        for v in value.values() if isinstance(value, dict) else value if isinstance(value, list) else []:
            yield from named(v, steps[1:])
    elif isinstance(value, dict) and steps[0] in value:
        yield from named(value[steps[0]], steps[1:])


def problems(files, s):
    """What is wrong with a set's files. Every file is looked at, and the set's own checks on top."""
    wrong, parsed = [], {}
    for path, data in sorted(files.items()):
        ending = os.path.splitext(path)[1].lower()
        if len(data) > s.get("max_mb", MAX_MB) * 1024 * 1024:
            wrong.append(f"{path} is {len(data) / 1048576:.1f} MB, and {s.get('max_mb', MAX_MB)} MB is the most")
        elif data.startswith(b"version https://git-lfs"):
            wrong.append(f"{path} is only a Git LFS pointer, not the file")
        elif ending == ".json":
            try:
                parsed[path] = json.loads(data.decode("utf-8-sig"))
            except ValueError as e:
                wrong.append(f"{path} isn't JSON: {e}")
        elif ending in SIGNS and not SIGNS[ending](data):
            wrong.append(f"{path} isn't a whole {ending[1:]} picture")
    for check in s.get("check", []):
        about = [p for p in sorted(files) if fnmatch.fnmatchcase(p, check["files"])
                 and not any(fnmatch.fnmatchcase(p, x) for x in check.get("except", []))]
        if len(about) < check.get("at_least", 1):
            wrong.append(f"{check['files']}: {len(about)} files, and at least {check.get('at_least', 1)} should be there")
        for path in about:
            value = parsed.get(path)
            if value is None:
                continue
            if "format" in check and (value.get("format") if isinstance(value, dict) else None) != check["format"]:
                wrong.append(f"{path} isn't format {check['format']}, the one this repository reads. Change that first")
                continue
            for need in check.get("need", []):
                if not any(True for _ in named(value, need.split("."))):
                    wrong.append(f'{path} has no "{need}"')
            for where in check.get("names_files", []):
                for file in named(value, where.split(".")):
                    if os.path.normpath(os.path.join(os.path.dirname(path), str(file))).replace(os.sep, "/") not in files:
                        wrong.append(f"{path} names {json.dumps(file)}, which isn't there")
    return wrong


# ------------------------------------------------------------------ the copies here

class Repo:
    def __init__(self, config_path):
        self.config_path = os.path.realpath(config_path)
        self.root = os.path.realpath(out(git("rev-parse", "--show-toplevel", cwd=os.path.dirname(self.config_path))))

    def lock_path(self, s):
        """Beside the config, relative to the repository: sync-data.json has sync-data.towns.lock.json for the set towns."""
        stem = os.path.relpath(self.config_path, self.root).replace(os.sep, "/")[:-len(".json")]
        return f"{stem}.{s['name']}.lock.json"

    def lock(self, s):
        full = os.path.join(self.root, self.lock_path(s))
        if not os.path.exists(full):
            return {"commit": "", "files": {}}
        with open(full, encoding="utf-8") as f:
            return json.load(f)

    def here(self, path):
        full = os.path.join(self.root, *path.split("/"))
        return read(self.root, path) if os.path.lexists(full) else None

    def compare(self, s, new):
        """{path: "new", "changed" or "deleted"} between what the set would bring and what is here."""
        diff = {}
        for path, data in new.items():
            old = self.here(path)
            if old is None:
                diff[path] = "new"
            elif plain(old) != plain(data):
                diff[path] = "changed"
        for path in self.lock(s)["files"]:
            if path not in new and self.here(path) is not None:
                diff[path] = "deleted"
        return diff

    def write(self, s, new, diff, source, commit):
        for path, what in diff.items():
            full = os.path.join(self.root, *path.split("/"))
            if what == "deleted":
                os.remove(full)
                continue
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as f:
                f.write(new[path])
        lock = {"_about": f"Written by Sync-RepoData.py: what the set {s['name']} copied. Don't edit the files listed here: "
                          "change them where they come from.",
                "source": source, "commit": commit, "files": {p: digest(new[p]) for p in sorted(new)}}
        changed = bool(diff) or self.lock(s)["files"] != lock["files"]   # a new commit with the same files is no change
        if changed:
            with open(os.path.join(self.root, self.lock_path(s)), "w", encoding="utf-8", newline="\n") as f:
                json.dump(lock, f, indent=1, ensure_ascii=False)
                f.write("\n")
        return changed

    def check(self, s):
        """What is wrong with a set's copy here: with no network, from the files and the lock alone."""
        lock = self.lock(s)
        if not lock["files"]:
            return [f"nothing was copied yet: {self.lock_path(s)} isn't there"]
        files, wrong = {}, []
        for path, was in lock["files"].items():
            data = self.here(path)
            if data is None:
                wrong.append(f"{path} is gone")
            else:
                files[path] = data
                if digest(data) != was:
                    wrong.append(f"{path} was changed here. Change it in {lock.get('source', 'the other repository')} instead")
        return wrong + problems(files, s)


# ------------------------------------------------------------------ one pull request a set (GitHub Actions)

def gh(*words):
    run = subprocess.run(["gh", *words], capture_output=True, text=True, encoding="utf-8")
    if run.returncode:
        raise Broken(f"gh {' '.join(words[:2])} failed: {run.stderr.strip()}")
    return run.stdout.strip()


def offer(repo, s, diff, changed, source, commit, base):
    """Puts what changed on the set's own branch, and keeps one pull request open for it. A closed one is an answer: the
    same files aren't offered again until something changes at the source. Never touches the branch you are on."""
    branch, lock, cwd = s["branch"], repo.lock_path(s), repo.root
    mine = f"{TRAILER}{s['name']}"
    prs = [p for p in json.loads(gh("pr", "list", "--head", branch, "--state", "all", "--limit", "20", "--json",
                                    "number,state,url,isCrossRepository")) if not p["isCrossRepository"]]
    now = next((p for p in prs if p["state"] == "OPEN"), None)
    if not changed:
        if now:
            print(f"::warning::{s['title']}: this branch already has the newest, and {now['url']} is still open with "
                  "something older. Close it.")
        return
    paths = sorted(set(diff) | {lock})
    git("add", "--all", "--force", "--", *paths, cwd=cwd)
    tree = out(git("write-tree", cwd=cwd))
    git("reset", "--quiet", cwd=cwd)

    def same(ref):
        """Does a commit have these very files? The lock is left out: it also names the source's commit."""
        kept = sorted(set(repo.lock(s)["files"]) | set(diff))
        return git("diff", "--quiet", ref, tree, "--", *kept, cwd=cwd, check=False).returncode == 0

    def fetch(ref):
        run = git("fetch", "--quiet", "--depth", "1", "origin", ref, cwd=cwd, check=False)
        return out(git("rev-parse", "FETCH_HEAD", cwd=cwd)) if run.returncode == 0 else None

    last = now or (prs[0] if prs else None)
    if last:
        head = fetch(f"refs/pull/{last['number']}/head")
        if head and same(head):
            print(f"{last['url']} already offers these files"
                  + ("" if now else f" and was {last['state'].lower()}, so they aren't offered again") + ".")
            return
    tip = fetch(f"refs/heads/{branch}")
    if tip and mine not in out(git("log", "-1", "--format=%B", tip, cwd=cwd)).splitlines():
        raise Broken(f"the last commit on {branch} isn't this script's, so the branch is left alone. "
                     "Merge or delete it, and the next run offers the newest files")
    new = not (tip and same(tip))
    if new:
        who = {"GIT_AUTHOR_NAME": BOT[0], "GIT_AUTHOR_EMAIL": BOT[1], "GIT_COMMITTER_NAME": BOT[0], "GIT_COMMITTER_EMAIL": BOT[1]}
        words = f"{s['title']} from {source} {commit[:7]}\n\n{mine}\n"
        made = out(git("commit-tree", tree, "-p", "HEAD", cwd=cwd, data=words.encode(), env=who))
        lease = f"--force-with-lease=refs/heads/{branch}:{tip or ''}"   # not over a commit made since the fetch
        git("push", "--quiet", lease, "origin", f"{made}:refs/heads/{branch}", cwd=cwd)

    lines = [f"{what}: {path}" for path, what in sorted(diff.items())]
    body = "\n".join([
        f"{s['title']} changed in {source}: {url(source)}/commit/{commit}", "",
        *([s["note"], ""] if s.get("note") else []),
        "```", *lines[:100], *([f"and {len(lines) - 100} more"] if len(lines) > 100 else []), "```", "",
        f"Made by Sync-RepoData from `{os.path.relpath(repo.config_path, cwd).replace(os.sep, '/')}`. To change something, "
        f"change it in {source}: this pull request then follows. Closing it leaves these files out until they change again."])
    title = f"{s['title']} from {source}"
    if now:
        gh("pr", "edit", str(now["number"]), "--body", body)
        print(f"Updated {now['url']}")
    else:
        try:
            print("Opened " + gh("pr", "create", "--base", base, "--head", branch, "--title", title, "--body", body))
        except Broken as e:
            here = os.environ.get("GITHUB_REPOSITORY", "")
            print(f"::warning::{s['title']}: the new files are on the branch {branch}, and the pull request couldn't be opened "
                  f"({e}). Open it by hand: https://github.com/{here}/compare/{base}...{branch}?expand=1 . To let workflows do "
                  "it: Settings > Actions > General > Allow GitHub Actions to create and approve pull requests.")
    for workflow in s.get("start", []) if new else []:   # a pull request opened by a workflow doesn't start checks by itself
        gh("workflow", "run", workflow, "--ref", branch)


# ------------------------------------------------------------------ the command line

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("config", help="The config file, such as sync-data.json")
    ap.add_argument("--from", dest="clone", metavar="FOLDER", help="Copy from a clone on this computer instead of GitHub")
    ap.add_argument("--set", action="append", metavar="NAME", help="Only this set (repeat for more)")
    what = ap.add_mutually_exclusive_group()
    what.add_argument("--dry-run", action="store_true", help="Say what would change, and write nothing")
    what.add_argument("--check", action="store_true", help="Only check the copies here, with no network. Exit 1 when one isn't whole")
    what.add_argument("--offer", action="store_true", help="Copy, then keep one pull request open for each set (GitHub Actions)")
    ap.add_argument("--base", help="--offer: the branch the pull requests go to. Default: the one that is checked out")
    args = ap.parse_args()
    temp = None
    try:
        config = load(args.config)
        repo = Repo(args.config)
        sets = [s for s in config["sets"] if not args.set or s["name"] in args.set]
        unknown = set(args.set or []) - {s["name"] for s in sets}
        if unknown:
            raise Broken(f"no set is called {', '.join(sorted(unknown))}")
        source, failed = config["source"], 0

        if args.check:
            for s in sets:
                wrong = repo.check(s)
                failed += bool(wrong)
                print(f"{s['name']}: " + ("not whole\n  " + "\n  ".join(wrong) if wrong
                                          else f"{len(repo.lock(s)['files'])} files, whole"))
            return 1 if failed else 0

        base = args.base
        if args.offer:
            if out(git("status", "--porcelain", cwd=repo.root)):
                raise Broken("--offer needs a clean checkout: commit or put away the changes here first")
            base = base or out(git("rev-parse", "--abbrev-ref", "HEAD", cwd=repo.root))
            if base == "HEAD":
                raise Broken("no branch is checked out: say which one the pull requests go to, with --base")
            if any(s["branch"] == base for s in sets):
                raise Broken(f"a set can't use {base} as its branch: the pull requests go there")

        clone = args.clone
        if not clone:
            temp = clone = tempfile.mkdtemp(prefix="sync-")
            extra = ["--branch", config["ref"]] if config.get("ref") else []
            git("clone", "--quiet", "--depth", "1", *extra, "--", url(source), clone, env={"GIT_LFS_SKIP_SMUDGE": "1"})
        elif not os.path.isdir(clone):
            raise Broken(f"{clone} isn't a folder")
        commit = out(git("rev-parse", "HEAD", cwd=clone))

        for s in sets:
            try:
                new = gather(clone, s["copy"])
                wrong = problems(new, s)
                if wrong:
                    raise Broken("the files over there aren't whole, so nothing was copied:\n  " + "\n  ".join(wrong))
                diff = repo.compare(s, new)
                print(f"{s['name']}: {len(new)} files at {commit[:7]}, {len(diff)} "
                      + ("would change" if args.dry_run else "changed"))
                for path, how in sorted(diff.items()):
                    print(f"  {how}: {path}")
                changed = not args.dry_run and repo.write(s, new, diff, source, commit)
                if args.offer:
                    offer(repo, s, diff, changed, source, commit, base)
            except Broken as e:
                failed += 1
                print(f"{'::error::' if args.offer else ''}{s['name']}: {e}", file=sys.stderr)
        return 1 if failed else 0
    except Broken as e:
        print(e, file=sys.stderr)
        return 2
    finally:
        if temp:
            wipe(temp)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
