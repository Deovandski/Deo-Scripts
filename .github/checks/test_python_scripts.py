"""Runs every Python script for real, on small made-up files, on Linux, Windows and macOS (.github/workflows/checks.yml).

    python3 -m pip install -r .github/checks/requirements.txt
    python3 -m unittest discover -s .github/checks -v

The made-up files hold Japanese, Arabic and emoji on purpose: Windows reads and prints text in an old encoding unless a
script says otherwise. Not run for real: Capture-GodotScreens and Test-GodotWebDeploy (they need Godot or Chrome), and
what only happens on GitHub or in Power Apps. Test-GodotProject runs with a stand-in for Godot.
"""
import base64
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
PYTHON = ROOT / "Python"
WORDS = "Café, 海, بحر, 🐟"
PIXEL = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<meta name="description" content="{words}"><link rel="canonical" href="https://example.com/site{path}">
<link rel="stylesheet" href="/site/style.css"></head>
<body><main><h1>{title}</h1><p>{words}</p><img src="/site/_astro/used.png" alt="{words}">
<a href="/site/about/">About</a> <a href="https://example.org/">Elsewhere</a></main></body></html>
"""
# Stands in for Godot: a test file here is a list of things to do ("say", "log", "save", "wait", "quit"), not GDScript.
GODOT = """import os, pathlib, sys, time
args = sys.argv[1:]
project = pathlib.Path(args[args.index("--path") + 1])
if "--import" in args:
    (project / ".godot").mkdir()
    sys.exit(0)
def say(words):
    sys.stdout.buffer.write((words + "\\n").encode("utf-8"))
    sys.stdout.buffer.flush()
say("clock: " + ("fixed" if "--fixed-fps" in args else "real"))
say("words: " + " ".join(args[args.index("--") + 1:] if "--" in args else []))
home = {"win32": "APPDATA", "darwin": "HOME"}.get(sys.platform, "XDG_DATA_HOME")
save = pathlib.Path(os.environ[home]) / "save"
file = next(a for a in args if a.startswith("res://"))[len("res://"):]
for line in (project / file).read_text(encoding="utf-8").splitlines():
    do, _, what = line.partition(" ")
    if do == "say":
        say(what)
    elif do == "save":
        if save.exists():
            sys.exit(9)
        save.write_text("x")
    elif do == "wait":
        time.sleep(float(what))
    elif do == "quit":
        sys.exit(int(what))
"""


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="deo-scripts-")).resolve()
        self.addCleanup(self.wipe)

    def wipe(self):
        for d, _, names in os.walk(self.dir):   # git marks its files read-only, and Windows won't delete those
            for n in names:
                os.chmod(os.path.join(d, n), stat.S_IWRITE | stat.S_IREAD)
        shutil.rmtree(self.dir)

    def run_script(self, name, *args, cwd=None, code=0, err=False):
        """Runs a script as a person would, with its output going to a file or a pipe. Gives back what it printed, or
        with err=True its error messages."""
        env = {k: v for k, v in os.environ.items()   # as on somebody's own computer, not in GitHub Actions
               if k not in ("PYTHONUTF8", "PYTHONIOENCODING") and not k.startswith("GITHUB_")}
        run = subprocess.run([sys.executable, str(PYTHON / name / f"{name}.py"), *map(str, args)],
                             cwd=cwd or self.dir, env=env, capture_output=True)
        said = run.stdout.decode("utf-8", "replace") + run.stderr.decode("utf-8", "replace")
        self.assertEqual(run.returncode, code, f"{name} {' '.join(map(str, args))}\n{said}")
        return (run.stderr if err else run.stdout).decode("utf-8").replace("\r\n", "\n")

    def file(self, path, text):
        full = self.dir / path
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
        return full

    def read(self, path):
        return (self.dir / path).read_bytes().decode("utf-8")

    def git(self, *args, cwd=None):
        return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", "-c", "core.autocrlf=false",
                               "-c", "commit.gpgsign=false", *args], cwd=cwd or self.dir, capture_output=True, check=True
                              ).stdout.decode("utf-8").strip()

    def repo(self, folder="."):
        where = self.dir / folder
        where.mkdir(parents=True, exist_ok=True)
        self.git("init", "--quiet", "--initial-branch=main", cwd=where)
        return where

    def site(self):
        self.file("site/index.html", PAGE.format(title="Home", words=WORDS, path="/"))
        self.file("site/about/index.html", PAGE.format(title="About", words=WORDS, path="/about/"))
        self.file("site/style.css", "body { color: #123 }")
        self.file("site/_astro/used.png", PIXEL)
        self.file("site/_astro/unused.png", PIXEL)
        return self.dir / "site"

    def photo(self, name, kind, gps=True, size=(64, 48), turned=None):
        from PIL import Image
        exif = Image.Exif()
        exif[0x0110] = "Camera"
        exif[0x0132] = "2026:12:31 10:00:00"
        if turned:
            exif[0x0112] = turned
        if gps:
            exif.get_ifd(0x8825).update({1: "N", 2: (44.0, 58.0, 0.0), 3: "W", 4: (93.0, 16.0, 0.0)})
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.effect_noise(size, 60).convert("RGB").save(path, kind, quality=97, exif=exif.tobytes())
        return path


class EveryScript(Case):
    def test_help(self):
        for script in sorted(PYTHON.glob("*/*-*.py")):
            with self.subTest(script.stem):
                self.assertIn("usage:", self.run_script(script.stem, "--help"))


class Websites(Case):
    def test_add_web_app_install(self):
        from PIL import Image
        self.site()
        Image.new("RGBA", (600, 600), "#c08040").save(self.dir / "logo.png")
        config = json.loads((PYTHON / "Add-WebAppInstall/example-webapp.json").read_text(encoding="utf-8"))
        config.update(base="/site", description=WORDS, logo="logo.png", shortcuts=[], extra_files=[])
        self.file("webapp.json", json.dumps(config))
        self.run_script("Add-WebAppInstall", "site", "--config", "webapp.json", "--inject")
        manifest = next(p for p in (self.dir / "site").iterdir() if p.name.endswith((".webmanifest", "manifest.json")))
        self.assertEqual(json.loads(manifest.read_text(encoding="utf-8"))["description"], WORDS)
        self.assertIn("manifest", self.read("site/index.html"))
        self.assertIn(WORDS, self.read("site/index.html"))

    def test_build_site_translations(self):
        shutil.copytree(PYTHON / "Build-SiteTranslations/example", self.dir / "example")
        self.assertIn("%", self.run_script("Build-SiteTranslations", "example/i18n.json", "status"))
        self.run_script("Build-SiteTranslations", "example/i18n.json", "build")
        self.assertIn('dir="rtl"', self.read("example/out/ar-XB/index.html"))
        before = (self.dir / "example/i18n/ar-XB/pages/home.json").read_bytes()
        self.run_script("Build-SiteTranslations", "example/i18n.json", "todo", "--lang", "ar-XB", "--out", "work.json")
        self.run_script("Build-SiteTranslations", "example/i18n.json", "prune")
        self.assertEqual((self.dir / "example/i18n/ar-XB/pages/home.json").read_bytes(), before)

    def test_find_outbound_contacts(self):
        self.site()
        self.file("site/app.js", "fetch('https://api.example.net/x');  // " + WORDS)
        self.file("PRIVACY.md", "Links go to Elsewhere. " + WORDS)
        said = self.run_script("Find-OutboundContacts", "site", "--own", "https://example.com/site/")
        self.assertIn("example.org", said)
        self.assertIn("api.example.net", said)
        rules = {"root": ".", "scan": ["site"], "own": ["https://example.com/site/"], "policy": "PRIVACY.md",
                 "hosts": {"example.org": "Elsewhere"}, "calls": {"site/app.js": {"request": 1}}}
        self.file("outbound.json", json.dumps(rules))
        self.run_script("Find-OutboundContacts", "--config", "outbound.json", "--check", code=1)
        self.file("site/app.js", "fetch('./data.json');")
        self.run_script("Find-OutboundContacts", "--config", "outbound.json", "--check")

    def test_measure_page_weight(self):
        self.site()
        budget = PYTHON / "Measure-PageWeight/example-perf-budget.json"
        self.assertIn("about", self.run_script("Measure-PageWeight", "site", "--base", "/site", "--budget", budget))
        self.file("tiny.json", re.sub(r'(:\s*)\d+(\.\d+)?', r"\g<1>0", budget.read_text(encoding="utf-8")))
        said = self.run_script("Measure-PageWeight", "site", "--base", "/site", "--budget", "tiny.json", "--markdown", code=1)
        self.assertIn("|", said)

    def test_new_llms_txt(self):
        self.site()
        self.run_script("New-LlmsTxt", "site", "--url", "https://example.com/site", "--dry-run")
        self.assertFalse((self.dir / "site/llms.txt").exists())
        self.run_script("New-LlmsTxt", "site", "--url", "https://example.com/site")
        self.assertIn(WORDS, self.read("site/llms.txt"))
        self.assertIn("https://example.com/site/about/", self.read("site/sitemap.xml"))
        self.assertIn(WORDS, self.read("site/about/index.md"))

    def test_remove_unused_build_images(self):
        self.site()
        self.run_script("Remove-UnusedBuildImages", "site", "--dry-run")
        self.assertTrue((self.dir / "site/_astro/unused.png").exists())
        self.run_script("Remove-UnusedBuildImages", "site")
        self.assertFalse((self.dir / "site/_astro/unused.png").exists())
        self.assertTrue((self.dir / "site/_astro/used.png").exists())

    def test_static_site(self):
        self.site()
        self.run_script("Test-StaticSite", "site", "--base-path", "/site", "--strict-links", "--summary", "summary.md")
        self.assertTrue((self.dir / "summary.md").exists())
        (self.dir / "site/_astro/used.png").unlink()
        self.assertIn("used.png", self.run_script("Test-StaticSite", "site", "--base-path", "/site", code=1))


class Pictures(Case):
    def test_remove_photo_gps(self):
        from PIL import Image
        self.repo()
        for name, kind in (("a.jpg", "JPEG"), ("b.png", "PNG"), ("photos/海.webp", "WEBP")):
            self.photo(name, kind)
        plain = self.photo("plain.jpg", "JPEG", gps=False).read_bytes()
        self.assertIn("海.webp", self.run_script("Remove-PhotoGps", ".", "--check", code=1))
        self.assertIn("3 of 4", self.run_script("Remove-PhotoGps", "--git", "--check", code=1))
        self.run_script("Remove-PhotoGps", "--git")
        self.run_script("Remove-PhotoGps", ".", "--check")
        self.assertEqual((self.dir / "plain.jpg").read_bytes(), plain)
        with Image.open(self.dir / "a.jpg") as im:
            self.assertEqual(im.getexif()[0x0110], "Camera")
            self.assertFalse(any(im.getexif().get_ifd(0x8825).values()))

    def test_convert_heic_photos(self):
        import pillow_heif
        from PIL import Image
        pillow_heif.register_heif_opener()
        self.dir.joinpath("photos").mkdir()
        Image.new("RGB", (64, 48), "#208040").save(self.dir / "photos/海.heic", "HEIF")
        shutil.copy(self.dir / "photos/海.heic", self.dir / "photos/named-wrong.jpg")
        self.run_script("Convert-HeicPhotos", "photos", "--dry-run")
        self.run_script("Convert-HeicPhotos", "photos", "--delete-heic")
        for name in ("海.jpg", "named-wrong.jpg"):
            with Image.open(self.dir / "photos" / name) as im:
                self.assertEqual(im.format, "JPEG")
        self.assertFalse((self.dir / "photos/海.heic").exists())

    def test_new_msix_logos(self):
        from PIL import Image
        Image.new("RGBA", (512, 512), "#208040").save(self.dir / "logo.png")
        self.run_script("New-MsixLogos", "logo.png", "--out", "Assets")
        with Image.open(self.dir / "Assets/Square150x150Logo.scale-200.png") as im:
            self.assertEqual(im.size, (300, 300))


class Repositories(Case):
    def test_get_build_version(self):
        self.repo()
        self.file("game/project.godot", '[application]\nconfig/name="' + WORDS + '"\nconfig/version="0.2"\n')
        self.git("add", ".")
        self.git("commit", "--quiet", "-m", "One " + WORDS)
        for n in (1, 2):
            self.git("switch", "--quiet", "-c", f"branch-{n}")
            self.git("commit", "--quiet", "--allow-empty", "-m", "Work")
            self.git("switch", "--quiet", "main")
            self.git("merge", "--quiet", "--no-ff", "-m", f"Merge pull request #{n} from x/{WORDS}", f"branch-{n}")
        self.assertEqual(self.run_script("Get-BuildVersion", "--file", "game/project.godot").strip(), "0.2.2")
        self.run_script("Get-BuildVersion", "--file", "game/project.godot", "--stamp")
        self.assertIn('config/version="0.2.2"', self.read("game/project.godot"))
        self.assertIn(WORDS, self.read("game/project.godot"))

    def test_get_git_history_stats(self):
        self.repo()
        self.file("src/a.py", f"# {WORDS}\nprint(1)\n")
        self.git("add", ".")
        self.git("commit", "--quiet", "-m", "One " + WORDS)
        first = self.git("rev-parse", "HEAD")
        config = {"about": WORDS, "lines": {"python": ["src/**/*.py"]}, "files": {"all": ["src/**/*.py"]},
                  "versions": [{"id": "0.1", "from": first, "to": None}]}
        self.file("versions.json", json.dumps(config, ensure_ascii=False))
        self.run_script("Get-GitHistoryStats", "versions.json", "--check", code=1)
        self.run_script("Get-GitHistoryStats", "versions.json", "--write")
        self.run_script("Get-GitHistoryStats", "versions.json", "--check")
        self.assertEqual(json.loads(self.read("versions.json"))["about"], WORDS)

    def test_get_godot_verified_checksums(self):
        self.run_script("Get-GodotVerified", "--check")

    def world(self):
        """A repository with data to copy, and an empty one that wants it."""
        there, here = self.repo("world"), self.repo("game")
        for town in ("bay", "hill"):
            self.file(f"world/towns/{town}.json", json.dumps(
                {"format": 1, "id": town, "name": WORDS, "size": 2, "extra": 1}, ensure_ascii=False) + "\n")
        self.file("world/towns/海.png", PIXEL)
        self.git("add", ".", cwd=there)
        self.git("commit", "--quiet", "-m", "Towns", cwd=there)
        return there, here

    def test_sync_repo_data(self):
        there, here = self.world()
        config = {"source": "somebody/world", "sets": [{
            "name": "towns", "title": "Towns " + WORDS,
            "copy": [{"from": "towns", "to": "data/towns", "only": ["*.json", "*.png"]}],
            "check": [{"files": "data/towns/*.json", "format": 1, "need": ["id", "name"]}]}]}
        self.file("game/sync-data.json", json.dumps(config, ensure_ascii=False))
        sync = lambda *a, **k: self.run_script("Sync-RepoData", "sync-data.json", *a, cwd=here, **k)
        self.assertIn("3 would change", sync("--from", there, "--dry-run"))
        self.assertFalse((here / "data").exists())
        sync("--from", there)
        sync("--check")
        for f in ("bay.json", "海.png"):
            self.assertEqual((here / "data/towns" / f).read_bytes(), (there / "towns" / f).read_bytes())
        self.assertIn("0 changed", sync("--from", there))
        self.file("game/data/towns/bay.json", "{}")
        sync("--check", code=1)

    def test_import_repo_data(self):
        there, here = self.world()
        self.file("game/.gitignore", "/world/\n")
        config = {"folder": "world", "sources": {"world": {"repo": "somebody/world"}},
                  "files": [{"source": "world", "from": "towns/bay.json", "to": "bay.json", "format": 1,
                             "keep": {"id": True, "name": True}},
                            {"source": "world", "from": "towns", "to": "towns", "only": ["*.png"]}]}
        self.file("game/import-data.json", json.dumps(config))
        self.run_script("Import-RepoData", "import-data.json", "--local", f"world={there}", cwd=here)
        made = json.loads((here / "world/bay.json").read_text(encoding="utf-8"))
        self.assertEqual((made["name"], "extra" in made), (WORDS, False))
        self.assertEqual((here / "world/towns/海.png").read_bytes(), PIXEL)
        self.run_script("Import-RepoData", "import-data.json", "--list", cwd=here)

    def test_import_linkedin_posts(self):
        link = "https://www.linkedin.com/feed/update/urn%3Ali%3Ashare%3A{}"
        # As in a real export: every line of a post in its own quotes. The last post tries to tick a box.
        shares = ("Date,ShareLink,ShareCommentary,SharedUrl,MediaUrl,Visibility\r\n"
                  f'2026-03-02 14:20:00,{link.format(1)},"{WORDS} ""\n""""\n""<b> {{hashtag|\\#|AI}}",,,MEMBER_NETWORK\r\n'
                  f'2025-10-18 09:05:00,{link.format(2)},"{"word " * 99}",,,MEMBER_NETWORK\r\n'
                  f"2025-02-11 18:30:00,{link.format(3)},,https://example.com/,,MEMBER_NETWORK\r\n"
                  '02/01/25,javascript:alert(1),"x\n- [x] Show `post-0123456789`",,,PUBLIC\r\n')
        with zipfile.ZipFile(self.dir / "海.zip", "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("export/Shares_12.csv", "\ufeff" + shares)
            z.writestr("export/messages.csv", "PRIVATE")
        self.file("folder/Shares.csv", shares)
        self.file("other.csv", shares)
        run = lambda *args, **more: self.run_script("Import-LinkedInPosts", *args, **more)
        kept = self.dir / ".linkedin-posts"
        listed = set()
        for export in ("海.zip", "folder", "other.csv"):
            self.assertIn("Found 3 posts", run("review", export))
            listed.add((kept / "review.md").read_bytes())
        self.assertEqual(len(listed), 1, "the zip, the folder and the file give the same list")
        self.assertEqual((kept / ".gitignore").read_text(encoding="utf-8"), "*\n")
        run("publish")
        self.assertEqual(json.loads((self.dir / "posts.json").read_text(encoding="utf-8")), [], "nothing is ticked at first")
        page = kept / "review.md"
        text = page.read_text(encoding="utf-8")
        self.assertNotIn("PRIVATE", text)
        page.write_bytes(re.sub(r"^- \[ \]", "- [x]", text, flags=re.M).encode("utf-8"))
        run("review", "folder")   # a newer export keeps the ticks
        self.assertIn("would write: new.json (3 of 3 posts)", run("publish", "--out", "new.json", "--dry-run"))
        self.assertFalse((self.dir / "new.json").exists())
        run("publish", "--html", "posts.html")
        posts = json.loads((self.dir / "posts.json").read_text(encoding="utf-8"))
        self.assertEqual([p["date"] for p in posts], ["2026-03-02", "2025-10-18", "2025-02-01"])
        self.assertEqual(posts[0]["text"], f"{WORDS}\n\n<b> #AI")
        self.assertEqual((posts[0]["link"], posts[2]["link"]), (link.format(1), None))
        self.assertNotIn("audience", posts[0])
        made = (self.dir / "posts.html").read_text(encoding="utf-8")
        self.assertIn(f"<p>{WORDS}</p>\n  <p>&lt;b&gt; #AI</p>", made)
        self.assertIn("word…</p>", made)
        self.assertNotIn("javascript", made)
        page.write_bytes(page.read_bytes().replace(b"- [x] Show", b"- x Show", 1))
        run("publish", code=1)
        self.file("other.csv", "Name,Text\na,b\n")
        self.assertIn("doesn't have the columns", run("review", "other.csv", code=1, err=True))
        self.file("other.csv", 'Date,ShareCommentary\n2025-01-01,"cut of')
        self.assertIn("Is the download complete?", run("review", "other.csv", code=1, err=True))
        (self.dir / "海.zip").write_bytes((self.dir / "海.zip").read_bytes()[:200])
        self.assertIn("damaged", run("review", "海.zip", code=1, err=True))

    def test_ideas_log(self):
        docs = self.dir / "docs"
        shutil.copytree(PYTHON / "Test-IdeasLog/example-docs", docs)
        self.run_script("Test-IdeasLog", "docs/ideas", "--check", "--links", "docs")
        ship = docs / "ideas/2026-12-01-ships.md"
        text = ship.read_bytes().decode("utf-8")
        row = [r for r in text.splitlines() if r.startswith("| 2026")][0]
        cells = row.split("|")
        cells[2] = f" {WORDS} "
        ship.write_bytes((text.rstrip("\n") + "\n" + "|".join(cells) + "\n").encode("utf-8"))
        self.assertIn(WORDS, self.run_script("Test-IdeasLog", "docs/ideas"))
        ship.write_bytes(text.replace("| 2026", "| 2O26").encode("utf-8"))
        self.run_script("Test-IdeasLog", "docs/ideas", "--check", code=1)

    def test_pin_github_actions(self):
        self.repo()
        self.file(".github/workflows/ci.yml", f"# {WORDS}\njobs:\n  a:\n    steps:\n      - uses: actions/checkout@v7\n")
        self.run_script("Pin-GitHubActions", "--check", code=1)
        self.file(".github/workflows/ci.yml", f"jobs:\n  a:\n    steps:\n      - uses: actions/checkout@{'a' * 40} # v7\n")
        self.run_script("Pin-GitHubActions", "--check")


class Games(Case):
    def test_date_weather(self):
        folder = PYTHON / "Get-DateWeather"
        self.run_script("Get-DateWeather", folder / "example-weather.json", "--check-examples", folder / "examples.json")
        self.run_script("Get-DateWeather", folder / "example-weather.json", "--place", "cloudgate", "--forecast", "7")

    def test_fact_sheet(self):
        folder = PYTHON / "Test-FactSheet"
        self.run_script("Test-FactSheet", folder / "example-sheet.json")
        self.run_script("Test-FactSheet", folder / "example-sheet.json", "--test-examples", folder / "examples")
        self.run_script("Test-FactSheet", folder / "example-sheet.json", "--made", folder / "examples/broken-two-golems.json", code=1)
        self.run_script("Test-FactSheet", folder / "example-sheet.json", "--write-examples", "made")
        for f in (self.dir / "made").iterdir():
            self.assertEqual(json.loads(f.read_text(encoding="utf-8")),
                             json.loads((folder / "examples" / f.name).read_text(encoding="utf-8")), f.name)

    def test_new_godot_pot(self):
        self.file("game/project.godot", "config_version=5\n")
        self.file("game/ui/menu.gd", f'var a = tr("Play {WORDS}")\n')
        self.file("game/data/fish.json", json.dumps({"fish": [{"name": "Cod " + WORDS}]}, ensure_ascii=False))
        rule = ("--project", "game", "--json", "data/fish.json:fish[].name")
        self.run_script("New-GodotPot", *rule)
        pot = self.read("game/i18n/messages.pot")
        self.assertIn(f'msgid "Play {WORDS}"', pot)
        self.assertIn(f'msgid "Cod {WORDS}"', pot)
        self.assertNotIn("\r", pot)
        self.run_script("New-GodotPot", *rule, "--check")

    def godot_project(self):
        """A project with tests for the stand-in, and the stand-in as a program of its own."""
        fake = self.file("fake.py", GODOT)
        if os.name == "nt":
            exe = self.file("godot.cmd", f'@"{sys.executable}" "{fake}" %*\r\n')
        else:
            exe = self.file("godot", f'#!/bin/sh\nexec "{sys.executable}" "{fake}" "$@"\n')
            exe.chmod(0o755)
        self.file("game/project.godot", f'config_version=5\n[application]\nconfig/name="{WORDS}"\n')
        self.file("game/tests/test_one.gd", f"save\nsay {WORDS}\nquit 0")
        self.file("game/tests/battle/test_two.gd", "save\nquit 0")
        self.file("game/tests/screens.tscn", "say SCREENS OK\nquit 0")
        self.file("game/tests/suite.json", json.dumps({"scenes": [
            {"scene": "screens", "ok": "SCREENS OK", "each": ["de", "海"], "args": ["wide"], "seconds": 9, "clock": "real"}]}))
        return "--godot", exe

    def test_godot_project_that_passes(self):
        godot = self.godot_project()
        self.assertIn("4 runs: 2 test scripts and 1 scenes", self.run_script("Test-GodotProject", "--check"))
        self.assertIn("4 runs, about 24 s", self.run_script("Test-GodotProject", "--list"))
        self.assertFalse((self.dir / "game/.godot").exists())
        said = self.run_script("Test-GodotProject", *godot, "--logs", "logs", "--junit", "out/tests.xml")
        self.assertIn("4 of 4 passed", said)
        self.assertIn(WORDS, self.read("logs/test_one.log"))
        self.assertIn("clock: fixed", self.read("logs/test_one.log"))
        self.assertIn("clock: real\nwords: wide 海\n", self.read("logs/screens_wide_海.log").replace("\r\n", "\n"))
        suite = ElementTree.parse(self.dir / "out/tests.xml").getroot()
        self.assertEqual((suite.get("name"), suite.get("tests"), suite.get("failures")), (WORDS, "4", "0"))
        parts = [self.run_script("Test-GodotProject", "--list", "--shard", f"{n}/2").splitlines()[:-1] for n in (1, 2)]
        whole = self.run_script("Test-GodotProject", "--list").splitlines()[:-1]
        self.assertEqual(sorted(parts[0] + parts[1]), sorted(whole))

    def test_godot_project_that_fails(self):
        godot = self.godot_project()
        for name, does, why in (("code", "quit 3", "exit code 3"), ("log", "say SCRIPT ERROR: no\nquit 0", "logged an error"),
                                ("stuck", "wait 6", "still running after 1 s")):
            with self.subTest(name):
                self.file(f"game/tests/test_{name}.gd", does)
                said = self.run_script("Test-GodotProject", name, *godot, "--timeout", "1" if name == "stuck" else "60", code=1)
                self.assertIn(f"test_{name}: {why}", said)
        self.file("game/tests/screens.tscn", "quit 0")
        self.assertIn('never printed "SCREENS OK"', self.run_script("Test-GodotProject", "screens", *godot, code=1))
        self.file("game/tests/forgotten.tscn", "quit 0")
        self.run_script("Test-GodotProject", "--check", code=1)
        self.run_script("Test-GodotProject", "no such test", *godot, code=1)

    def test_update_godot_web_export_refuses_what_it_does_not_know(self):
        self.file("site/play/index.html", PAGE.format(title="Game", words=WORDS, path="/play/"))
        self.file("site/play/index.js", "// not Godot's")
        self.file("site/play/index.service.worker.js", "// not Godot's")
        self.file("site/play/index.manifest.json", "{}")
        self.run_script("Update-GodotWebExport", "site/play", "--app-id", "/game/", "--dry-run", code=1)


class PowerPlatform(Case):
    def test_new_dataverse_solution(self):
        folder = self.dir / "solution"
        shutil.copytree(PYTHON / "New-DataverseSolution", folder)
        self.run_script("New-DataverseSolution", folder / "example-solution.json", "--dry-run")
        self.assertFalse(list(folder.glob("*.zip")))
        self.run_script("New-DataverseSolution", folder / "example-solution.json", "-o", "made.zip", "--data-csv", "rows")
        with zipfile.ZipFile(io.BytesIO((self.dir / "made.zip").read_bytes())) as z:
            self.assertIsNone(z.testzip())
            self.assertIn("customizations.xml", z.namelist())
            self.assertFalse([n for n in z.namelist() if "\\" in n])

    def test_power_apps_yaml(self):
        screen = PYTHON / "Test-PowerAppsYaml/example-screen.pa.yaml"
        solution = PYTHON / "New-DataverseSolution/example-solution.json"
        self.run_script("Test-PowerAppsYaml", screen, "--solution", solution)
        first = re.search(r"^\s*- (\w+):", screen.read_text(encoding="utf-8"), re.M).group(0)
        self.file("twice.pa.yaml", screen.read_text(encoding="utf-8"))
        self.assertTrue(first)
        self.run_script("Test-PowerAppsYaml", screen, "twice.pa.yaml", "--solution", solution, code=1)


if __name__ == "__main__":
    unittest.main()
