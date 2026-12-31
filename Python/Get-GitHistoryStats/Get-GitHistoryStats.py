#!/usr/bin/env python3
"""Numbers for each version of a git repository: dates, commits, merged PRs, issues, lines of code.

Usage:
    python3 Get-GitHistoryStats.py versions.json                 # print the numbers as JSON
    python3 Get-GitHistoryStats.py versions.json --write         # save them into versions.json
    python3 Get-GitHistoryStats.py versions.json --write --refresh   # recount finished versions too
    python3 Get-GitHistoryStats.py versions.json --check         # exit 1 if a version has no numbers yet

versions.json says which repository, where each version starts and ends, and
what to count (see example-versions.json):

    {
      "github": "Owner/Repo",                      optional: issue counts through the gh CLI
      "lines": {"gdscript": ["game/**/*.gd"]},     lines of code at the end of each version
      "files": {"tests": ["game/tests/test_*.gd"]},  how many files match, at the end
      "json_counts": {"fish": ["game/data/fish.json", "fish"]},  length of a list in a JSON file
      "versions": [
        {"id": "0.1", "from": "7b663b0", "to": "f2e4aad"},
        {"id": "0.2", "from": "8bf9b7c", "to": null}           null: today (HEAD)
      ]
    }

'from' is the version's first commit and 'to' its last (on the main branch).
Patterns are git pathspec globs: "*" stays inside one folder, "**" crosses
folders. Each version gets "stats": start and end dates, days, commits in the
version and since the start, merged pull requests (merge commits "Merge pull
request #N" and squash merges ending in "(#N)"), issues opened and closed in
those days (not pull requests), and every count you asked for. With --write,
a finished version keeps the numbers it already has unless you pass
--refresh, so only the current version is counted again.

Ported from Sinoi the Fisherman's History page (Deovandski/Sinoi-the-fisherman,
issue #232: tools/site_history.py).
"""
import argparse
import json
import re
import subprocess
import sys
from datetime import datetime

MERGE = re.compile(r"^Merge pull request #\d+|\(#\d+\)$")


class Repo:
    def __init__(self, path):
        self.path = path

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.path, capture_output=True, encoding="utf-8", errors="replace", check=True).stdout.strip()

    def when(self, rev):
        return datetime.fromisoformat(self.git("log", "-1", "--format=%cI", rev))

    def parent(self, rev):
        try:
            return self.git("rev-parse", "--verify", "--quiet", rev + "^1")
        except subprocess.CalledProcessError:
            return None   # the very first commit

    def lines(self, rev, patterns):
        try:
            out = self.git("grep", "-c", "", rev, "--", *[":(glob)" + p for p in patterns])
        except subprocess.CalledProcessError:
            return 0   # nothing matched
        return sum(int(line.rsplit(":", 1)[1]) for line in out.splitlines() if line)

    def files(self, rev, patterns):
        rx = [glob_rx(p) for p in patterns]
        return sum(1 for f in self.git("ls-tree", "-r", "--name-only", rev).splitlines() if any(r.match(f) for r in rx))

    def json_len(self, rev, path, key):
        try:
            data = json.loads(self.git("show", "%s:%s" % (rev, path)))
        except (subprocess.CalledProcessError, json.JSONDecodeError):
            return 0   # not there yet at that commit
        for k in key.split(".") if key else []:
            data = data.get(k, []) if isinstance(data, dict) else []
        return len(data) if isinstance(data, (list, dict)) else 0


def glob_rx(pattern):
    """A git-style glob as a regex: '**/' any folders, '*' and '?' within one folder."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out + r"\Z")


def issues(github):
    """Every issue (not pull requests) as (opened, closed), or None if gh can't reach GitHub."""
    try:
        out = subprocess.run(["gh", "api", "--paginate", "repos/%s/issues?state=all&per_page=100" % github,
                              "--jq", ".[] | select(.pull_request == null) | [.created_at, .closed_at] | @json"],
                             capture_output=True, encoding="utf-8", errors="replace", check=True, timeout=180).stdout
    except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
        return None
    return [json.loads(line) for line in out.splitlines() if line]


def stamp(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def stats(repo, conf, version, all_issues):
    start, end = version["from"], version.get("to") or "HEAD"
    t0, t1 = repo.when(start), repo.when(end)
    before = repo.parent(start)
    span = "%s..%s" % (before, end) if before else end
    merges = [s for s in repo.git("log", "--first-parent", "--format=%s", span).splitlines() if MERGE.search(s)]
    n = {
        "start": t0.date().isoformat(),
        "end": t1.date().isoformat(),
        "commit": repo.git("rev-parse", "--short", end),
        "days": (t1.date() - t0.date()).days + 1,
        "commits": int(repo.git("rev-list", "--count", span)),
        "commits_total": int(repo.git("rev-list", "--count", end)),
        "pull_requests": len(merges),
    }
    for name, patterns in conf.get("lines", {}).items():
        n["lines_" + name] = repo.lines(end, patterns)
    for name, patterns in conf.get("files", {}).items():
        n[name] = repo.files(end, patterns)
    for name, (path, key) in conf.get("json_counts", {}).items():
        n[name] = repo.json_len(end, path, key)
    if all_issues is not None:
        t_before = repo.when(before) if before else None
        def inside(s):
            t = stamp(s)
            return t is not None and (t_before is None or t > t_before) and t <= t1
        n["issues_opened"] = sum(1 for o, _ in all_issues if inside(o))
        n["issues_closed"] = sum(1 for _, c in all_issues if inside(c))
        n["issues_total"] = sum(1 for o, _ in all_issues if stamp(o) <= t1)
    return n


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config", help="the versions file (JSON), see example-versions.json")
    ap.add_argument("--repo", default=".", help="the git repository (default: here); needs its full history")
    ap.add_argument("--write", action="store_true", help="save the numbers into the versions file")
    ap.add_argument("--refresh", action="store_true", help="with --write, count finished versions again too")
    ap.add_argument("--check", action="store_true", help="exit 1 if a version has no numbers yet")
    a = ap.parse_args()

    with open(a.config, encoding="utf-8") as f:
        conf = json.load(f)
    versions = conf["versions"]
    if a.check:
        missing = [v["id"] for v in versions if "stats" not in v]
        if missing:
            sys.exit("no numbers yet for %s: run with --write" % ", ".join(missing))
        print("%d versions, all with their numbers" % len(versions))
        return
    repo = Repo(a.repo)
    if repo.git("rev-parse", "--is-shallow-repository") == "true":
        print("warning: this is a shallow clone, so counts will be short (git fetch --unshallow)", file=sys.stderr)
    all_issues = issues(conf["github"]) if conf.get("github") else None
    if conf.get("github") and all_issues is None:
        print("warning: couldn't get the issues through gh; issue counts left as they were", file=sys.stderr)
    for v in versions:
        old = v.get("stats", {})
        if a.write and v.get("to") and old and not a.refresh:
            continue   # a finished version keeps its numbers
        new = stats(repo, conf, v, all_issues)
        if all_issues is None:
            for k in ("issues_opened", "issues_closed", "issues_total"):
                if k in old:
                    new[k] = old[k]
        v["stats"] = new
    if a.write:
        with open(a.config, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(conf, indent=2, ensure_ascii=False) + "\n")
        print("wrote %s: %s" % (a.config, ", ".join("%s (%d commits)" % (v["id"], v["stats"]["commits"]) for v in versions)))
    else:
        print(json.dumps([{"id": v["id"], "stats": v["stats"]} for v in versions], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    main()
