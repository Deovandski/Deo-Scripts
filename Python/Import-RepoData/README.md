# Import-RepoData

Gathers data from other repositories into one folder right before a build, keeps only the fields the build reads, and never commits any of it. A town that moves in the repository that owns the map has moved in this one at its next build, with no copy to keep up to date. A small index says which commit everything came from.

It comes from [The Lenders of Vraki](https://github.com/Deovandski/The-Lenders-of-Vraki) (`tools/world.ts`), which gathers its map, towns, people and prices from two repositories before each build.

> [!IMPORTANT]
> Copy `example-import-data.json` as `import-data.json` and change **everything** in it: `folder`, `sources` (`your-name/your-world`) and `files`. The folder has to be in `.gitignore`; the script stops until it is.

## What it does / what it touches

- **Writes one folder,** the one the config names. It is put together beside the old one and swapped in at the end, so a failed run leaves what was there.
- **Never replaces a folder it didn't make,** and never writes into one that git would commit.
- **Copies, never runs.** Nothing from the other repositories is started.
- **Downloads little:** one small clone per repository, with only the files you name.
- **Checks as it copies:** JSON has to be readable, of the `format` you expect, and with the fields you keep. A Git LFS pointer or a link is refused.
- **Can do without:** a file marked with `without` may be missing. The build goes on, and the reason you wrote there is shown.

**Which one do I want?** Use this one when the newest data may go straight into the build. Use [Sync-RepoData](../Sync-RepoData/) when you want to look at each change first: it keeps a checked copy in the repository and opens a pull request.

## Requirements

- Python 3.8 or newer and git 2.25 or newer.
- The sources have to be public repositories, or ones that git can read where this runs.
- Runs on Windows, macOS and Linux in [the repository's checks](../../.github/checks/), on small made-up files, at every change.

## Files

| File | What it is |
|---|---|
| [`Import-RepoData.py`](Import-RepoData.py) | The script |
| [`example-import-data.json`](example-import-data.json) | An example config with two sources |

## Setup

1. Copy the script into your repository (for example `tools/`), and the example config as `import-data.json`.
2. Add the folder to `.gitignore`, such as `/game/world/`.
3. Run it before your build, on your computer and in CI.

## How to run it

**Option A: the newest from GitHub**

```bash
python3 tools/Import-RepoData.py import-data.json
```

**Option B: from a clone on this computer,** to try a change to the data before it is merged

```bash
python3 tools/Import-RepoData.py import-data.json --local world=../your-world
```

**Option C: what is in the folder now?**

```bash
python3 tools/Import-RepoData.py import-data.json --list
```

**Option D: in GitHub Actions**

```yaml
- run: python3 tools/Import-RepoData.py import-data.json
- run: npm run build     # your build
```

To rebuild when the data changes and not only when your code does, give that workflow a `schedule` too.

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `config` | (required) | The config file |
| `--local NAME=FOLDER` | GitHub | Take one source from a clone, as it is right now. Repeat it for more |
| `--list` | off | Only print the index of what is there |

**The config:**

| Field | What it is |
|---|---|
| `folder` | Where the data goes, inside your repository |
| `sources` | A name for each repository, with its `repo` (`owner/name` or an address) and, if you like, a `ref` (a branch or tag) |
| `files` | What to take, each with the fields below |
| `source`, `from`, `to` | Which repository, which file or folder of it, and where it goes in `folder` |
| `only` | Optional, for a folder: which files, by pattern, such as `["*.json"]` |
| `format` | Optional: the JSON's `format` field has to be this number |
| `keep` | Optional: only these fields of the JSON. `{"places": ["id", "x"]}` keeps two fields of each place; `true` keeps something whole. A field that isn't there stops the run, so a renamed one is noticed |
| `without` | Optional: the file may be missing, and this says what the build does then |

## Reading the results

- One line: how many files, and which commit of each repository they came from.
- `index.json` in the folder has the same, and `without`: what was missing. `edited` marks a clone with changes that aren't in any commit.
- Exit code 0 when it worked, 2 when something isn't right. The old folder is then still there.

## How to modify it

- **What happens to each file:** `take()`. To make something new out of the data (a list of names, a smaller map), do it in a script of your own that reads the folder afterwards, so this one stays a plain copy.
- **How fields are picked:** `keep()`.
