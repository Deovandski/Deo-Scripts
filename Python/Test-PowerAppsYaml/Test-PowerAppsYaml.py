#!/usr/bin/env python3
"""Checks Power Apps canvas screens written as source YAML (.pa.yaml) before you paste them into Studio,
and reads the App checker results out of a saved app (.msapp).

Usage:
    python3 Test-PowerAppsYaml.py screens/
    python3 Test-PowerAppsYaml.py scrHome.pa.yaml scrEdit.pa.yaml --schema pa.schema.yaml
    python3 Test-PowerAppsYaml.py screens/ --solution ../New-DataverseSolution/example-solution.json
    python3 Test-PowerAppsYaml.py --msapp "My App.msapp"            # App checker errors
    python3 Test-PowerAppsYaml.py --msapp "My App.msapp" --all      # and its warnings and hints

Checks on .pa.yaml files (each holds screens under "Screens:", the format Studio pastes):
- Each file reads as YAML. With --schema (Microsoft's pa.yaml v3.0 schema) it is validated against it.
- Control names are unique across all the files: Studio renames a pasted duplicate (btnSave_1) and the
  formulas that use the name then point at the wrong control.
- Every formula starts with "=", and its strings, quoted names and brackets are closed.
- Control references: names that look like your controls (same lowercase start, such as prj in prjClose)
  must be controls that exist.
- Variables: a context variable read on a screen must be set with UpdateContext on that same screen
  (context variables belong to one screen); a global read must be Set somewhere; a collection must be
  filled with Collect or ClearCollect somewhere.

With --solution (a New-DataverseSolution JSON file), also:
- Quoted table names are tables in the solution (by plural display name) and choice values are options
  of their choice ('Order Status'.Shipped, and local choices as 'Status (Orders)').
- Columns written by logical name (demo_status) exist, and lookups aren't written that way: Studio
  accepts logical names for ordinary columns, but not for a lookup, which needs its display name.
- A lookup isn't compared with a record ('Project' = locProject): Studio refuses that. Compare IDs:
  'Project'.demo_projectid = locProject.demo_projectid.

Exit code 1 when anything is wrong (or, with --msapp, when the App checker found an error).

From a client's canvas app, whose screens are generated and checked before every paste.
"""
import argparse
import json
import os
import re
import sys
import zipfile

try:
    import yaml
except ImportError:
    sys.exit("Needs PyYAML: pip install pyyaml")


# ------------------------------------------------------------------ App checker results in an .msapp

def read_msapp(path, show_all):
    """Prints the App checker results that Studio saves inside an .msapp (AppCheckerResult.sarif)."""
    with zipfile.ZipFile(path) as z:
        # Entry names in an .msapp use backslashes.
        names = {n.replace("\\", "/"): n for n in z.namelist()}
        if "AppCheckerResult.sarif" not in names:
            sys.exit("%s has no AppCheckerResult.sarif. Open the app in Studio, run the App checker, save, and "
                     "download it again (File > Save as > This computer)." % path)
        sarif = json.loads(z.read(names["AppCheckerResult.sarif"]).decode("utf-8-sig"))
        screens = sorted(n[4:-8] for n in names if n.startswith("Src/") and n.endswith(".pa.yaml")
                         and not n[4:].startswith(("_", "App.")))
    errors, others = [], []
    for run in sarif.get("runs", []):
        rules = {r.get("id"): r for r in run.get("tool", {}).get("driver", {}).get("rules", [])}
        for res in run.get("results", []):
            rule = res.get("ruleId", "")
            where = ""
            snippet = ""
            for loc in res.get("locations", []):
                phys = loc.get("physicalLocation", {})
                where = phys.get("address", {}).get("fullyQualifiedName") or where
                snippet = phys.get("region", {}).get("snippet", {}).get("text", "") or snippet
                for ll in loc.get("logicalLocations", []):
                    where = where or ll.get("fullyQualifiedName", "")
            args = res.get("message", {}).get("arguments", [])
            text = describe(rule, args, rules.get(rule))
            entry = (where, rule, text, snippet)
            # Error rules are named app-Err...; everything else is a warning, hint or accessibility tip.
            (errors if "-Err" in rule else others).append(entry)
    print("%s: screens %s" % (os.path.basename(path), ", ".join(screens) or "(none)"))
    print("App checker: %d errors, %d warnings and hints" % (len(errors), len(others)))
    for title, items in (("ERRORS", errors), ("WARNINGS AND HINTS", others if show_all else [])):
        if not items:
            continue
        print("\n" + title)
        grouped = {}
        for where, rule, text, snippet in items:
            grouped.setdefault((where, text), []).append(snippet)
        for (where, text), snippets in sorted(grouped.items()):
            count = " (x%d)" % len(snippets) if len(snippets) > 1 else ""
            print("  %s: %s%s" % (where or "(app)", text, count))
    if others and not show_all:
        kinds = {}
        for _, rule, _, _ in others:
            kinds[rule] = kinds.get(rule, 0) + 1
        print("\nNot shown (use --all): " + ", ".join("%s x%d" % (k, v) for k, v in sorted(kinds.items())))
    return 1 if errors else 0


def describe(rule, args, rule_info):
    """A readable line for an App checker result: the rule's own text when the .sarif has it, else the rule id."""
    text = None
    if rule_info:
        fmt = rule_info.get("messageStrings", {}).get("issue", {}).get("text") or rule_info.get("shortDescription", {}).get("text")
        if fmt:
            try:
                text = re.sub(r"\{(\d+)\}", lambda m: str(args[int(m.group(1))]) if int(m.group(1)) < len(args) else m.group(0), fmt)
            except (ValueError, IndexError):
                text = fmt
    if not text:
        name = rule.replace("app-", "").replace("acc-", "accessibility: ")
        text = name + (" (" + ", ".join(str(a) for a in args) + ")" if args else "")
    return text


# ------------------------------------------------------------------ .pa.yaml checks

def strip_strings(formula):
    """The formula with its string literals emptied, or None if a string isn't closed."""
    out, i = [], 0
    while i < len(formula):
        ch = formula[i]
        if ch == '"':
            j = i + 1
            while j < len(formula):
                if formula[j] == '"' and formula[j + 1:j + 2] == '"':
                    j += 2
                    continue
                if formula[j] == '"':
                    break
                j += 1
            if j >= len(formula):
                return None
            out.append('""')
            i = j + 1
        elif formula.startswith("//", i):
            while i < len(formula) and formula[i] != "\n":
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def balanced(code):
    pairs = {")": "(", "]": "[", "}": "{"}
    stack, quoted = [], False
    for ch in code:
        if ch == "'":
            quoted = not quoted
        elif quoted:
            continue
        elif ch in "([{":
            stack.append(ch)
        elif ch in ")]}":
            if not stack or stack.pop() != pairs[ch]:
                return False
    return not stack and not quoted


def walk(children, out, screen):
    for item in children or []:
        if not isinstance(item, dict) or len(item) != 1:
            continue
        (name, body), = item.items()
        out.append((name, body or {}, screen))
        walk((body or {}).get("Children"), out, screen)


def prefix_of(name):
    m = re.match(r"[a-z]+", name)
    return m.group(0) if m and m.group(0) != name else None


def load_solution(path):
    sol = json.load(open(path, encoding="utf-8"))
    prefix = (sol.get("publisher") or {}).get("prefix", "")
    tables = {t["pluralName"] for t in sol.get("tables", [])}
    columns, lookups, lookup_logical = set(), set(), set()
    choices = {c["displayName"]: set(c["options"]) for c in sol.get("choices", [])}
    for t in sol.get("tables", []):
        columns.add(t["schemaName"].lower() + "id")
        columns.add(t["primaryName"]["schemaName"].lower())
        for c in t.get("columns", []):
            columns.add(c["schemaName"].lower())
            if c["type"] == "lookup":
                lookups.add(c["displayName"])
                lookup_logical.add(c["schemaName"].lower())
            if c["type"] == "localchoice":
                choices["%s (%s)" % (c["displayName"], t["pluralName"])] = set(c["options"])
    return {"prefix": prefix, "tables": tables, "columns": columns, "lookups": lookups,
            "lookup_logical": lookup_logical, "choices": choices}


def check_files(paths, schema, solution):
    problems = []
    controls, screens = [], {}
    for path in paths:
        try:
            doc = yaml.safe_load(open(path, encoding="utf-8-sig"))
        except yaml.YAMLError as ex:
            hint = ""
            if "mapping values are not allowed" in str(ex):
                hint = (" (a formula with \": \" or \" #\" in it, such as =UpdateContext({locX: 1}), must be a block:"
                        " Property: |- with the formula on the next line)")
            problems.append("%s: not valid YAML%s: %s" % (path, hint, ex))
            continue
        if schema is not None:
            import jsonschema
            # No check_schema(): one unrelated pattern in Microsoft's schema isn't valid regex for Python.
            for ex in jsonschema.Draft7Validator(schema).iter_errors(doc):
                problems.append("%s: schema: %s at %s" % (path, ex.message[:200], "/".join(str(x) for x in ex.absolute_path)))
        if not isinstance(doc, dict) or not isinstance(doc.get("Screens"), dict):
            problems.append("%s: no Screens: at the top; Studio pastes a screen only from that form" % path)
            continue
        for sname, sbody in doc["Screens"].items():
            sbody = sbody or {}
            if sname in screens:
                problems.append("%s: screen %s is also in %s" % (path, sname, screens[sname][0]))
            screens[sname] = (path, sbody)
            controls.append((sname, {"Properties": sbody.get("Properties") or {}}, sname))
            walk(sbody.get("Children"), controls, sname)

    names = [n for n, _, _ in controls if n not in screens]
    for n in sorted({n for n in names if names.count(n) > 1}):
        problems.append("control %s is used more than once; Studio would rename the copy" % n)
    defined = set(names) | set(screens)
    control_prefixes = {p for p in (prefix_of(n) for n in defined) if p}

    context_set, context_used = {}, {}
    globals_set, globals_used, coll_set, coll_used = set(), set(), set(), set()
    var_reads = []
    for cname, body, sname in controls:
        for prop, value in (body.get("Properties") or {}).items():
            where = "%s.%s" % (cname, prop)
            if not isinstance(value, str) or not value.startswith("="):
                problems.append("%s: not a formula (should start with =): %r" % (where, str(value)[:40]))
                continue
            code = strip_strings(value[1:])
            if code is None:
                problems.append("%s: a string isn't closed" % where)
                continue
            if not balanced(code):
                problems.append("%s: brackets or quoted names don't close" % where)
            bare = re.sub(r"'[^']*'", "''", code)
            if control_prefixes:
                pat = r"\b((?:%s)[A-Z]\w*)\b" % "|".join(sorted(control_prefixes))
                for tok in re.findall(pat, bare):
                    if tok not in defined:
                        problems.append("%s: no control called %s" % (where, tok))
            for blk in re.findall(r"UpdateContext\(\{(.*?)\}\)", bare, re.S):
                for tok in re.findall(r"(?:^|[,{\s])([A-Za-z_]\w*)\s*:", blk):
                    context_set.setdefault(sname, set()).add(tok)
            var_reads.append((sname, bare))
            globals_set.update(re.findall(r"\bSet\(\s*([A-Za-z_]\w*)\s*,", bare))
            coll_set.update(re.findall(r"\b(?:Clear)?Collect\(\s*([A-Za-z_]\w*)\s*,", bare))
            if solution:
                check_solution(where, code, bare, solution, problems)

    # Variables: names that share a start (loc, gbl, col) with ones the files set.
    ctx_prefixes = {p for s in context_set.values() for p in (prefix_of(v) for v in s) if p}
    glob_prefixes = {p for p in (prefix_of(v) for v in globals_set) if p}
    coll_prefixes = {p for p in (prefix_of(v) for v in coll_set) if p}
    for sname, bare in var_reads:
        for p in ctx_prefixes - glob_prefixes - coll_prefixes - control_prefixes:
            for tok in re.findall(r"\b(%s[A-Z]\w*)\b" % p, bare):
                context_used.setdefault(sname, set()).add(tok)
        for p in glob_prefixes - control_prefixes:
            globals_used.update(re.findall(r"\b(%s[A-Z]\w*)\b" % p, bare))
        for p in coll_prefixes - control_prefixes:
            coll_used.update(re.findall(r"\b(%s[A-Z]\w*)\b" % p, bare))
    for sname, used in sorted(context_used.items()):
        missing = used - context_set.get(sname, set())
        if missing:
            problems.append("%s: context variables read but never set on this screen: %s" % (sname, ", ".join(sorted(missing))))
    if globals_used - globals_set:
        problems.append("globals read but never Set: " + ", ".join(sorted(globals_used - globals_set)))
    if coll_used - coll_set:
        problems.append("collections read but never filled: " + ", ".join(sorted(coll_used - coll_set)))

    print("screens %d, controls %d" % (len(screens), len(names)))
    types = sorted({b.get("Control", "") for n, b, _ in controls if n not in screens})
    print("control types: " + ", ".join(t for t in types if t))
    return problems


def check_solution(where, code, bare, sol, problems):
    for m in re.finditer(r"'([^']+)'", code):
        name = m.group(1)
        if m.start() > 0 and code[m.start() - 1] in ".@[":
            continue  # an option label or a disambiguated name, checked with its choice below
        if name in sol["tables"] or name in sol["lookups"]:
            continue
        if name in sol["choices"]:
            opt = re.match(r"\.(?:'([^']+)'|([A-Za-z_]\w*))", code[m.end():])
            label = opt and (opt.group(1) or opt.group(2))
            if label and label not in sol["choices"][name]:
                problems.append("%s: choice '%s' has no option %s" % (where, name, label))
    for m in re.finditer(r"\[@'([^']+)'\]\.(\w+)", code):
        if m.group(1) in sol["choices"] and m.group(2) not in sol["choices"][m.group(1)]:
            problems.append("%s: choice '%s' has no option %s" % (where, m.group(1), m.group(2)))
    if sol["prefix"]:
        for tok in re.findall(r"(?<!Environment\.)\b(%s_\w+)\b" % re.escape(sol["prefix"]), bare):
            if tok not in sol["columns"]:
                problems.append("%s: no column %s in the solution" % (where, tok))
            elif tok in sol["lookup_logical"]:
                problems.append("%s: lookup %s written by its logical name; Studio needs its display name" % (where, tok))
    for m in re.finditer(r"'([^']+)'\s*(?:=|<>)\s*([A-Za-z_]\w*)\b(?!\s*\.)", code):
        if m.group(1) in sol["lookups"]:
            problems.append("%s: lookup '%s' compared with a record; Studio refuses that, so compare IDs" % (where, m.group(1)))


def main():
    ap = argparse.ArgumentParser(description="Check Power Apps .pa.yaml screens, or read an .msapp's App checker results.")
    ap.add_argument("paths", nargs="*", help=".pa.yaml files, or folders holding them")
    ap.add_argument("--schema", help="Microsoft's pa.yaml schema (pa.schema.yaml) to validate against; needs jsonschema")
    ap.add_argument("--solution", help="a New-DataverseSolution JSON file, for table, column, lookup and choice checks")
    ap.add_argument("--msapp", help="an app saved from Studio (File > Save as > This computer): print its App checker results")
    ap.add_argument("--all", action="store_true", help="with --msapp, also list warnings, hints and accessibility tips")
    a = ap.parse_args()

    if a.msapp:
        sys.exit(read_msapp(a.msapp, a.all))
    if not a.paths:
        ap.error("give .pa.yaml files or folders, or --msapp")
    files = []
    for p in a.paths:
        if os.path.isdir(p):
            files += sorted(os.path.join(p, f) for f in os.listdir(p) if f.endswith(".pa.yaml"))
        else:
            files.append(p)
    if not files:
        sys.exit("No .pa.yaml files found.")
    schema = None
    if a.schema:
        try:
            import jsonschema  # noqa: F401
        except ImportError:
            sys.exit("--schema needs jsonschema: pip install jsonschema")
        schema = yaml.safe_load(open(a.schema, encoding="utf-8"))
    solution = load_solution(a.solution) if a.solution else None
    problems = check_files(files, schema, solution)
    print("PROBLEMS: " + ("none" if not problems else "%d\n  " % len(problems) + "\n  ".join(problems)))
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    main()
