#!/usr/bin/env python3
"""Runs a Godot 4 project's own headless tests side by side: a different one on every core, each with a user folder of its own.

    python3 Test-GodotProject.py                      # every test, as many at once as the machine has cores
    python3 Test-GodotProject.py inventory save       # only those with one of these words in their name
    python3 Test-GodotProject.py --shard 2/4          # the second of four even parts, for four build machines
    python3 Test-GodotProject.py --list               # what would run, longest first
    python3 Test-GodotProject.py --check              # is every test scene in suite.json?

Every test_*.gd in the tests folder (and the folders in it) runs by itself, with no list to keep. A test scene (.tscn)
needs a line in suite.json, next to the tests, with the words it prints when it passes. The file is optional without them.

A test passes when it exits with 0, prints its words (if it has any) and logs no script error on the way.

Godot's clock is a fixed one here (--fixed-fps 60): each frame counts as 1/60 s however long it took. So nothing waits for
the real clock, and a busy machine can't change a result. A test that reads the real clock says "clock": "real".

Needs Python 3.8 or newer and Godot 4; nothing to install. README.md says the rest.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

PATTERN = "test_*.gd"   # the test scripts that run by themselves
# What Godot logs while it still exits with 0. Each one fails the test.
ERRORS = re.compile(r"SCRIPT ERROR|Parse Error|String formatting error|Lambda capture at index")
USUAL = 3               # seconds a test takes when suite.json doesn't say
KNOWN = {"_about", "scripts", "scenes", "by_hand"}
KNOWN_RUN = {"script", "scene", "ok", "args", "each", "seconds", "clock"}


def stop(words):
    sys.exit("Test-GodotProject: " + words)


def find_project(given):
    if given:
        if not (Path(given) / "project.godot").is_file():
            stop(f"no project.godot in {given}")
        return Path(given).resolve()
    found = [p.parent for p in [Path("project.godot"), *sorted(Path(".").glob("*/project.godot"))] if p.is_file()]
    if not found:
        stop("no project.godot here or one folder down (say where with --project)")
    if len(found) > 1 and found[0] != Path("."):
        stop("more than one project here, pick one with --project: " + ", ".join(map(str, found)))
    return found[0].resolve()


def find_godot(given):
    home = Path.home() / "godot"   # where Get-GodotVerified puts it
    for g in (given, os.environ.get("GODOT")):
        if g:
            exe = shutil.which(g)
            return exe or stop(f"no Godot at {g}")
    for g in (home / "godot", home / "godot_console.exe", home / "Godot.app/Contents/MacOS/Godot"):
        if g.is_file():
            return str(g)
    return shutil.which("godot") or stop("no Godot found (pass --godot, set GODOT or put godot on your PATH)")


class Suite:
    """The tests in the folder, and what suite.json says about them."""

    def __init__(self, project, tests, file):
        self.project, self.tests = project, (project / tests).resolve()
        if not self.tests.is_dir():
            stop(f"no folder {tests} in {project} (say where the tests are with --tests)")
        if self.tests != project and project not in self.tests.parents:
            stop(f"{tests} is outside the project: Godot can't open it")
        self.file = Path(file) if file else self.tests / "suite.json"
        data = {}
        if self.file.is_file():
            try:
                data = json.loads(self.file.read_text(encoding="utf-8"))
            except ValueError as e:
                stop(f"{self.file} isn't whole: {e}")
        elif file:
            stop(f"no file {file}")
        unknown = [*(set(data) - KNOWN), *(k for kind in ("scripts", "scenes") for r in data.get(kind, []) for k in set(r) - KNOWN_RUN)]
        if unknown:
            stop(f"{self.file} has words it doesn't know: {', '.join(sorted(set(unknown)))}")
        self.scripts, self.scenes, self.by_hand = (data.get(k, []) for k in ("scripts", "scenes", "by_hand"))
        for kind, rows in (("script", self.scripts), ("scene", self.scenes)):
            for r in rows:
                if kind not in r or r.get("clock", "fixed") not in ("fixed", "real"):
                    stop(f'{self.file}: {json.dumps(r, ensure_ascii=False)} needs a "{kind}", and a "clock" is "fixed" or "real"')

    def names(self, pattern):
        """The files' names without the ending, with the folder they're in: battle/test_sword."""
        return sorted(f.relative_to(self.tests).with_suffix("").as_posix() for f in self.tests.rglob(pattern))

    def runs(self):
        """One dictionary a run, longest first."""
        listed = {r["script"] for r in self.scripts}
        rows = [*self.scripts, *({"script": n} for n in self.names(PATTERN) if n not in listed | set(self.by_hand)), *self.scenes]
        folder = self.tests.relative_to(self.project).as_posix()
        res = "res://" if folder == "." else f"res://{folder}/"
        runs = []
        for r in rows:
            for one in r.get("each", [None]):   # a run for each, so they can go side by side
                name = r.get("script") or r.get("scene")
                more = [str(a) for a in [*r.get("args", []), *([] if one is None else [one])]]
                what = ["-s", f"{res}{name}.gd"] if "script" in r else [f"{res}{name}.tscn"]
                runs.append({"name": " ".join([name, *more]), "file": name, "args": [*what, *(["--", *more] if more else [])],
                             "ok": r.get("ok", ""), "seconds": r.get("seconds", USUAL), "clock": r.get("clock", "fixed")})
        return sorted(runs, key=lambda r: (-r["seconds"], r["name"]))

    def check(self):
        scripts, scenes, by_hand = {r["script"] for r in self.scripts}, {r["scene"] for r in self.scenes}, set(self.by_hand)
        gd, tscn = set(self.names("*.gd")), set(self.names("*.tscn"))
        bad = [f'{n}.tscn is in no list: add it to "scenes", or to "by_hand" if nothing should run it' for n in sorted(tscn - scenes - by_hand)]
        bad += [f"{n}.gd is listed, but it isn't there" for n in sorted(scripts - gd)]
        bad += [f"{n}.tscn is listed, but it isn't there" for n in sorted(scenes - tscn)]
        bad += [f'{n} is in "by_hand", but it isn\'t there' for n in sorted(by_hand - gd - tscn)]
        bad += [f'{n} is in "by_hand" and in another list' for n in sorted(by_hand & (scripts | scenes))]
        if bad:
            sys.exit(f"{self.file}:\n  " + "\n  ".join(bad))
        print(f"{len(self.runs())} runs: {len(set(self.names(PATTERN)) - by_hand | scripts)} test scripts and "
              f"{len(scenes)} scenes. {len(by_hand)} only by hand.")


def part(runs, which, of):
    """The longest first, each to the part with the least to do so far. The same tests always give the same parts."""
    parts = [[0.0, []] for _ in range(of)]
    for r in runs:
        least = min(parts, key=lambda p: p[0])
        least[0] += r["seconds"]
        least[1].append(r)
    return parts[which - 1][1]


def bring_in(exe, project):
    """Godot has to import a project once before its tests can use pictures, sounds and class names."""
    print("Importing the project (first time, or --import)", flush=True)
    done = subprocess.run([exe, "--headless", "--path", str(project), "--import"], stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if done.returncode or not (project / ".godot").is_dir():
        stop("the import failed:\n" + done.stdout.decode("utf-8", "replace"))


def play(exe, project, run, longest):
    home = tempfile.mkdtemp(prefix="godot-test-")   # a user:// of its own, so tests side by side never meet each other's saves
    env = {**os.environ, "XDG_DATA_HOME": home, "XDG_CONFIG_HOME": home, "APPDATA": home}
    if sys.platform == "darwin":
        env["HOME"] = home                          # on a Mac, Godot looks nowhere else
    clock = ["--fixed-fps", "60"] if run["clock"] == "fixed" else []
    start = time.monotonic()
    try:
        done = subprocess.run([exe, "--headless", *clock, "--path", str(project), *run["args"]], env=env, timeout=longest,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out, code = done.stdout, done.returncode
    except subprocess.TimeoutExpired as e:
        out, code = e.stdout or b"", None
    finally:
        shutil.rmtree(home, ignore_errors=True)
    out = out.decode("utf-8", "replace").replace("\r\n", "\n")
    why = []
    if code is None:
        why.append(f"still running after {longest} s")
    elif code != 0:
        why.append(f"exit code {code}")
    if run["ok"] and run["ok"] not in out:
        why.append(f'never printed "{run["ok"]}"')
    if ERRORS.search(out):
        why.append("logged an error")
    return {**run, "took": time.monotonic() - start, "out": out, "why": ", ".join(why)}


def write_junit(path, project, results):
    """One testcase a run, in the XML that build servers and badges read."""
    title = re.search(r'^config/name="(.*)"$', (project / "project.godot").read_text(encoding="utf-8"), re.M)
    root = ET.Element("testsuite", name=title[1] if title else project.name, tests=str(len(results)),
                      failures=str(sum(bool(r["why"]) for r in results)))
    for r in sorted(results, key=lambda r: r["name"]):
        case = ET.SubElement(root, "testcase", classname="godot", name=r["name"], time=f"{r['took']:.1f}")
        if r["why"]:
            ET.SubElement(case, "failure", message=r["why"])
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("names", nargs="*", help="only the tests with one of these in their name")
    ap.add_argument("--project", help="the folder of project.godot (default: this one, or the only one a folder down)")
    ap.add_argument("--tests", default="tests", help="the tests' folder in the project (default: tests)")
    ap.add_argument("--suite", help="the list of test scenes (default: suite.json in the tests' folder, if it's there)")
    ap.add_argument("--godot", help="the Godot program (default: $GODOT, then ~/godot, then godot on your PATH)")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 1, help="how many at once (default: the number of cores)")
    ap.add_argument("--shard", help="one part of several, such as 2/4")
    ap.add_argument("--timeout", type=int, default=600, help="seconds before a test counts as stuck (default: 600)")
    ap.add_argument("--import", dest="again", action="store_true", help="import the project first, even if it was before")
    ap.add_argument("--logs", help="keep what each test printed in this folder")
    ap.add_argument("--junit", help="write the results to this file, as JUnit XML")
    ap.add_argument("--list", action="store_true", help="say what would run, and stop")
    ap.add_argument("--check", action="store_true", help="check that every test scene is listed, and stop")
    a = ap.parse_args()

    project = find_project(a.project)
    suite = Suite(project, a.tests, a.suite)
    if a.check:
        return suite.check()
    runs = [r for r in suite.runs() if not a.names or any(n in r["name"] for n in a.names)]
    if not runs:
        stop("no test has that in its name" if a.names else f"no {PATTERN} in {suite.tests}, and no scene in suite.json")
    if a.shard:
        m = re.fullmatch(r"(\d+)/(\d+)", a.shard)
        if not m or not 1 <= int(m[1]) <= int(m[2]):
            stop("--shard is one part of several, such as 2/4")
        runs = part(runs, int(m[1]), int(m[2]))
    if a.list:
        print("\n".join(f"{r['seconds']:>4} s  {r['name']}" for r in runs))
        return print(f"{len(runs)} runs, about {sum(r['seconds'] for r in runs)} s one after another")

    exe = find_godot(a.godot)
    if a.again or not (project / ".godot").is_dir():
        bring_in(exe, project)
    start, results = time.monotonic(), []
    print(f"{len(runs)} runs, {a.jobs} at once", flush=True)
    with ThreadPoolExecutor(max(1, a.jobs)) as pool:
        for job in as_completed([pool.submit(play, exe, project, r, a.timeout) for r in runs]):
            r = job.result()
            results.append(r)
            print(f"{'FAIL' if r['why'] else 'ok  '} {r['took']:6.1f} s  {r['name']}" + (f": {r['why']}" if r["why"] else ""), flush=True)
            if a.logs:
                Path(a.logs).mkdir(parents=True, exist_ok=True)
                (Path(a.logs) / (re.sub(r"\W+", "_", r["name"]) + ".log")).write_text(r["out"], encoding="utf-8")
    if a.junit:
        write_junit(a.junit, project, results)
    failed = [r for r in results if r["why"]]
    for r in failed:
        print(f"\n===== {r['name']}: {r['why']} =====\n{r['out']}")
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print(f"::error title={r['name']}::{r['why']} (its output is above)")
    print(f"\n{len(runs) - len(failed)} of {len(runs)} passed in {time.monotonic() - start:.0f} s "
          f"({sum(r['took'] for r in results):.0f} s one after another)", flush=True)
    if failed:
        sys.exit("Failed: " + ", ".join(r["name"] for r in failed) + "\nTo run only those: add "
                 + " ".join(sorted({r["file"] for r in failed})))


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding otherwise
        stream.reconfigure(encoding="utf-8", errors="replace")
    main()
