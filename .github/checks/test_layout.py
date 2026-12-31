"""The rules of this repository (CLAUDE.md) that a machine can check. Runs in .github/workflows/checks.yml.

    python3 -m unittest discover -s .github/checks -v
"""
import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = sorted(p for lang in ROOT.iterdir() if lang.is_dir() and lang.name[0] not in "." and lang.name != "assets"
                 for p in lang.iterdir() if p.is_dir())
FILES = [ROOT / f for f in subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True)
         .stdout.decode("utf-8").split("\0") if f]


class Layout(unittest.TestCase):
    def test_every_script_has_a_readme_and_a_row_in_the_main_one(self):
        main = (ROOT / "README.md").read_text(encoding="utf-8")
        for folder in SCRIPTS:
            with self.subTest(folder.name):
                self.assertTrue((folder / "README.md").is_file(), "no README.md")
                link = f"]({folder.parent.name}/{folder.name}/)"
                self.assertIn(f"\n| [{folder.name}{link} |", main, "no row in the main README")

    def test_the_rows_are_alphabetical(self):
        main = (ROOT / "README.md").read_text(encoding="utf-8")
        for lang in {f.parent.name for f in SCRIPTS}:
            rows = re.findall(rf"^\| \[([^\]]+)\]\({lang}/", main, re.M)
            self.assertEqual(rows, sorted(rows, key=str.lower), lang)

    def test_links_between_files_lead_somewhere(self):
        for f in FILES:
            if f.suffix != ".md":
                continue
            text = re.sub(r"```.*?```|`[^`\n]*`", "", f.read_text(encoding="utf-8"), flags=re.S)
            for link in re.findall(r"\]\(([^)\s]+)\)", text):
                target = link.split("#")[0]
                if target and not re.match(r"[a-z][a-z0-9+.-]*:", link, re.I):
                    with self.subTest(f"{f.relative_to(ROOT)}: {link}"):
                        self.assertTrue((f.parent / target).exists())

    def test_powershell_and_batch_files_are_ascii(self):
        for f in FILES:
            if f.suffix.lower() in (".ps1", ".cmd", ".bat"):
                with self.subTest(f.name):
                    self.assertTrue(f.read_bytes().isascii(), "Windows PowerShell 5.1 misreads other characters")

    def test_batch_files_have_windows_line_endings(self):
        for f in FILES:
            if f.suffix.lower() in (".cmd", ".bat"):
                with self.subTest(f.name):
                    self.assertNotRegex(f.read_bytes(), rb"(?<!\r)\n")

    def test_json_files_are_whole(self):
        for f in FILES:
            if f.suffix == ".json":
                with self.subTest(str(f.relative_to(ROOT))):
                    json.loads(f.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
