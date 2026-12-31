# Test-FactSheet

Checks what a game made against a written list of facts and limits, to answer one question: is it still the same place? A place that changes, such as a library whose rooms move every night, can be in several games, each in its own engine and its own look. The fact sheet says once what is true about it, what every version keeps and what each game may decide. A game writes what it made in a small JSON file, and this script names the limits it breaks. It never reads the game's code, so it is the same check for Godot, Unreal, a website or anything else.

It comes from [Vraki Atlas](https://github.com/Deovandski/vraki-atlas/tree/main/facts), and reads the Atlas's fact sheets as they are. The example here is a made-up library.

> [!IMPORTANT]
> Copy `example-sheet.json` and write your own place in it. Keep `facts.schema.json` and `made.schema.json` in the same folder as the script: it needs both.

## What it does / what it touches

- **Checks the sheet itself:** every field is there, every id exists, and every limit can be tested.
- **Checks a made place** (`--made`) against the sheet's limits.
- Changes nothing, except with `--write-examples`, which writes the example files into the folder you name.

## Requirements

- Python 3.8 or newer. Nothing to install.
- Runs on Windows, macOS and Linux in [the repository's checks](../../.github/checks/), on small made-up files, at every change.

## Files

| File | What it is |
|---|---|
| [`Test-FactSheet.py`](Test-FactSheet.py) | The script |
| [`facts.schema.json`](facts.schema.json) | The shape of a fact sheet, as a JSON Schema |
| [`made.schema.json`](made.schema.json) | The shape of the file a game writes |
| [`example-sheet.json`](example-sheet.json) | The Wandering Library: a made-up place that uses every kind of limit |
| [`examples/good.json`](examples/good.json) | A made library that keeps every limit |
| [`examples/`](examples/)`broken-<limit>.json` | One file per limit, which breaks that limit and only that one |

## Setup

1. Write your sheet (see [the fact sheet](#the-fact-sheet)) and keep it in the repository that owns the place. Games copy it, for example with [Sync-RepoData](../Sync-RepoData/).
2. In each game, write a small test that builds the place for some 20 days of each state and saves them in the shape of `made.schema.json`.
3. For ready-made types in C#, C++, TypeScript and more, give the schema to [quicktype](https://quicktype.io): `npx quicktype -s schema facts.schema.json -o Facts.cs`.

## How to run it

**Option A: is the sheet whole?**

```bash
python3 Test-FactSheet.py example-sheet.json
```

**Option B: does a made place keep the limits?** Try it with one that doesn't:

```bash
python3 Test-FactSheet.py example-sheet.json --made examples/broken-two-golems.json
```

**Option C: write examples for your own sheet, and test them**

```bash
python3 Test-FactSheet.py my-sheet.json --write-examples my-examples
python3 Test-FactSheet.py my-sheet.json --test-examples my-examples
```

If your engine has its own version of the check, these files test it: `good.json` has to pass, and each broken one has to be caught.

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `sheet` | (required) | The fact sheet |
| `--made FILE` | none | Check what a game made |
| `--json` | off | With `--made`: print what was found as JSON |
| `--write-examples FOLDER` | none | Write `good.json` and one broken file per limit, then test them |
| `--test-examples FOLDER` | none | Test the files that are there |

## Reading the results

| It says | What it means |
|---|---|
| `Broken` | An `always` limit doesn't hold. This isn't that place any more |
| `Give a reason for` | A `usually` limit doesn't hold, and the file doesn't say why under `reasons` |
| `Different on purpose` | A `usually` limit doesn't hold, and the file says why. That's fine |
| `Not enough to tell` | The limit compares averages and needs more days than the file has |

Exit code 0 when the limits hold (or can't be told yet), 1 when one is broken or needs a reason, 2 when the sheet or a file isn't whole.

## The fact sheet

| Field | What it holds |
|---|---|
| `format` | The shape of the file, 1. A reader skips fields it doesn't know, so new ones don't raise it |
| `revision` | Goes up by one each time the facts change |
| `place`, `name`, `status` | Its id, its name, and `draft` or `official` |
| `step` | What one step of a way is: a `room`, an `hour`, a `day` |
| `facts` | What is true. `layer` is `public`, or `bts` (behind the scenes) for a spoiler |
| `changes` | What doesn't stay the same, and how often |
| `states` | Its moods, from the mildest (`level` 1) up. Can be empty |
| `groups`, `rooms` | The kinds of rooms, each in a group. The group `way` is always there: ways in, passages, stairs |
| `beings` | Who lives there. `hostile` is 1 for an enemy |
| `fixed` | Spots that are always there. `way_in` is 1 when people come in there |
| `effects` | What the place does outside itself |
| `limits` | What every version keeps, each with one of the tests below. `always`, or `usually` when a game may differ with a reason |
| `free` | What each game decides. Never checked |

`basis` says whose word a line is: `written` in the story (with its `source`), `ruled` by its author, or `proposed`. An id never changes, even when a name does.

| `test` | What it checks | `about`, `number`, `within` |
|---|---|---|
| `known-rooms` | Each room is a kind on the list, or the game's own kind inside one of the groups | |
| `known-beings` | Everyone is on the list, or marked `own` | |
| `all-reached` | Each room can be reached from a way in | |
| `changes` | The rooms or their ways differ after the time in `changes` | the change |
| `rises-with-state` | On average, each state has more enemies than the one before | |
| `at-most-beings` | Never more of this being at once | the being, how many |
| `at-most-rooms` | Never more of this kind of room at once | the kind, how many |
| `at-least-group` | At least this many rooms of a group | the group, how many |
| `groups-joined` | On each floor, the rooms of a group are joined | the group they may be joined through |
| `has-fixed` | Each fixed spot is there once, as its own kind | |
| `average-way` | The shortest way to a fixed spot, on average | the spot, how many steps, how far off it may be |

`average-way` and `rises-with-state` need 20 days (of each state). `changes` needs two days, as far apart as the change says.

## How to modify it

- **A new test:** a function beside the others (such as `at_most_rooms()`) with its line in `TESTS`, a `break_` function with its line in `BREAK` so the examples prove it catches something, and its name in the list of tests in `facts.schema.json`.
- **The example place** is made by `example()`: floors with a middle room and a wing or two beside it, plain on purpose. It only shows that the limits can hold together; your game's place can look like anything.
- **Behind the scenes facts** (`layer`: `bts`) are not hidden by this script. Leave them out yourself where players can read the sheet.
- The Atlas's website also has a page that edits a sheet, and a command that applies its changes. Those stayed there.
