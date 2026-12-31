"""Runs the PowerShell scripts for real in Windows PowerShell 5.1, on small made-up files (.github/workflows/checks.yml).
Skipped everywhere but on Windows. Backup-GitHubRepos and Download-BloggerImages are only read, not run: they download.

    python3 -m unittest discover -s .github/checks -v
"""
import csv
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from test_python_scripts import ROOT, WORDS, Case

POWERSHELL = ROOT / "PowerShell"


@unittest.skipUnless(sys.platform == "win32", "needs Windows PowerShell")
class PowerShell(Case):
    def ps(self, name, *args, code=0, typed="", env=None, runner=False):
        """Runs a script, or its double-click runner, and gives back what it said."""
        file = POWERSHELL / name / (f"{name}_Runner.cmd" if runner else f"{name}.ps1")
        start = ["cmd.exe", "/c"] if runner else ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
        run = subprocess.run([*start, str(file), *map(str, args)], cwd=self.dir, input=typed.encode(), capture_output=True,
                             env={**os.environ, **(env or {})}, timeout=600)
        said = (run.stdout + run.stderr).decode("utf-8", "replace")
        self.assertEqual(run.returncode, code, f"{name} {' '.join(map(str, args))}\n{said}")
        return said

    def test_every_script_can_be_read_and_has_help(self):
        look = ("$bad = 0; foreach ($f in Get-ChildItem -Recurse -Filter *.ps1 '%s') { $errors = $null; "
                "[void][Management.Automation.Language.Parser]::ParseFile($f.FullName, [ref]$null, [ref]$errors); "
                "foreach ($e in $errors) { $bad = 1; \"$($f.Name):$($e.Extent.StartLineNumber): $($e.Message)\" }; "
                "if (-not (Get-Help $f.FullName).Synopsis.Contains(' ')) { $bad = 1; \"$($f.Name): no help\" } }; exit $bad")
        run = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", look % POWERSHELL],
                             capture_output=True)
        self.assertEqual(run.returncode, 0, (run.stdout + run.stderr).decode("utf-8", "replace"))

    def test_remove_photo_gps(self):
        self.photo("photos/a.jpg", "JPEG")
        self.photo("photos/trip/海.jpg", "JPEG")
        plain = self.photo("photos/plain.jpg", "JPEG", gps=False).read_bytes()
        self.ps("Remove-PhotoGps", "-Path", "photos", "-Check", code=1)
        self.ps("Remove-PhotoGps", "photos", "-Check", code=1, typed="\r\n", runner=True)
        self.ps("Remove-PhotoGps", "-Path", "photos")
        self.ps("Remove-PhotoGps", "-Path", "photos", "-Check")
        self.run_script("Remove-PhotoGps", "photos", "--check")   # the Python version agrees
        self.assertEqual((self.dir / "photos/plain.jpg").read_bytes(), plain)
        self.ps("Remove-PhotoGps", "-Path", "nowhere", code=2)

    def test_resize_photos(self):
        from PIL import Image
        self.photo("photos/turned.jpg", "JPEG", size=(3000, 2000), turned=6)
        small = self.photo("photos/small.jpg", "JPEG").read_bytes()
        Image.effect_noise((2600, 1300), 60).convert("RGBA").save(self.dir / "photos/clear.png")
        self.ps("Resize-Photos", "-Path", "photos", "-Check", code=1)
        self.ps("Resize-Photos", "-Path", "photos", "-OutDir", "smaller")
        with Image.open(self.dir / "photos/turned.jpg") as im:
            self.assertEqual(im.size, (3000, 2000), "-OutDir has to leave the originals alone")
        self.ps("Resize-Photos", "-Path", "photos")
        self.ps("Resize-Photos", "-Path", "photos", "-Check")
        for folder in ("photos", "smaller"):
            with Image.open(self.dir / folder / "turned.jpg") as im:
                exif = im.getexif()
                self.assertEqual((im.size, exif.get(0x0112, 1)), ((1600, 2400), 1))
                self.assertEqual((exif[0x0110], exif[0x0132]), ("Camera", "2026:12:31 10:00:00"))
                self.assertFalse(any(exif.get_ifd(0x8825).values()))
            with Image.open(self.dir / folder / "clear.png") as im:
                self.assertEqual((im.size, im.mode), ((2400, 1200), "RGBA"))
        self.assertEqual((self.dir / "photos/small.jpg").read_bytes(), small)

    def test_remove_git_history_files(self):
        repo = self.repo("work")
        self.photo("work/pics/海.jpg", "JPEG", size=(400, 300))
        self.photo("work/gone.jpg", "JPEG")
        self.file("work/art/big.xcf", "x" * 1000)
        self.git("add", ".", cwd=repo)
        self.git("commit", "--quiet", "-m", "One " + WORDS, cwd=repo)
        self.photo("work/pics/海.jpg", "JPEG", gps=False)
        for f in ("gone.jpg", "art/big.xcf"):
            (repo / f).unlink()
        self.git("add", "--all", ".", cwd=repo)
        self.git("commit", "--quiet", "-m", "Two", cwd=repo)
        self.git("clone", "--quiet", "--bare", "work", "server.git")
        server, before = self.dir / "server.git", self.git("rev-parse", "main", cwd=repo)
        args = ("-Repo", server, "-WorkDir", "cleanup", "-DropPatterns", "*.xcf")
        self.ps("Remove-GitHistoryFiles", *args, "-ReportOnly", "-ExportDroppedTo", "saved")
        self.assertEqual(self.git("rev-parse", "main", cwd=server), before)
        with open(self.dir / "cleanup/drop-report.csv", encoding="utf-8-sig", newline="") as f:
            self.assertEqual({(r["Path"], r["Reason"]) for r in csv.DictReader(f)},
                             {("pics/海.jpg", "older version"), ("gone.jpg", "removed, has GPS"), ("art/big.xcf", "matches -DropPatterns")})
        self.assertEqual(len(list((self.dir / "saved").rglob("*.*"))), 4)
        self.ps("Remove-GitHistoryFiles", *args, typed="DELETE\r\nREWRITE\r\nPUSH\r\n")
        self.assertNotEqual(self.git("rev-parse", "main", cwd=server), before)
        self.assertEqual(self.git("rev-parse", "main^{tree}", cwd=server), self.git("rev-parse", "main^{tree}", cwd=repo))
        left = self.git("-c", "core.quotePath=false", "log", "--name-only", "--format=", "--all", cwd=server)
        self.assertNotIn("gone.jpg", left)
        self.assertNotIn("big.xcf", left)

    def test_build_msix_store_package(self):
        from PIL import Image
        example = POWERSHELL / "Build-MsixStorePackage/AppxManifest.template.example.xml"
        self.file("app/packaging/AppxManifest.template.xml", example.read_bytes())
        self.file("app/built/MyApp.exe", b"MZ")
        Image.new("RGBA", (512, 512), "#208040").save(self.dir / "logo.png")
        self.run_script("New-MsixLogos", "logo.png", "--out", "app/packaging/Assets")
        args = ("-Root", "app", "-PublishDir", "built", "-Name", "MyApp", "-Version", "1.2.3")
        self.ps("Build-MsixStorePackage", *args, "-DryRun")
        self.assertFalse((self.dir / "app/artifacts").exists())
        self.ps("Build-MsixStorePackage", *args)
        self.assertGreater((self.dir / "app/artifacts/store/MyApp_1.2.3.0_x64_LOCALTEST.msix").stat().st_size, 1000)
        self.file("app/packaging/store-identity.json", json.dumps(
            {"IdentityName": "1.MyApp", "Publisher": "CN=1", "PublisherDisplayName": "Me", "DisplayName": WORDS}, ensure_ascii=False))
        self.ps("Build-MsixStorePackage", *args)
        self.assertIn(WORDS, self.read("app/artifacts/store/layout/AppxManifest.xml"))

    def test_backup_pc(self):
        self.file("me/Documents/海.txt", WORDS)
        self.file("me/Documents/code/.git/config", "")
        self.file("me/Documents/code/main.py", "")
        self.file("me/Downloads/setup.exe", b"MZ")
        self.file("me/AppData/Roaming/App/settings.json", "{}")
        self.file("me/AppData/Local/Temp/junk.txt", "")
        self.file("photos/one.txt", "1")
        drive, rest = str(self.dir)[0], str(self.dir)[3:]
        share = f"\\\\localhost\\{drive}$\\{rest}\\nas"
        args = ("-DestinationRoot", share, "-CurrentUserOnly", "-NoShadowCopy", "-AdditionalPaths", self.dir / "photos")
        env = {"USERPROFILE": str(self.dir / "me")}
        self.ps("Backup-PC", *args, "-DryRun", env=env)
        self.assertFalse((self.dir / "nas").exists())
        self.ps("Backup-PC", *args, env=env)
        day = next(next((self.dir / "nas").iterdir()).iterdir())
        saved = {p.relative_to(day).as_posix() for p in day.rglob("*") if p.is_file()}
        self.assertLessEqual({"Users/me/Documents/海.txt", "Users/me/AppData/Roaming/App/settings.json",
                              "_System/installed-programs.csv", "backup-info.json"}, saved)
        self.assertTrue([p for p in saved if p.startswith("Other/") and p.endswith("photos/one.txt")], saved)
        self.assertFalse([p for p in saved if p.endswith(("main.py", "setup.exe", "junk.txt"))], saved)
        self.ps("Backup-PC", "-DestinationRoot", "\\\\localhost\\no-such-share\\x", code=2)


if __name__ == "__main__":
    unittest.main()
