# Update-RepoPills

Draws two pills for the top of a README: how many tests passed, and how much of the code they run (code coverage). It reads the result files that nearly every test tool can write, whatever the language, so all your repositories can use the same one. In GitHub Actions it redraws them after every merge and keeps them on a small branch of the same repository, with no outside service and no account.

> [!IMPORTANT]
> Nothing to change in the script. For your own repository, change `OWNER/REPO` in the README lines under [Setup](#setup), and which files count under `source`.

## What it does / what it touches

- **Tests** come from JUnit XML files, or from a count such as `41/42`. Skipped tests are left out of the pill, and in the summary.
- **Coverage** comes from LCOV files. It is the share of lines that ran, rounded down, so 100% means all of them.
- **Code that no test touches counts as 0%** when you say which files count (`--source`). Many tools leave such files out, which makes the number look better than it is.
- **Tests that try the code in a copy of the repository** (in the temp folder) count for the real file, also with `--source`.
- It writes `tests.svg`, `coverage.svg` and `pills.json` (the numbers) into a folder.
- With `--publish` it also puts those on a branch called `badges`. Your open files and the branch you are on stay as they are. It only pushes when a number changed, and refuses a branch that holds something else.
- It only reports. A low number doesn't stop anything.

## Requirements

- Python 3.8 or newer. Nothing to install. `--publish` needs git.
- Runs on Windows, macOS and Linux in [the repository's checks](../../.github/checks/), on small made-up files, at every change.

## Files

| File | What it is |
|---|---|
| [`Update-RepoPills.py`](Update-RepoPills.py) | The script |
| [`action.yml`](action.yml) | Makes this folder a step you can use in GitHub Actions |

## Setup

1. Let your tests write their results:

   | Language | How |
   |---|---|
   | TypeScript, JavaScript (Node 22) | `node --test --experimental-test-coverage --test-reporter=junit --test-reporter-destination=tests.xml --test-reporter=lcov --test-reporter-destination=coverage.lcov` |
   | Python | `python -m coverage run -m pytest --junitxml=tests.xml`, then `python -m coverage lcov` |
   | .NET | `dotnet test --logger "junit;LogFilePath=tests.xml" /p:CollectCoverage=true /p:CoverletOutputFormat=lcov` with the packages `JunitXml.TestLogger` and `coverlet.msbuild` (not tried here yet) |
   | Anything else | A count: `--tests "41/42"`. Godot has no coverage of its own, so a game gets the tests pill only |

2. In the workflow, publish them after a merge. Only this job may write to the repository:

   ```yaml
   pills:
     name: Pills for the README
     needs: site                       # the job that ran the tests and uploaded the two files as "test-results"
     if: ${{ !cancelled() && github.event_name == 'push' }}
     runs-on: ubuntu-latest
     timeout-minutes: 5
     permissions:
       contents: write
     concurrency:
       group: pills
     steps:
       - uses: actions/checkout@v7
       - uses: actions/download-artifact@v8
         with:
           name: test-results
       - uses: Deovandski/Deo-Scripts/Python/Update-RepoPills@main
         with:
           tests: tests.xml
           coverage: coverage.lcov
           source: |
             src/**/*.ts
             !src/**/*.test.ts
   ```

3. Put the pills in the README. They show up after the first merge:

   ```markdown
   [![Tests](https://raw.githubusercontent.com/OWNER/REPO/badges/tests.svg)](https://github.com/OWNER/REPO/actions)
   [![Coverage](https://raw.githubusercontent.com/OWNER/REPO/badges/coverage.svg)](https://github.com/OWNER/REPO/actions)
   ```

`@main` always takes the newest version of this script. To stay on one you have read, put its commit there instead.

## How to run it

**Option A: in GitHub Actions**, as above. With `publish: "false"` it only writes the numbers into the run's summary, which is handy on pull requests.

**Option B: on your computer** (safe: it only writes to the folder `pills`)

```bash
python3 Update-RepoPills.py --tests tests.xml --coverage coverage.lcov --source "src/**/*.ts"
```

**Option C: on your computer, and push them**

```bash
python3 Update-RepoPills.py --tests tests.xml --coverage coverage.lcov --publish
```

## Parameters / options

| Option | In the action | Default | What it does |
|---|---|---|---|
| `--tests FILE` | `tests` | none | JUnit XML files, or `passed/total` |
| `--coverage FILE` | `coverage` | none | LCOV files |
| `--source PATTERN` | `source` | every file in the LCOV | Which files count. `!PATTERN` takes some out again |
| `--coverage-label TEXT` | `coverage-label` | `coverage` | What the coverage pill says on the left |
| `--publish` | `publish` | off (on in the action) | Push the pills to their branch |
| `--branch NAME` | `branch` | `badges` | Which branch |
| `--remote NAME` | | `origin` | Which remote |
| `--out FOLDER` | | `pills` | Where the files go |

Each of the first three can be given more than once, or hold one pattern per line.

## Reading the results

- It prints the numbers and a table of the files, the least covered first. In GitHub Actions the same goes into the run's summary.
- The coverage pill is green from 80%, olive from 60%, amber from 40% and red below that.
- Exit code 1 when a file is missing or can't be read, or git refuses; 0 otherwise, also when tests failed: then the pill says so.

## How to modify it

- **Colours and limits:** `COLOURS`. The text is white, so keep them dark.
- **The look of a pill:** `pill()`.
- **Another result format:** `count_tests()` or `read_lcov()`.
