#!/usr/bin/env python3
"""Draws two pills for a README, "tests" and "coverage", from the results your test tools already write.

Usage:
    python3 Update-RepoPills.py --tests tests.xml --coverage coverage.lcov
    python3 Update-RepoPills.py --tests "41/42"                       # no result file: passed/total
    python3 Update-RepoPills.py --tests tests.xml --coverage coverage.lcov --source "src/**/*.ts" --source "!src/test/*"
    python3 Update-RepoPills.py --tests tests.xml --publish           # and push them to the "badges" branch

Tests are read from JUnit XML and coverage from LCOV, which nearly every test
tool can write, whatever the language. Draws tests.svg and coverage.svg, and
pills.json with the numbers. Without --publish it only writes to --out.

In GitHub Actions this folder is also an action:
    uses: Deovandski/Deo-Scripts/Python/Update-RepoPills@main

Needs Python 3.8 or newer, and git for --publish.
"""
import argparse
import glob
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from html import escape

BRANCH = "badges"
# From this many percent, this colour. White text is readable on all of them.
COLOURS = [(80, "#2e7d32"), (60, "#5f6f00"), (40, "#9a5b00"), (0, "#b3261e")]
GREEN, RED, GREY = COLOURS[0][1], COLOURS[-1][1], "#555"
# How wide letters are in Verdana at 11 px; anything else counts as 7.
WIDTHS = {**dict.fromkeys("ijl.,:|'! ", 4), **dict.fromkeys("frtI()/-", 5), **dict.fromkeys("mwMW%", 11)}


class Problem(Exception):
    pass


def files(patterns):
    """The files that the patterns name, less the ones after a "!". A pattern that finds nothing is a problem."""
    found = []
    for pattern in patterns:
        if pattern.startswith("!"):
            found = [f for f in found if f not in glob.glob(pattern[1:], recursive=True)]
            continue
        hits = sorted(f for f in glob.glob(pattern, recursive=True) if os.path.isfile(f))
        if not hits:
            raise Problem(f"no file matches {pattern}")
        found += [f for f in hits if f not in found]
    return found


def lines_of(values):
    return [line.strip() for value in values or [] for line in value.splitlines() if line.strip()]


def is_count(text):
    passed, slash, total = text.partition("/")
    return bool(slash) and passed.isdecimal() and total.isdecimal()


def count_tests(values):
    """How many tests passed, failed and were skipped, from JUnit files and "passed/total" counts."""
    out = {"passed": 0, "failed": 0, "skipped": 0}
    for value in (v for v in values if is_count(v)):
        passed, total = map(int, value.split("/"))
        if passed > total:
            raise Problem(f"{value}: more tests passed than there are")
        out["passed"] += passed
        out["failed"] += total - passed
    for path in files([v for v in values if not is_count(v)]):
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError as error:
            raise Problem(f"{path} isn't whole JUnit XML: {error}") from error
        for case in root.iter("testcase"):
            kinds = {child.tag for child in case}
            out["failed" if kinds & {"failure", "error"} else "skipped" if "skipped" in kinds else "passed"] += 1
    return out


def name_of(path):
    """A file's name the same way everywhere: from the repository's folder, with forward slashes."""
    path = path.replace("\\", "/")
    if os.path.isabs(path):
        try:
            path = os.path.relpath(os.path.realpath(path), os.path.realpath("."))
        except ValueError:   # another drive, on Windows
            pass
    return os.path.normpath(path).replace("\\", "/")


def read_lcov(paths):
    """{file: {line: times it ran}}. The same file in two reports counts once, with both runs added up."""
    out = {}
    for path in paths:
        lines = None
        with open(path, encoding="utf-8") as f:
            for row in f:
                key, _, value = row.strip().partition(":")
                if key == "SF":
                    lines = out.setdefault(name_of(value), {})
                elif key == "DA" and lines is not None:
                    line, hits = value.split(",")[:2]
                    lines[int(line)] = lines.get(int(line), 0) + int(hits)
    if not out:
        raise Problem("no file is listed in the LCOV report")
    return out


def count_coverage(reports, source):
    """[file, lines that ran, lines], the least covered first. A file in `source` that no test touches counts as 0."""
    covered = read_lcov(files(reports))
    if source:
        out = {name_of(f): {} for f in files(source)}
        for f, lines in covered.items():
            # Some tests try the code in a copy of the repository, in the temp folder. That counts for the real file.
            outside = f.startswith("../") or os.path.isabs(f)
            real = next((o for o in out if f.endswith("/" + o)), None) if outside else f
            if real in out:
                for line, hits in lines.items():
                    out[real][line] = out[real].get(line, 0) + hits
        for f, lines in out.items():
            if not lines:
                with open(f, "rb") as code:
                    lines.update(dict.fromkeys(range(len(code.read().splitlines())), 0))
        covered = out
    rows = [[f, sum(1 for hits in lines.values() if hits), len(lines)] for f, lines in covered.items() if lines]
    if not rows:
        raise Problem("the coverage report has no lines in it")
    return sorted(rows, key=lambda r: (r[1] / r[2], r[0]))


def percent(part, whole):
    """Rounded down, so 100% means all of it."""
    return part * 100 // whole


def pill(label, value, colour):
    """A pill as an SVG picture. It says the same to somebody who can't see it."""
    left, right = (sum(WIDTHS.get(c, 7) for c in text) + 12 for text in (label, value))
    label, value = escape(label), escape(value)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{left + right}" height="20" role="img" aria-label="{label}: {value}">
<title>{label}: {value}</title>
<clipPath id="r"><rect width="{left + right}" height="20" rx="10"/></clipPath>
<g clip-path="url(#r)"><rect width="{left}" height="20" fill="#333"/><rect x="{left}" width="{right}" height="20" fill="{colour}"/></g>
<g fill="#fff" text-anchor="middle" font-family="Verdana,Geneva,DejaVu Sans,sans-serif" font-size="11">
<text x="{left / 2 + 1:g}" y="14" textLength="{left - 12}">{label}</text>
<text x="{left + right / 2 - 1:g}" y="14" textLength="{right - 12}">{value}</text>
</g></svg>
"""


def draw(tests, coverage, label="coverage"):
    """{file name: its content} for everything there are results for."""
    out, numbers = {}, {}
    if tests:
        ran = tests["passed"] + tests["failed"]
        said = f"{tests['failed']} of {ran} failed" if tests["failed"] else f"{ran} passed" if ran else "none ran"
        out["tests.svg"] = pill("tests", said, RED if tests["failed"] else GREEN if ran else GREY)
        numbers["tests"] = tests
    if coverage:
        ran, lines = sum(r[1] for r in coverage), sum(r[2] for r in coverage)
        share = percent(ran, lines)
        out["coverage.svg"] = pill(label, f"{share}%", next(c for least, c in COLOURS if share >= least))
        numbers["coverage"] = {"percent": share, "lines": lines, "covered": ran}
    out["pills.json"] = json.dumps(numbers, indent=1) + "\n"
    return out


def summary(tests, coverage):
    """The same numbers as Markdown, with the files that need tests the most."""
    out = []
    if tests:
        out.append(f"**Tests:** {tests['passed']} passed, {tests['failed']} failed, {tests['skipped']} skipped")
    if coverage:
        ran, lines = sum(r[1] for r in coverage), sum(r[2] for r in coverage)
        out.append(f"**Coverage:** {percent(ran, lines)}% ({ran} of {lines} lines)")
        table = "\n".join(f"| {f.replace('|', chr(92) + '|')} | {percent(part, whole)}% | {whole} |"
                          for f, part, whole in coverage)
        out.append(f"| File | Covered | Lines |\n| --- | ---: | ---: |\n{table}")
    return "\n\n".join(out) + "\n"


def git(*args, given=None):
    # As bytes, because Windows would turn every new line into two characters.
    run = subprocess.run(["git", *args], input=given.encode("utf-8") if given else None, capture_output=True)
    if run.returncode:
        raise Problem(f"git {args[0]} said: {run.stderr.decode('utf-8', 'replace').strip()}")
    return run.stdout.decode("utf-8").strip()


def publish(pills, branch, remote):
    """Puts the pills on a branch of their own, without touching the files you have open or the branch you are on."""
    git("check-ref-format", "--branch", branch)
    for _ in range(3):   # another run may push in between
        tip = git("ls-remote", remote, f"refs/heads/{branch}").split("\t")[0]
        there = {}
        if tip:
            git("fetch", "--quiet", "--depth=1", remote, f"refs/heads/{branch}")
            for row in git("ls-tree", "-z", tip).split("\0"):
                if row:
                    there[row.split("\t", 1)[1]] = row
            if "pills.json" not in there:
                raise Problem(f'the branch "{branch}" is there already and holds something else: pick another --branch')
        for name in ("tests.svg", "coverage.svg"):   # one that isn't measured any more goes away
            there.pop(name, None)
        for name, content in pills.items():
            there[name] = f"100644 blob {git('hash-object', '-w', '--stdin', given=content)}\t{name}"
        tree = git("mktree", "-z", given="".join(f"{there[n]}\0" for n in sorted(there)))
        if tip and git("rev-parse", f"{tip}^{{tree}}") == tree:
            return "nothing changed"
        commit = git("-c", "user.name=github-actions[bot]",
                     "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                     "commit-tree", tree, *(["-p", tip] if tip else []), "-m", "Update the pills")
        try:
            git("push", "--quiet", remote, f"{commit}:refs/heads/{branch}")
            return f'pushed to "{branch}"'
        except Problem as error:
            refused = error
    raise refused


def main():
    parser = argparse.ArgumentParser(description="Draws a tests pill and a coverage pill for a README.")
    parser.add_argument("--tests", action="append", metavar="FILE", help='JUnit XML files (a pattern works), or "passed/total"')
    parser.add_argument("--coverage", action="append", metavar="FILE", help="LCOV files (a pattern works)")
    parser.add_argument("--source", action="append", metavar="PATTERN",
                        help='only these files count, and one that no test touches counts as 0%%. "!PATTERN" takes some out')
    parser.add_argument("--coverage-label", default="coverage", metavar="TEXT",
                        help='what the coverage pill says on the left, such as "python coverage"')
    parser.add_argument("--out", default="pills", metavar="FOLDER", help="where the pills go (default: pills)")
    parser.add_argument("--publish", action="store_true", help="also push them to a branch of their own")
    parser.add_argument("--branch", default=BRANCH, help=f"which branch (default: {BRANCH})")
    parser.add_argument("--remote", default="origin", help="which remote (default: origin)")
    args = parser.parse_args()
    tests, coverage, source = map(lines_of, (args.tests, args.coverage, args.source))
    if not tests and not coverage:
        parser.error("give it --tests, --coverage or both")
    try:
        tests = count_tests(tests) if tests else None
        coverage = count_coverage(coverage, source) if coverage else None
        pills = draw(tests, coverage, args.coverage_label)
        os.makedirs(args.out, exist_ok=True)
        for name, content in pills.items():
            with open(os.path.join(args.out, name), "w", encoding="utf-8", newline="\n") as f:
                f.write(content)
        said = summary(tests, coverage)
        print(said)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8", newline="\n") as f:
                f.write(said)
        print(f"{', '.join(pills)}: in {args.out}")
        if args.publish:
            print(publish(pills, args.branch, args.remote))
    except (Problem, OSError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    main()
