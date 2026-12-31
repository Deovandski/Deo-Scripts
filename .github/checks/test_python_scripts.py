"""Runs every Python script for real, on small made-up files, on Linux, Windows and macOS (.github/workflows/checks.yml).

    python3 -m pip install -r .github/checks/requirements.txt
    python3 -m unittest discover -s .github/checks -v

The made-up files hold Japanese, Arabic and emoji on purpose: Windows reads and prints text in an old encoding unless a
script says otherwise. Not run for real: Capture-GodotScreens and Test-GodotWebDeploy (they need Godot or Chrome), and
what only happens on GitHub or in Power Apps.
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


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="deo-scripts-")).resolve()
        self.addCleanup(self.wipe)

    def wipe(self):
        for d, _, names in os.walk(self.dir):   # git marks its files read-only, and Windows won't delete those
            for n in names:
                os.chmod(os.path.join(d, n), stat.S_IWRITE | stat.S_IREAD)
        shutil.rmtree(self.dir)

    def run_script(self, name, *args, cwd=None, code=0):
        """Runs a script as a person would, with its output going to a file or a pipe. Gives back what it printed."""
        env = {k: v for k, v in os.environ.items()   # as on somebody's own computer, not in GitHub Actions
               if k not in ("PYTHONUTF8", "PYTHONIOENCODING") and not k.startswith("GITHUB_")}
        run = subprocess.run([sys.executable, str(PYTHON / name / f"{name}.py"), *map(str, args)],
                             cwd=cwd or self.dir, env=env, capture_output=True)
        said = run.stdout.decode("utf-8", "replace") + run.stderr.decode("utf-8", "replace")
        self.assertEqual(run.returncode, code, f"{name} {' '.join(map(str, args))}\n{said}")
        return run.stdout.decode("utf-8").replace("\r\n", "\n")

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

    def test_update_repo_pills(self):
        self.file("tests.xml", '<testsuites><testsuite><testcase name="one"/><testcase name="海"><skipped/></testcase>'
                               '<testcase name="three"/></testsuite></testsuites>')
        self.file("src/海.ts", "a\nb\nc\nd\n")
        self.file("src/untried.ts", "a\nb\nc\nd\n")
        self.file("src/skip.test.ts", "a\n")
        self.file("coverage.lcov", "SF:src/海.ts\nDA:1,1\nDA:2,0\nDA:3,0\nDA:4,0\nend_of_record\n"
                                   # the same file, run in a copy of the repository
                                   f"SF:{self.dir.parent}/elsewhere/src/海.ts\nDA:1,0\nDA:2,5\nend_of_record\n")
        self.run_script("Update-RepoPills", "--tests", "tests.xml", "--coverage", "coverage.lcov",
                        "--source", "src/*.ts\n!src/*.test.ts")
        numbers = json.loads(self.read("pills/pills.json"))
        self.assertEqual(numbers, {"tests": {"passed": 2, "failed": 0, "skipped": 1},
                                   "coverage": {"percent": 25, "lines": 8, "covered": 2}})
        self.assertIn('aria-label="tests: 2 passed"', self.read("pills/tests.svg"))
        self.assertIn('aria-label="coverage: 25%"', self.read("pills/coverage.svg"))
        self.run_script("Update-RepoPills", "--tests", "41/42")
        self.assertIn("1 of 42 failed", self.read("pills/tests.svg"))
        self.run_script("Update-RepoPills", "--tests", "nowhere/*.xml", code=1)

    def test_update_repo_pills_publishes_to_a_branch_of_its_own(self):
        work = self.repo("work")
        self.git("init", "--quiet", "--bare", str(self.dir / "remote.git"))
        self.git("remote", "add", "origin", str(self.dir / "remote.git"), cwd=work)
        self.file("work/海.txt", "not committed yet")
        before = self.git("status", "--porcelain", "--branch", cwd=work)

        def publish(*args, code=0):
            return self.run_script("Update-RepoPills", "--out", self.dir / "pills", "--publish", *args, cwd=work, code=code)

        def branch(*args):
            return self.git("-C", str(self.dir / "remote.git"), *args)

        self.assertIn('pushed to "badges"', publish("--tests", "3/3"))
        self.assertEqual(branch("ls-tree", "--name-only", "badges").split(), ["pills.json", "tests.svg"])
        self.assertIn("nothing changed", publish("--tests", "3/3"))
        self.assertIn('pushed to "badges"', publish("--tests", "2/3"))
        self.assertIn("1 of 3 failed", branch("show", "badges:tests.svg"))
        self.assertEqual(branch("rev-list", "--count", "badges"), "2")
        self.assertEqual(self.git("status", "--porcelain", "--branch", cwd=work), before)
        self.git("commit", "--quiet", "--allow-empty", "-m", "Mine", cwd=work)
        self.git("push", "--quiet", "origin", "HEAD:refs/heads/mine", cwd=work)
        publish("--tests", "3/3", "--branch", "mine", code=1)   # it holds something else, so it stays as it is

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
