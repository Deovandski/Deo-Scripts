# Test-GodotProject

Runs a Godot 4 project's own headless tests side by side: a different test on every core, each with a user folder of its own, so they never meet each other's saves. It can also split them over several build machines. It fails a test that logs a script error even when Godot exits with 0, and it runs on a clock that doesn't wait, so a test that plays 20 seconds of the game can be over in less than one.

It comes from Sinoi the Fisherman ([#1186](https://github.com/Deovandski/Sinoi-the-fisherman/pull/1186)), whose pull requests took 33 to 39 minutes, most of it tests running one after another. With this and four build machines they take under 4. This version has nothing of that game in it.

> [!IMPORTANT]
> It runs tests that are **plain Godot scripts or scenes** and end by themselves with `quit(0)` or `quit(1)`, as below. Tests written for the GUT or gdUnit4 add-ons need those add-ons' own runners. If your tests aren't in a folder called `tests`, pass `--tests`.

## What it does / what it touches

- Finds every `test_*.gd` in the tests' folder and the folders in it. A new one needs no line anywhere.
- Runs the test scenes (`.tscn`) listed in `suite.json`. `--check` stops on a scene that is in neither list there, so a new one can't be forgotten.
- Gives each test an empty temporary folder for `user://` and deletes it afterwards. Your own saves are never read or changed.
- Imports the project first when it has no `.godot` folder yet, as Godot needs. That is the only thing it makes in your project.
- Starts Godot with `--headless --fixed-fps 60`: every frame counts as 1/60 s however long it took.

A test passes when all of these hold:

| Check | Why |
|---|---|
| Godot exits with 0 | What the test says with `quit()` |
| It printed its words (`ok`), if it has any | A scene that closes too early also exits with 0 |
| It logged no script error, parse error, string format error or freed lambda | Godot logs those and still exits with 0 |
| It ended before `--timeout` | A test that never calls `quit()` would wait forever |

## Requirements

- Python 3.8 or newer. Nothing to install.
- Godot 4. [Get-GodotVerified](../Get-GodotVerified/) installs it where this script looks.
- Tried with Godot 4.7.2 on Linux. On Windows and macOS the script itself is checked with a stand-in for Godot, not with the real one yet.

## Files

| File | What it is |
|---|---|
| `Test-GodotProject.py` | The script |
| `example-suite.json` | A list of test scenes to copy, only needed once you have some |

## Setup

1. Copy `Test-GodotProject.py` into your repository, for example into `tools/`.
2. Write a test, such as `tests/test_purse.gd` in the project:

```gdscript
extends SceneTree

var failed := 0

func _init() -> void:
	check("two and two", 2 + 2 == 4)
	quit(1 if failed else 0)

func check(what: String, good: bool) -> void:
	print(("ok   " if good else "FAIL ") + what)
	if not good:
		failed += 1
```

3. A script started this way can't name your autoloads (`Identifier not found`). A test that needs them, or a whole screen, is a scene: give it a script that prints some words when all is well (`print("SCREENS OK")`) and quits. Then copy `example-suite.json` to `suite.json` next to your tests and list the scene.

## How to run it

Run it from the repository. It finds `project.godot` there or one folder down.

**Option A: look first (runs nothing)**

```bash
python3 tools/Test-GodotProject.py --list
```

**Option B: every test, or only some**

```bash
python3 tools/Test-GodotProject.py
python3 tools/Test-GodotProject.py purse battle
```

**Option C: in GitHub Actions, on one machine**

```yaml
- run: python3 tools/Test-GodotProject.py --check
- run: python3 tools/Test-GodotProject.py
```

**Option D: in GitHub Actions, on four machines**

Worth it once one machine needs more than a few minutes: each one installs Godot and imports the project again.

```yaml
tests:
  runs-on: ubuntu-latest
  strategy:
    fail-fast: false
    matrix:
      part: [1, 2, 3, 4]
  steps:
    - uses: actions/checkout@v7
    - run: python3 tools/Get-GodotVerified.py
    - run: python3 tools/Test-GodotProject.py --shard ${{ matrix.part }}/4 --junit tests-${{ matrix.part }}.xml
```

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `names` | all | Only the tests with one of these words in their name |
| `--project` | here, or the only project one folder down | The folder of `project.godot` |
| `--tests` | `tests` | The tests' folder in the project |
| `--suite` | `suite.json` in the tests' folder | The list of test scenes |
| `--godot` | `$GODOT`, then `~/godot`, then `godot` on your `PATH` | The Godot program |
| `--jobs` | the number of cores | How many tests at once |
| `--shard` | | One part of several, such as `2/4`. The parts take about the same time and are always the same |
| `--timeout` | `600` | Seconds before a test counts as stuck |
| `--import` | off | Import the project first even if it was before: after adding pictures, sounds or a `class_name` |
| `--logs` | | Keep what each test printed in this folder |
| `--junit` | | Write the results as JUnit XML, for a build server or [Repo-Badges](https://github.com/Deovandski/Repo-Badges) |
| `--list` | | Say what would run, longest first, and stop |
| `--check` | | Check `suite.json` against the folder, and stop |

What `suite.json` can say:

| Word | In | What it does |
|---|---|---|
| `script`, `scene` | `scripts`, `scenes` | The file, without its ending, with its folder if it's in one: `battle/test_sword` |
| `ok` | both | The words it prints when it passes. Give every scene some |
| `seconds` | both | About how long it takes, when that is more than 3. Only used to start the long ones first and make even parts |
| `clock` | both | `"real"` for a test that reads the real clock (`Time.get_ticks_msec()`) or waits for a thread or the network |
| `args` | both | Words for the test, which it reads with `OS.get_cmdline_user_args()` |
| `each` | both | A run for each of these, with it as the last of `args`: languages or screen sizes, side by side |
| `by_hand` | on its own | Names that `--check` knows and nothing runs, such as a scene that takes pictures |

## Reading the results

- One line a test as it ends: `ok` or `FAIL`, its seconds, its name and why it failed.
- Then everything each failed test printed, how many passed, and the names to run again. In GitHub Actions each failure is also an annotation on the run.
- Exit code 0 when every test passed, 1 otherwise, also when there was nothing to run.

## How to modify it

- **What counts as a test:** `PATTERN` at the top.
- **Which logged errors fail a test:** `ERRORS` at the top. Godot's plain `ERROR:` lines aren't in it, because a test may cause one on purpose.
- **A test that passes alone and fails here** probably reads the real clock: give it `"clock": "real"`. With `--fixed-fps` the game's time runs ahead of the computer's.
- **Another frame rate:** `--fixed-fps` in `play()`.
- Sinoi the Fisherman has its own version, `tools/run_tests.py`, tied to its list of languages.
