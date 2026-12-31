# Test-PowerAppsYaml

Checks Power Apps canvas screens written as source YAML (`.pa.yaml`) before you paste them into Power Apps Studio. It finds what would otherwise show up only after the paste, as a page of App checker errors: duplicate control names, references to controls or variables that don't exist, unclosed strings and brackets, and Dataverse mistakes Studio refuses, such as a lookup written by its logical name or compared with a record. It also reads the App checker results out of an app saved from Studio (`.msapp`), so you can go through every error at once instead of opening them one by one in the panel.

> [!IMPORTANT]
> The Dataverse checks need your solution described in a [New-DataverseSolution](../New-DataverseSolution/) JSON file (`--solution`). Without one, the tool checks the YAML, names, variables and brackets only. For the schema check, download Microsoft's schema first (see **Setup**).

## What it does / what it touches

- Reads the `.pa.yaml` files you name (or every `.pa.yaml` in the folders you name), and optionally a schema and a solution JSON. It writes nothing and never connects to Power Apps.
- **YAML and schema:** each file must read as YAML and hold screens under `Screens:`, the form Studio pastes as new screens. With `--schema` it is validated against Microsoft's pa.yaml v3.0 schema.
- **Names:** control names must be unique across all the files. If you paste a name that's already in the app, Studio renames the copy (`btnSave_1`), and the formulas that use the name point at the wrong control.
- **Formulas:** each property must start with `=`, and its strings, quoted names and brackets must close.
- **Control references:** names that look like your controls (the same lowercase start, such as `prj` in `prjClose`) must be controls in the files.
- **Variables:** a context variable read on a screen must be set with `UpdateContext` on that screen, because context variables belong to one screen. A global must be `Set` somewhere, and a collection filled with `Collect` or `ClearCollect`. Variables are recognised by the start their names share (`loc`, `gbl`, `col`).
- **With `--solution`:**
  - Quoted table names must be tables in the solution, by plural display name.
  - Choice values must be options of their choice, for example `'Project Status'.Closed`, and for a local choice `'Priority (Tasks)'.High`.
  - Columns written by logical name must exist.
  - Lookups must use their display name and must not be compared with a record (see **What Studio refuses** below).
- **`--msapp`:** opens the saved app (a zip) and prints the App checker results Studio stored in it (`AppCheckerResult.sarif`), grouped by control and property. Errors are listed; warnings, delegation hints and accessibility tips are counted, and listed with `--all`.

## What Studio refuses (and the checker now catches)

These came from a real client app. Each passed the schema and still failed in Studio:

| Written as | Studio says | Write it as |
|---|---|---|
| `Filter(Tasks, demo_project = …)`: a **lookup** by its logical name | Name isn't valid | The lookup's display name, `'Project'`. Logical names are fine for ordinary columns (`demo_status`) and IDs |
| `'Project' = locProject`: a lookup compared with a record | Incompatible types for comparison: Record, Record | Compare IDs: `'Project'.demo_projectid = locProject.demo_projectid` |
| `OnSelect: =UpdateContext({locX: 1})` on one line | (the YAML doesn't read) | A block: `OnSelect: \|-` with the formula on the next line. Any formula with `: ` or ` #` needs it |

One more that the checker can't see, because it needs types: in `IfError(value, fallback)`, the fallback must end with the same type as the value. A fallback ending with `Patch(…)` (a record) after a value ending with `UpdateContext(…)` (true or false) fails with "The function 'IfError' has some invalid arguments". End both the same way, for example with an `UpdateContext`.

## Requirements

- Python 3.9+ with PyYAML (`pip install pyyaml`).
- For `--schema`: jsonschema (`pip install jsonschema`).
- Tested on Linux against a client's canvas app (three generated screens, 162 controls, and the app saved from Studio before and after fixing its errors) and on the example here. The example also runs on Windows and macOS in [the repository's checks](../../.github/checks/).

## Files

| File | What it is |
|---|---|
| `Test-PowerAppsYaml.py` | The checker |
| `example-screen.pa.yaml` | A screen for the demo Project Tracker solution in [New-DataverseSolution](../New-DataverseSolution/): a list of projects, a task count and a Close button |

## Setup

1. `pip install pyyaml jsonschema`
2. Download Microsoft's schema next to your screens (it changes rarely; download it again if Studio adds features you use):
   ```bash
   curl -sSLO https://raw.githubusercontent.com/microsoft/PowerApps-Tooling/refs/heads/master/schemas/pa-yaml/v3.0/pa.schema.yaml
   ```
3. For the Dataverse checks, have your solution's JSON file. If you build the solution with New-DataverseSolution, it's the file you build from.

## How to run it

**Option A: check screens before pasting them**
```bash
python3 Test-PowerAppsYaml.py screens/ --schema pa.schema.yaml --solution my-solution.json
```

**Option B: just the YAML, names and variables** (no solution file)
```bash
python3 Test-PowerAppsYaml.py scrHome.pa.yaml scrEdit.pa.yaml
```

**Option C: the example**
```bash
python3 Test-PowerAppsYaml.py example-screen.pa.yaml --solution ../New-DataverseSolution/example-solution.json
```

**Option D: read the App checker results of an app.** In Studio, choose File > Save as > This computer, then:
```bash
python3 Test-PowerAppsYaml.py --msapp "My App.msapp"
python3 Test-PowerAppsYaml.py --msapp "My App.msapp" --all
```

## Parameters / options

| Option | What it does |
|---|---|
| `paths` | `.pa.yaml` files, or folders holding them |
| `--schema FILE` | Validate against Microsoft's pa.yaml schema |
| `--solution FILE` | A New-DataverseSolution JSON file: table, column, lookup and choice checks |
| `--msapp FILE` | Print the App checker results saved in an `.msapp` instead of checking YAML |
| `--all` | With `--msapp`, also list warnings, hints and accessibility tips |

## Reading the results

- Screen and control counts, the control types used, then `PROBLEMS: none` or a numbered list, one problem per line with the control and property it's in.
- With `--msapp`: the app's screens, the number of errors and of warnings and hints, then the errors as `screen.control.Property: message`, with `(xN)` when the same message repeats in one property.
- Exit code 0 when there are no problems (or, with `--msapp`, no App checker errors), 1 otherwise, so it can run in CI.

## How to modify it

- **Dataverse checks** are in `check_solution()`, and the solution is read by `load_solution()`. To check a solution described another way, return the same dictionary: tables, columns, lookups and choices.
- **Control and variable recognition** relies on names sharing a lowercase start (`prjClose`, `locProject`). If your app names things differently, change `prefix_of()` and the patterns in `check_files()`.
- **App checker messages** come from the rules stored in the `.sarif`. When a rule has no text there, the tool prints the rule id with its arguments (`describe()`).
- The schema check skips `check_schema()` on purpose: one pattern in Microsoft's schema, used only for code components, isn't valid as a Python regular expression.
