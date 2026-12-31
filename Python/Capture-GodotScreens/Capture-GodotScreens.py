#!/usr/bin/env python3
"""Screenshots of a Godot 4 game, from today's code or from any old commit, with an optional banner.

Usage:
    python3 Capture-GodotScreens.py --repo PATH --project game --script capture.gd --out shots/
    python3 Capture-GodotScreens.py --repo PATH --project game --script old_capture.gd --out shots/0.2 \
        --commit c34bf38 --banner PRE-PRODUCTION

With --commit, the game is checked out at that commit in a temporary git
worktree (your working copy is never touched), so the pictures show the game
as it really was then. The capture script (a GDScript file you write, see
capture_template.gd) is copied into the project as res://_capture_screens.gd,
the game is opened with it, and every PNG it saves is copied to --out, with
the banner across the top if you asked for one. The worktree is removed
afterwards.

Ported from Sinoi the Fisherman (Deovandski/Sinoi-the-fisherman, issues #232
and #234: tools/history_screens.py and tools/site_screens.py).
"""
import argparse
import os
import platform
import shutil
import subprocess
import sys
import tempfile

SCENE = """[gd_scene load_steps=2 format=3]

[ext_resource type="Script" path="res://_capture_screens.gd" id="1"]

[node name="CaptureScreens" type="Node"]
script = ExtResource("1")
"""

# Banner look. CHANGE THESE to restyle it (colours are RGB).
BANNER_H = 34
BANNER_RED = (228, 59, 68)
BANNER_INK = (24, 20, 37)
BANNER_TEXT = (255, 255, 255)


def font(size):
    from PIL import ImageFont
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
                 "/Library/Fonts/Arial Bold.ttf", "C:/Windows/Fonts/arialbd.ttf"):
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


def stamp(src, dst, text):
    """Copies a screenshot with a banner added above it (the picture grows by BANNER_H)."""
    from PIL import Image, ImageDraw
    shot = Image.open(src).convert("RGB")
    out = Image.new("RGB", (shot.width, shot.height + BANNER_H), BANNER_RED)
    out.paste(shot, (0, BANNER_H))
    d = ImageDraw.Draw(out)
    # Hazard stripes at both ends, the word in the middle.
    for x in range(-BANNER_H, shot.width + BANNER_H, 24):
        if x < 70 or x > shot.width - 90:
            d.polygon([(x, BANNER_H), (x + 12, BANNER_H), (x + 12 + BANNER_H, 0), (x + BANNER_H, 0)], fill=BANNER_INK)
    f = font(19)
    w = d.textlength(text, font=f)
    d.rectangle([(shot.width - w) / 2 - 10, 4, (shot.width + w) / 2 + 10, BANNER_H - 5], fill=BANNER_RED)
    d.text(((shot.width - w) / 2, 6), text, font=f, fill=BANNER_TEXT)
    d.line([(0, BANNER_H - 1), (shot.width, BANNER_H - 1)], fill=BANNER_INK, width=2)
    out.save(dst, optimize=True)


def run(cmd, cwd=None, timeout=900):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout)
    if r.returncode != 0:
        sys.exit("%s failed:\n%s\n%s" % (" ".join(cmd), r.stdout[-2000:], r.stderr[-2000:]))
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=".", help="the game's git repository (default: here)")
    ap.add_argument("--project", default=".", help="folder of project.godot inside the repo (default: the repo itself)")
    ap.add_argument("--script", required=True, help="your capture script (GDScript), see capture_template.gd")
    ap.add_argument("--out", required=True, help="folder for the pictures (made if missing)")
    ap.add_argument("--commit", help="take the pictures from this commit, branch or tag instead of the working copy")
    ap.add_argument("--banner", help='text for a banner across the top of each picture, like "PRE-PRODUCTION"')
    ap.add_argument("--clean", action="store_true", help="delete the PNGs already in --out first")
    ap.add_argument("--godot", default="godot", help="the Godot 4 program (default: godot on the PATH)")
    ap.add_argument("--no-xvfb", action="store_true", help="on Linux, don't wrap Godot in xvfb-run (you have a display)")
    a = ap.parse_args()

    repo = os.path.abspath(a.repo)
    script = os.path.abspath(a.script)
    out = os.path.abspath(a.out)
    if not os.path.isfile(script):
        sys.exit("no capture script at %s" % script)
    work = tempfile.mkdtemp(prefix="capture_godot_")
    raw = os.path.join(work, "raw")
    os.makedirs(raw)
    tree = None
    try:
        if a.commit:
            tree = os.path.join(work, "tree")
            run(["git", "worktree", "add", "--detach", tree, a.commit], cwd=repo)
            base = tree
        else:
            base = repo
        game = os.path.join(base, a.project)
        if not os.path.isfile(os.path.join(game, "project.godot")):
            sys.exit("no project.godot in %s (set --project)" % game)
        added = [os.path.join(game, "_capture_screens.gd"), os.path.join(game, "_capture_screens.tscn")]
        shutil.copy(script, added[0])
        with open(added[1], "w") as f:
            f.write(SCENE)
        try:
            # A fresh checkout has nothing imported yet; the first open imports the art.
            subprocess.run([a.godot, "--headless", "--path", game, "--import"], capture_output=True, timeout=900)
            cmd = [a.godot, "--path", game, "--rendering-driver", "opengl3", "res://_capture_screens.tscn", "--", raw]
            if platform.system() == "Linux" and not a.no_xvfb:
                if not shutil.which("xvfb-run"):
                    sys.exit("xvfb-run not found: install xvfb, or pass --no-xvfb if you have a display")
                cmd = ["xvfb-run", "-a"] + cmd
            r = run(cmd)
            if "SCRIPT ERROR" in r.stdout + r.stderr:
                print("warning: the game printed a SCRIPT ERROR; look at the pictures:\n" +
                      "\n".join(l for l in (r.stdout + r.stderr).splitlines() if "SCRIPT ERROR" in l)[:2000], file=sys.stderr)
        finally:
            if not tree:   # never leave the helper files (or the .uid Godot adds) in a working copy
                for n in os.listdir(game):
                    if n.startswith("_capture_screens."):
                        os.remove(os.path.join(game, n))
        shots = sorted(n for n in os.listdir(raw) if n.lower().endswith(".png"))
        if not shots:
            sys.exit("the capture script saved no PNG (it gets the output folder as its first user argument)")
        os.makedirs(out, exist_ok=True)
        if a.clean:
            for old in os.listdir(out):
                if old.lower().endswith(".png"):
                    os.remove(os.path.join(out, old))
        for n in shots:
            if a.banner:
                stamp(os.path.join(raw, n), os.path.join(out, n), a.banner)
            else:
                shutil.copy(os.path.join(raw, n), os.path.join(out, n))
        print("%d pictures%s in %s: %s" % (len(shots), " from " + a.commit if a.commit else "", out, ", ".join(shots)))
    finally:
        if tree:
            subprocess.run(["git", "worktree", "remove", "--force", tree], cwd=repo, capture_output=True)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    main()
