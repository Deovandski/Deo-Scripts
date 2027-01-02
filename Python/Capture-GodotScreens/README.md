# Capture-GodotScreens

Takes screenshots of a Godot 4 game, either from your working copy or **from any old commit**. For an old commit it checks the code out in a temporary git worktree, so the pictures show the game exactly as it was then. You describe the screens in a small GDScript capture script (start from `capture_template.gd`). It can add a banner across the top of each picture, like the red "PRE-PRODUCTION" strip on the Sinoi the Fisherman website. It's made for website galleries, store pages and version history pages. It comes from Sinoi the Fisherman's History page ([#232](https://github.com/Deovandski/Sinoi-the-fisherman/issues/232), [#234](https://github.com/Deovandski/Sinoi-the-fisherman/issues/234)).

> [!IMPORTANT]
> The capture script is yours to write: copy `capture_template.gd` and change the parts marked `CHANGE THIS` (window size, scene paths, the made-up save). For an old commit, write the script against **that commit's** code, because scene paths, autoloads and save fields change over time. Keep one script per commit (for example `pr124.gd`) so you can take the same pictures again later.

## What it does / what it touches

- With `--commit`: runs `git worktree add --detach` in a temporary folder, takes the pictures there, then removes the worktree. Your working copy, branches and stash are never touched.
- Without `--commit`: copies `_capture_screens.gd` and `_capture_screens.tscn` into your project folder, runs them, then deletes them again, along with the `.uid` file Godot adds.
- Runs `godot --headless --import` once (a fresh checkout has nothing imported yet), then opens the game with the capture script. On Linux it runs Godot under `xvfb-run`, a virtual display.
- Writes one PNG per picture the script saves into `--out`. With `--banner`, each picture gets 34 px taller with the banner on top. With `--clean`, the PNGs already in `--out` are deleted first. Nothing else is written.
- The capture script should point the game's save at a throwaway path, as the template shows, so a real save is never overwritten.

## Requirements

- Python 3.8+ and git.
- Godot 4 on the PATH as `godot`, or pass `--godot <path>`. Use the version the game was made with: an old commit may need an older Godot 4.x.
- [Pillow](https://pypi.org/project/Pillow/) (`pip install Pillow`), only for `--banner`.
- Linux: `xvfb-run` (package `xvfb`), unless you have a display and pass `--no-xvfb`. Windows and macOS need nothing extra.
- Tested on Linux with Godot 4.7. Deovandski has also run it on Windows and macOS.

## Files

| File | What it is |
|---|---|
| `Capture-GodotScreens.py` | The tool |
| `capture_template.gd` | A capture script to copy and fill in: window size, made-up save, one `_shot()` line per picture, and a `_touch()` helper for screens that start on a touch |

## Setup

1. Copy `capture_template.gd` next to your game's tools (for example `tools/screens/today.gd`).
2. Change `SIZE` to your window size in pixels. For a 180 x 320 pixel-art game at 2x with `expand`, that's `402 x 852`.
3. Set up a made-up save so the screens aren't empty, then add one `await _shot("name", "res://scenes/x.tscn")` line per picture. A setup function runs once the scene is in, for things like picking a place or skipping an intro: `func(s): s._intro_left = 0.0`.

## How to run it

**Option A: today's game**

```bash
python3 Capture-GodotScreens.py --repo ~/code/my-game --project game --script tools/screens/today.gd --out site/img/screens/1.0
```

**Option B: the game as it was at an old commit, with a banner**

```bash
python3 Capture-GodotScreens.py --repo ~/code/my-game --project game \
    --script tools/screens/pr124.gd --commit c34bf38 --out site/img/screens/0.2 --banner PRE-PRODUCTION --clean
```

**Option C: Windows (PowerShell)**

```powershell
py Capture-GodotScreens.py --repo C:\code\my-game --project game --script tools\screens\today.gd --out shots --godot "C:\Godot\Godot_v4.7-stable_win64.exe"
```

There's no dry run. With `--commit` nothing in the repo changes, and `--out` is the only folder written.

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `--repo` | `.` | The game's git repository |
| `--project` | `.` | The folder holding `project.godot`, inside the repo (for example `game`) |
| `--script` | (required) | Your capture script |
| `--out` | (required) | Folder for the pictures (made if missing) |
| `--commit` | (working copy) | A commit, branch or tag to take the pictures from |
| `--banner` | (none) | Text for a banner across the top of every picture |
| `--clean` | off | Delete the PNGs already in `--out` first |
| `--godot` | `godot` | The Godot 4 program |
| `--no-xvfb` | off | On Linux, run Godot on your own display instead of `xvfb-run` |

## Reading the results

- It prints how many pictures it made, and from which commit.
- A "SCRIPT ERROR" printed by the game shows up as a warning: look at the pictures, because a screen may be blank or half set up.
- Exit code 0 means pictures were written. Anything else means it stopped, with the reason printed: no `project.godot`, no PNG saved, a git or Godot error, or no `xvfb-run`.

## How to modify it

- **Banner look:** `BANNER_H`, `BANNER_RED`, `BANNER_INK` and `BANNER_TEXT` at the top of the script, and the stripes and text in `stamp()`. The font is DejaVu Sans Bold on Linux and Arial Bold on Windows and macOS (see `font()`).
- **Where the helper goes in the project:** the `SCENE` text and the `_capture_screens.*` names. The capture script must not rely on its own path.
- **Waiting longer:** pass a bigger `frames` to `_shot()` in your capture script, for animations or screens that load slowly. To catch an intro or a timed panel, set its timer in the setup function. For example, Sinoi's intro uses `s._time = 7.4` to show all four panels before it moves on at 9 s.
- The capture script gets the output folder as its first user argument (`OS.get_cmdline_user_args()[0]`). Keep that if you write your own from scratch.
