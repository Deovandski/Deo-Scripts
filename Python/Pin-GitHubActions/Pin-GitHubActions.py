#!/usr/bin/env python3
"""Pin the GitHub Actions a repo's workflows use to exact commits.

`uses: actions/checkout@v7` runs whatever the `v7` tag points at today. Tags
can be moved, by the action's owner or by someone who took over the account,
and the workflow would then run the new code with your repo's token. A full
commit hash can't be moved:

    uses: actions/checkout@v7
    uses: actions/checkout@0123456789abcdef0123456789abcdef01234567 # v7.0.1

    python3 Pin-GitHubActions.py                 # report: what would change (writes nothing)
    python3 Pin-GitHubActions.py --write         # pin every action that isn't pinned yet
    python3 Pin-GitHubActions.py --update        # report newer releases of pinned actions (same major version)
    python3 Pin-GitHubActions.py --update --write
    python3 Pin-GitHubActions.py --check         # exit 1 if any action isn't pinned (for CI; no network)
    python3 Pin-GitHubActions.py --repo path/to/repo

It reads `.github/workflows/*.yml` and `*.yaml`, plus `action.yml` files under
`.github/actions/`. Hashes are looked up with `git ls-remote`, so it needs git
and a connection to github.com, and no token. Actions in the repo itself
(`uses: ./...`) and Docker images (`uses: docker://...`) are left alone.

The comment after the hash is the release it was pinned at. --update reads it
to stay on the same major version (v7.0.1 -> the newest v7.x.y); moving to a
new major version is a change you make by hand, then run --write.

Needs Python 3.8 or newer and git.
"""
import argparse
import pathlib
import re
import subprocess
import sys

USES = re.compile(r"""^(?P<head>\s*(?:-\s+)?uses:\s*)(?P<q>["']?)(?P<action>[\w.-]+/[\w.-]+(?:/[^@\s"'#]+)?)@(?P<ref>[^\s"'#]+)(?P=q)(?P<tail>\s*(?:#\s*(?P<note>\S.*?))?\s*)$""")
SHA = re.compile(r"^[0-9a-f]{40}$")
SEMVER = re.compile(r"^v?(\d+)(?:\.(\d+))?(?:\.(\d+))?$")
_tags = {}


def fail(message: str) -> "NoReturn":
    sys.exit(f"Pin-GitHubActions: {message}")


def workflow_files(repo: pathlib.Path) -> list:
    base = repo / ".github"
    files = sorted(list((base / "workflows").glob("*.yml")) + list((base / "workflows").glob("*.yaml")))
    files += sorted(p for p in (base / "actions").rglob("action.y*ml")) if (base / "actions").is_dir() else []
    return files


def remote_refs(owner_repo: str) -> dict:
    """{ref name: commit} for an action's repo: tags (the commit an annotated tag points at) and branches."""
    if owner_repo not in _tags:
        try:
            out = subprocess.run(["git", "ls-remote", "--tags", "--heads", f"https://github.com/{owner_repo}"],
                                 capture_output=True, encoding="utf-8", errors="replace", check=True, timeout=120).stdout
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError) as e:
            fail(f"couldn't read https://github.com/{owner_repo} with git ls-remote: {getattr(e, 'stderr', '') or e}")
        refs = {}
        for line in out.splitlines():
            sha, _, ref = line.partition("\t")
            name = re.sub(r"^refs/(tags|heads)/", "", ref)
            if name.endswith("^{}"):          # the commit behind an annotated tag: it wins over the tag object
                refs[name[:-3]] = sha
            else:
                refs.setdefault(name, sha)
        _tags[owner_repo] = refs
    return _tags[owner_repo]


def version_key(tag: str) -> tuple:
    m = SEMVER.match(tag)
    parts = [int(p) for p in m.groups() if p is not None]
    return tuple(parts + [0] * (3 - len(parts))), len(parts)


def best_name(refs: dict, sha: str, fallback: str) -> str:
    """The most exact release tag on that commit (v7.0.1 rather than v7), or the ref as written."""
    names = [t for t, s in refs.items() if s == sha and SEMVER.match(t)]
    return max(names, key=lambda t: (version_key(t)[1], version_key(t)[0])) if names else fallback


def newest_in_major(refs: dict, note: str) -> "tuple | None":
    """(tag, commit) of the newest release in the same major version as `note` (a tag like v7.0.1)."""
    m = SEMVER.match(note.split()[0]) if note else None
    if not m:
        return None
    same = [t for t in refs if SEMVER.match(t) and SEMVER.match(t).group(1) == m.group(1) and t.startswith("v") == note.startswith("v")]
    if not same:
        return None
    top = max(same, key=lambda t: (version_key(t)[0], version_key(t)[1]))
    return top, refs[top]


def main() -> None:
    ap = argparse.ArgumentParser(description="Pin GitHub Actions to exact commits.")
    ap.add_argument("--repo", type=pathlib.Path, default=pathlib.Path.cwd(), help="the repository (default: the current folder)")
    ap.add_argument("--write", action="store_true", help="change the workflow files (default: only report)")
    ap.add_argument("--update", action="store_true", help="also move pinned actions to the newest release of their major version")
    ap.add_argument("--check", action="store_true", help="exit 1 if any action isn't pinned to a commit; no network")
    args = ap.parse_args()

    files = workflow_files(args.repo)
    if not files:
        fail(f"no workflow files under {args.repo / '.github'}")
    unpinned, changes, pinned = [], 0, 0
    for path in files:
        lines = path.read_text(encoding="utf-8").split("\n")
        rel = path.relative_to(args.repo).as_posix()
        for n, line in enumerate(lines):
            m = USES.match(line)
            if not m or m.group("action").startswith("."):
                continue
            action, ref, note = m.group("action"), m.group("ref"), (m.group("note") or "").strip()
            is_pinned = bool(SHA.match(ref))
            if args.check:
                if not is_pinned:
                    unpinned.append(f"{rel}:{n + 1}: {action}@{ref}")
                pinned += is_pinned
                continue
            owner_repo = "/".join(action.split("/")[:2])
            if is_pinned and not args.update:
                pinned += 1
                continue
            refs = remote_refs(owner_repo)
            if is_pinned:
                newer = newest_in_major(refs, note)
                if not newer:
                    print(f"{rel}:{n + 1}: {action} is pinned with no release in its comment; left as it is")
                    pinned += 1
                    continue
                name, sha = newer
                if sha == ref:
                    pinned += 1
                    continue
                name = best_name(refs, sha, name)
            else:
                sha = refs.get(ref)
                if not sha:
                    fail(f"{rel}:{n + 1}: {owner_repo} has no tag or branch '{ref}'")
                name = best_name(refs, sha, ref)
            new = f"{m.group('head')}{m.group('q')}{action}@{sha}{m.group('q')} # {name}"
            print(f"{rel}:{n + 1}: {action}@{ref}{' (' + note + ')' if note and is_pinned else ''} -> {sha} # {name}")
            lines[n] = new
            changes += 1
        if args.write and not args.check and "\n".join(lines) != path.read_text(encoding="utf-8"):
            with path.open("w", encoding="utf-8", newline="\n") as fh:
                fh.write("\n".join(lines))

    if args.check:
        if unpinned:
            print("These actions aren't pinned to a commit (run Pin-GitHubActions.py --write):")
            print("\n".join("  " + u for u in unpinned))
            sys.exit(1)
        print(f"{pinned} actions in {len(files)} files, all pinned to a commit.")
        return
    if not changes:
        print(f"Nothing to change: {pinned} actions in {len(files)} files are pinned" + (" and up to date." if args.update else "."))
    elif args.write:
        print(f"Changed {changes} lines. Review the diff, then commit.")
    else:
        print(f"{changes} lines would change. Run again with --write to change them.")


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    main()
