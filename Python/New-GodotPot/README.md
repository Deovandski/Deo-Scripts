# New-GodotPot

Writes a gettext template (`.pot`) of every string a Godot 4 game translates: each `tr()`, `tr_n()`, `TranslationServer.translate()` and `translate_plural()` in its scripts, plus the fields of its JSON data files that you name. Translators (or Poedit, or `msgmerge`) make each language's `.po` from it, and Godot reads `.po` files natively. A `--check` mode fails CI when someone adds a string and forgets to update the template.

It comes from Sinoi the Fisherman ([Deovandski/Sinoi-the-fisherman](https://github.com/Deovandski/Sinoi-the-fisherman), `tools/game_pot.py`, issue #2), where the JSON fields were written into the script. Here they are rules you pass in. On Sinoi's own project it finds the same 988 script strings as the original.

> [!IMPORTANT]
> Name your own JSON fields with `--json` (or a rules file): without rules, only strings in scripts are collected. Strings built at run time can't be found, so always pass `tr()` a literal and format it afterwards: `tr("Caught %d") % n`, not `tr("Caught " + str(n))`.

## What it does / what it touches

- Reads every `.gd` file under the project (or `--scripts`), skipping `.godot/` and `addons/` and comment lines. Collects the literal in `tr("...")`, `tr_n("...", "...", n)`, `TranslationServer.translate("...")` and `TranslationServer.translate_plural("...", "...", n)`. A `tr()` with a context argument isn't collected.
- For each `--json FILE:PATH` rule, reads `FILE` (relative to the project) and collects every string `PATH` reaches. In a path, `.` steps into a key, `name[]` means every item of the list `name`, and `*` means every value of an object:

  | Rule | Collects |
  |---|---|
  | `data/fish.json:fish[].name` | the `name` of every item in `fish` |
  | `data/inns.json:names.*.*` | every value two levels under `names` |
  | `data/credits.json:tagline` | one string |

- Writes `<project>/i18n/messages.pot` (or `--out`): sorted by the English text, with the script file or JSON place as a comment, and `#, c-format` on strings with `%d`, `%s` and the like. It lists files, not line numbers, and has no creation date, so it changes only when the strings do and two branches rarely conflict in it.
- With `--check`, writes nothing and compares.

## Requirements

- Python 3.8 or newer. Nothing to install.
- Tested on Sinoi the Fisherman's project on Linux. Runs on Windows, macOS and Linux in [the repository's checks](../../.github/checks/), on small made-up files, at every change.

## Setup

1. Copy the script into your repository, for example into `tools/`.
2. If your game shows text from JSON files through `tr()`, write the rules, one per line, in a file such as `tools/pot-rules.txt` (lines starting with `#` are comments).
3. In Godot, add your `.po` files under Project Settings > Localization > Translations.

## How to run it

**Option A: scripts only**

```bash
python3 New-GodotPot.py --project game
```

**Option B: scripts and JSON data**

```bash
python3 New-GodotPot.py --project game --json "data/items.json:items[].name" --json "data/items.json:items[].about"
python3 New-GodotPot.py --project game --json-rules tools/pot-rules.txt
```

**Option C: CI check (exit 1 when the template is out of date)**

```yaml
- run: python3 tools/New-GodotPot.py --project game --json-rules tools/pot-rules.txt --check
```

**Option D: update a translation from the new template** (GNU gettext)

```bash
msgmerge --update --backup=none game/i18n/pt.po game/i18n/messages.pot
```

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `--project` | the current folder | The Godot project folder (holds `project.godot`); its `config/name` goes in the template's header |
| `--scripts` | the whole project | Folder to search for `.gd` files |
| `--out` | `<project>/i18n/messages.pot` | The template file |
| `--json FILE:PATH` | none | JSON strings to include; repeat it for more |
| `--json-rules` | none | A text file of rules, one per line |
| `--check` | off | Write nothing; exit 1 if the template is out of date |

## Reading the results

- `wrote <file>: N strings`, or with `--check`, `up to date` or `out of date`.
- A warning for a rule that found nothing (usually a typo in the path).
- Exit code 1 when `--check` finds the template out of date; an error message when a rule's file doesn't exist.

## How to modify it

- **Which calls count:** `CALLS` at the top. Add your own helper, such as `t("...")`, as another pattern.
- **The order of entries:** `sort_key()`.
- **The header:** `render()`.
