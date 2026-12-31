#!/usr/bin/env python3
"""An ideas log kept as one small file per idea, so pull requests don't collide: prints it as one log, and checks it.

Usage:
    python3 Test-IdeasLog.py docs/ideas                      # print the whole log in date order (Markdown)
    python3 Test-IdeasLog.py docs/ideas --status Open        # only the ideas nobody has answered
    python3 Test-IdeasLog.py docs/ideas --check              # exit 1 when a file is malformed
    python3 Test-IdeasLog.py docs/ideas --check --links docs # and when a link between the documents goes nowhere

A log in one file is where every pull request adds its line, so every merge
leaves the others in conflict. Here each topic has its own file, named after the
day it came up (2026-12-31-short-name.md), with a heading and a table:

    | Date | Idea | From | Status | Why | Where |
    | --- | --- | --- | --- | --- | --- |
    | 2026-12-31 | A map of the night sky | Sam | Decided | "Yes." | [02](../02-the-sky.md) |

Needs Python 3.8 or newer, and nothing else. It only reads.

Ported from Vraki Atlas (Deovandski/vraki-atlas, tools/ideas-log.ts), which has
it from Sinoi the Fisherman and The Lenders of Vraki.
"""
import argparse
import os
import re
import sys
from datetime import date
from urllib.parse import unquote

COLUMNS = "Date,Idea,From,Status,Why,Where"
STATUSES = "Decided,Proposed,Open,Replaced,Cut"
NAME = re.compile(r"\d{4}-\d{2}-\d{2}-[a-z0-9][a-z0-9-]*\.md")
FENCE = re.compile(r"^ {0,3}(```|~~~).*?^ {0,3}\1[^\n]*$", re.M | re.S)
INLINE_CODE = re.compile(r"(`+)(?!`).*?(?<!`)\1(?!`)")
LINK = re.compile(r"\]\(\s*(?:<([^>\n]+)>|([^)\s]+))")


def read(path):
    with open(path, encoding="utf-8-sig") as f:
        return f.read()


def cells(row):
    r"""A table row's cells. `\|` inside a cell isn't a separator."""
    return [c.strip() for c in re.split(r"(?<!\\)\|", row.strip())[1:-1]]


def is_date(text):
    try:
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", text)) and bool(date.fromisoformat(text))
    except ValueError:
        return False


class Log:
    def __init__(self, folder, columns, statuses):
        self.folder, self.columns, self.statuses = folder, columns, statuses
        self.header = "| " + " | ".join(columns) + " |"
        self.rule = "| " + " | ".join("---" for _ in columns) + " |"
        self.files = sorted(f for f in os.listdir(folder) if f.endswith(".md") and f != "README.md")
        self.date, self.status = columns.index("Date"), columns.index("Status")

    def rows(self, name):
        """Every table line but the header and the rule, so a row with a broken date is still checked."""
        return [r for r in read(os.path.join(self.folder, name)).splitlines()
                if r.startswith("|") and cells(r) != self.columns and not re.fullmatch(r"[|\s:-]+", r)]

    def problems(self):
        out = []
        for name in self.files:
            if not NAME.fullmatch(name) or not is_date(name[:10]):
                out.append(f"{name}: name it YYYY-MM-DD-short-name.md, in small letters")
            lines = read(os.path.join(self.folder, name)).splitlines()
            heads = [i for i, row in enumerate(lines) if row.startswith("|") and cells(row) == self.columns]
            if not any(i + 1 < len(lines) and re.fullmatch(r"\|[|\s:-]+", lines[i + 1]) for i in heads):
                out.append(f"{name}: no table with the header {self.header}")
            rows = self.rows(name)
            if not rows:
                out.append(f"{name}: no rows")
            for row in rows:
                c = cells(row)
                if len(c) != len(self.columns):
                    out.append(f"{name}: a row has {len(c)} cells, not {len(self.columns)}: {row[:60]}")
                    continue
                if not is_date(c[self.date]):
                    out.append(f'{name}: "{c[self.date]}" isn\'t a date (YYYY-MM-DD)')
                if c[self.status] not in self.statuses:
                    out.append(f'{name}: the status "{c[self.status]}" isn\'t one of {", ".join(self.statuses)}')
        return out

    def whole(self, only, target):
        """The log in one table. Links are written again so that they work from the folder `target`."""
        rows = [(name, r) for name in self.files for r in self.rows(name) if len(cells(r)) == len(self.columns)]
        if only:
            rows = [(n, r) for n, r in rows if cells(r)[self.status] in only]
        rows.sort(key=lambda x: cells(x[1])[self.date])   # a stable sort, so a day keeps its order

        def moved(m):
            link = m.group(1) or m.group(2)
            if re.match(r"[a-z][a-z0-9+.-]*:|#|/", link, re.I):
                return m.group(0)
            path, mark, rest = link.partition("#")
            new = os.path.relpath(os.path.join(self.folder, path), target).replace(os.sep, "/") + mark + rest
            return f"](<{new}>" if m.group(1) else f"]({new}"
        return "\n".join([self.header, self.rule] + [LINK.sub(moved, r) for _, r in rows])


def broken_links(root):
    """Links from any Markdown file under `root` to a file that isn't there. Addresses on the web aren't visited."""
    out = []
    for d, dirs, names in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x not in (".git", "node_modules"))
        for n in sorted(names):
            if not n.endswith(".md"):
                continue
            path = os.path.join(d, n)
            for m in LINK.finditer(INLINE_CODE.sub("", FENCE.sub("", read(path)))):
                link = m.group(1) or m.group(2)
                target = unquote(re.split(r"[?#]", link)[0])
                if not target or re.match(r"[a-z][a-z0-9+.-]*:|/", link, re.I):
                    continue
                if not os.path.exists(os.path.join(d, target)):
                    out.append(f"{os.path.relpath(path, root).replace(os.sep, '/')}: broken link {link}")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder", help="The folder with one Markdown file per idea")
    ap.add_argument("--check", action="store_true", help="Print what is wrong instead of the log, and exit 1 when something is")
    ap.add_argument("--links", metavar="FOLDER", help="With --check: also check the links in every Markdown file of this folder")
    ap.add_argument("--status", action="append", metavar="STATUS", help="Print only the ideas with this status (repeat for more)")
    ap.add_argument("--for-folder", metavar="FOLDER", help="Where the printed log will be saved, so its links work there. "
                                                           "Default: the folder above the ideas")
    ap.add_argument("--columns", default=COLUMNS, help=f"The table's columns; Date and Status have to be there. Default {COLUMNS}")
    ap.add_argument("--statuses", default=STATUSES, help=f"The statuses an idea can have. Default {STATUSES}")
    args = ap.parse_args()
    for folder in filter(None, (args.folder, args.links)):
        if not os.path.isdir(folder):
            print(f"No folder {folder}.", file=sys.stderr)
            return 2
    columns, statuses = ([x.strip() for x in v.split(",") if x.strip()] for v in (args.columns, args.statuses))
    if not {"Date", "Status"} <= set(columns):
        ap.error("--columns needs Date and Status")
    if set(args.status or []) - set(statuses):
        ap.error(f"--status is one of {', '.join(statuses)}")
    log = Log(args.folder, columns, statuses)
    if not args.check:
        print(log.whole(args.status, args.for_folder or os.path.join(args.folder, os.pardir)))
        return 0
    wrong = log.problems() + (broken_links(args.links) if args.links else [])
    if wrong:
        print("\n".join(wrong), file=sys.stderr)
        return 1
    print(f"{len(log.files)} files, all whole" + (f", and no broken links in {args.links}" if args.links else "") + ".")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
