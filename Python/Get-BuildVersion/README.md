# Get-BuildVersion

Works out a build's version number without anyone writing the last part by hand. People set `MAJOR.MINOR` in a file in the repository, in a pull request like any other change. `PATCH` is never written: it's the number of commits on the main line (one per merged pull request) since `MAJOR.MINOR` last changed. Every merge gets the next number by itself, two pull requests never fight over it, and no bot has to push a "bump version" commit.

It comes from Sinoi the Fisherman ([Deovandski/Sinoi-the-fisherman](https://github.com/Deovandski/Sinoi-the-fisherman), `tools/version.py`, issue #97), where it reads `game/project.godot`. This one reads any file, with presets for Godot, .NET projects, `pyproject.toml` and a plain `VERSION` file.

> [!IMPORTANT]
> The build needs the repository's **history**: in GitHub Actions use `actions/checkout` with `fetch-depth: 0`. In a shallow clone the patch number is always 0 (the script warns). Keep only `MAJOR.MINOR` in the file (`--check` enforces it), and never commit a file after `--stamp`.

## What it does / what it touches

- Reads `MAJOR.MINOR` from `--file` with a preset or your own `--pattern`.
- Finds the newest main-line commit (`git log --first-parent`) whose `MAJOR.MINOR` differs from its parent's, and counts the main-line commits after it. That count is `PATCH`.
- In a GitHub Actions `pull_request` build, adds `-pr` (`0.2.42-pr`).
- Prints the version, or with `--code` an always-growing number (`MAJOR x 1,000,000 + MINOR x 10,000 + PATCH`, the patch capped at 9,999) for Android's versionCode or any store that wants one number.
- **Changes files only with `--stamp`:** writes the full version into `--file`, and with `--godot-presets` sets `version/name` and `version/code` in Godot's `export_presets.cfg`. Do that in the build, not in a commit.

## Requirements

- Python 3.8 or newer and git. Nothing to install.
- Tested on Linux, in a test repository with merges, for all four presets. The Godot preset also runs on Windows and macOS in [the repository's checks](../../.github/checks/).

## Setup

1. Copy the script into your repository, for example into `tools/`.
2. Put `MAJOR.MINOR` in your file: `config/version="0.1"` in `project.godot`, `<VersionPrefix>0.1</VersionPrefix>` in a `.csproj`, `version = "0.1"` in `pyproject.toml`, or `0.1` alone in a `VERSION` file.
3. Merge pull requests as merge commits or squash merges. Each one is one main-line commit, so each one counts once.

## How to run it

**Option A: print the version**

```bash
python3 Get-BuildVersion.py --file game/project.godot                     # 0.2.41
python3 Get-BuildVersion.py --file VERSION --preset plain
python3 Get-BuildVersion.py --file src/App/App.csproj --preset csproj
```

**Option B: CI check that the file holds only MAJOR.MINOR**

```bash
python3 Get-BuildVersion.py --file game/project.godot --check
```

**Option C: stamp a Godot project before an export (GitHub Actions)**

```yaml
- uses: actions/checkout@v7
  with:
    fetch-depth: 0
- run: python3 tools/Get-BuildVersion.py --file game/project.godot --stamp --godot-presets game/export_presets.cfg
```

**Option D: use the number in another step**

```yaml
- id: version
  run: echo "version=$(python3 tools/Get-BuildVersion.py --file VERSION --preset plain)" >> "$GITHUB_OUTPUT"
```

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `--file` | (required) | The file that holds `MAJOR.MINOR` |
| `--preset` | `godot` | `godot` (`config/version="0.2"`), `csproj` (`<Version>` or `<VersionPrefix>`), `pyproject` (`version = "0.2"`), `plain` (the file is just the version) |
| `--pattern` | none | Your own regular expression instead of a preset; group 1 is the version |
| `--repo` | the current folder | The git repository |
| `--check` | off | Exit 1 unless the file holds exactly `MAJOR.MINOR` |
| `--stamp` | off | Write the full version into the file |
| `--godot-presets` | none | With `--stamp`, also update this `export_presets.cfg` |
| `--code` | off | Print the always-growing version code instead |

## Reading the results

- The version (`0.2.41`), the code (`20041`), `version: 0.2 (patch added by the build)` for `--check`, or `stamped 0.2.41 (version code 20041)`.
- Exit code 1 when `--check` fails; an error message when the file doesn't hold `MAJOR.MINOR` or doesn't exist.

## How to modify it

- **Another kind of file:** add a regular expression to `PRESETS`, with the version in group 1.
- **What counts as a change:** `count_patch()` compares `MAJOR.MINOR` at each main-line commit with its parent.
- **The `-pr` suffix:** the `GITHUB_EVENT_NAME` test in `main()`.
- **The version code formula:** `version_code()`. Don't change it once a store has a build, because the number must always grow.
