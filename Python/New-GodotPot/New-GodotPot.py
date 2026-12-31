#!/usr/bin/env python3
"""Writes a gettext template (.pot) of every translatable string in a Godot 4 game, ready for .po translations.

Usage:
    python3 New-GodotPot.py --project game                                # writes game/i18n/messages.pot
    python3 New-GodotPot.py --project game --json "data/items.json:items[].name"
    python3 New-GodotPot.py --project game --check                        # CI: exit 1 if the POT is out of date

What it collects:
- From every .gd script under the project (or --scripts): the string literal in
  tr("..."), tr_n("...", "...", n), TranslationServer.translate("...") and
  translate_plural("...", "...", n). Strings built at run time can't be found,
  so always pass tr() a literal and format afterwards: tr("Caught %d") % n.
- From JSON data files, the fields your game passes to tr(), named with --json
  rules: FILE:PATH, where FILE is relative to the project and PATH walks into
  the JSON with dots, [] for "every item of a list" and * for "every value of
  an object":
      data/fish.json:fish[].name            the name of every fish
      data/fish.json:fish[].description     ... and its description
      data/inns.json:names.*.*              every value two levels down
  Rules can also go in a file, one per line, with --json-rules FILE.

The POT is sorted by the English text (not by script) and lists only file
names, not line numbers, so two branches that add strings rarely conflict in
it, and it has no creation date, so it only changes when the strings do.
Godot reads .po files natively: put translations in <project>/i18n/<lang>.po
(msgmerge or Poedit updates them from this file and keeps what's translated).

Ported from Sinoi the Fisherman (Deovandski/Sinoi-the-fisherman: tools/game_pot.py, issue #2).
"""
import argparse
import json
import pathlib
import re
import sys

LIT = r'"((?:[^"\\\n]|\\.)*)"'
CALLS = [
    (re.compile(r"\btr\(\s*" + LIT + r"\s*\)"), False),
    (re.compile(r"\bTranslationServer\.translate\(\s*" + LIT + r"\s*\)"), False),
    (re.compile(r"\btr_n\(\s*" + LIT + r"\s*,\s*" + LIT), True),
    (re.compile(r"\bTranslationServer\.translate_plural\(\s*" + LIT + r"\s*,\s*" + LIT), True),
]
FORMAT = re.compile(r"%[-+ #0]*\d*(?:\.\d+)?[dsfiuxXcoe]")


def po_escape(text):
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")


def walk_json(value, steps, trail=""):
    """Yield (where, string) for every string the path reaches."""
    if not steps:
        if isinstance(value, str) and value:
            yield trail, value
        return
    step, rest = steps[0], steps[1:]
    if step.endswith("[]"):
        key = step[:-2]
        if key:
            value = value.get(key) if isinstance(value, dict) else None
            trail = f"{trail}.{key}" if trail else key
        if isinstance(value, list):
            for i, item in enumerate(value):
                label = item.get("id", i) if isinstance(item, dict) else i
                yield from walk_json(item, rest, f"{trail}[{label}]")
    elif step == "*":
        if isinstance(value, dict):
            for k, v in value.items():
                yield from walk_json(v, rest, f"{trail}.{k}" if trail else k)
    elif isinstance(value, dict) and step in value:
        yield from walk_json(value[step], rest, f"{trail}.{step}" if trail else step)


def collect(project, scripts, rules):
    """(msgid, plural or None) -> list of reference lines. msgids are PO-escaped."""
    found = {}

    def add(msgid, plural, ref):
        if msgid:
            refs = found.setdefault((msgid, plural), [])
            if ref not in refs:
                refs.append(ref)

    for path in sorted(scripts.rglob("*.gd")):
        if any(part in (".godot", "addons") for part in path.relative_to(project).parts):
            continue
        rel = path.relative_to(project).as_posix()
        for line in path.read_text(encoding="utf-8").split("\n"):
            if line.lstrip().startswith("#"):
                continue
            for pattern, plural in CALLS:
                for m in pattern.finditer(line):
                    # GDScript and gettext escape strings the same way (\n, \", \\), so the literal is the msgid.
                    add(m.group(1), m.group(2) if plural else None, f"#: {rel}")

    for rule in rules:
        file, _, path = rule.partition(":")
        if not path:
            sys.exit(f'--json rule "{rule}" needs FILE:PATH, like data/fish.json:fish[].name')
        target = project / file
        if not target.is_file():
            sys.exit(f"--json rule \"{rule}\": {target} doesn't exist")
        data = json.loads(target.read_text(encoding="utf-8"))
        steps = [s for s in re.split(r"\.(?![^\[]*\])", path) if s]
        hits = list(walk_json(data, steps))
        if not hits:
            print(f'warning: --json rule "{rule}" found no strings', file=sys.stderr)
        for where, text in hits:
            add(po_escape(text), None, f"#. {file}: {where}")
    return found


def sort_key(item):
    (msgid, plural), _ = item
    bare = msgid.lstrip("<>%+-*.( \\\"'")
    return (bare.casefold(), msgid, plural or "")


def render(found, name):
    out = [
        f"# {name}: every translatable string of the game, in English.",
        "# Generated by New-GodotPot.py; don't edit by hand.",
        'msgid ""',
        'msgstr ""',
        f'"Project-Id-Version: {po_escape(name)}\\n"',
        '"MIME-Version: 1.0\\n"',
        '"Content-Type: text/plain; charset=UTF-8\\n"',
        '"Content-Transfer-Encoding: 8bit\\n"',
        "",
    ]
    for (msgid, plural), refs in sorted(found.items(), key=sort_key):
        out += [r for r in refs if r.startswith("#.")]
        out += [r for r in refs if r.startswith("#:")]
        if FORMAT.search(msgid):
            out.append("#, c-format")
        out.append(f'msgid "{msgid}"')
        if plural is None:
            out.append('msgstr ""')
        else:
            out += [f'msgid_plural "{plural}"', 'msgstr[0] ""', 'msgstr[1] ""']
        out.append("")
    return "\n".join(out)


def project_name(project):
    f = project / "project.godot"
    if f.is_file():
        m = re.search(r'^config/name="([^"]*)"', f.read_text(encoding="utf-8"), re.M)
        if m:
            return m.group(1)
    return project.resolve().name


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--project", default=".", help="The Godot project folder (holds project.godot). Default: the current folder")
    ap.add_argument("--scripts", help="Folder to search for .gd files. Default: the whole project (without .godot/ and addons/)")
    ap.add_argument("--out", help="The .pot file. Default: <project>/i18n/messages.pot")
    ap.add_argument("--json", action="append", default=[], metavar="FILE:PATH", help="JSON strings to include (repeatable)")
    ap.add_argument("--json-rules", help="A text file with one FILE:PATH rule per line (# for comments)")
    ap.add_argument("--check", action="store_true", help="Write nothing; exit 1 if the .pot is out of date")
    args = ap.parse_args()

    project = pathlib.Path(args.project)
    if not project.is_dir():
        sys.exit(f"No such folder: {project}")
    scripts = pathlib.Path(args.scripts) if args.scripts else project
    out = pathlib.Path(args.out) if args.out else project / "i18n" / "messages.pot"
    rules = list(args.json)
    if args.json_rules:
        for line in pathlib.Path(args.json_rules).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                rules.append(line)

    found = collect(project, scripts, rules)
    text = render(found, project_name(project))
    old = out.read_text(encoding="utf-8") if out.exists() else ""
    if args.check:
        if text != old:
            print(f"{out} is out of date: run New-GodotPot.py and commit it.")
            return 1
        print(f"{out} is up to date ({len(found)} strings)")
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    print(f"wrote {out}: {len(found)} strings")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
