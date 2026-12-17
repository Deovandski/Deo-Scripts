# New-DataverseSolution

Builds an unmanaged Dataverse solution (`.zip`) of tables, columns, choices and environment variables from one JSON file, ready to import into Power Apps. You describe the tables in JSON; the tool writes the solution XML the way Dataverse exports it, so you don't click each table and column together by hand in the maker portal. Each table gets its system columns (owner, created by, status and the rest), table settings and system relationships from `table-template.xml`, which comes from a real Dataverse export.

> [!IMPORTANT]
> Copy `example-solution.json` and change it for your project: `solution.uniqueName`, the `publisher` (its `prefix` and `optionValuePrefix` must match the publisher in your environment, or pass `--publisher-from` an exported solution), and the `tables`. The example builds a demo project tracker under a `demo` publisher.

## What it does / what it touches

- Reads the JSON file (and, with `--publisher-from`, an exported solution zip). It never connects to Dataverse.
- Writes one zip, `<UniqueName>_<version>_unmanaged.zip`, next to the JSON file (or where `-o` says). With `--keep-folder` it also writes the unpacked files. `--dry-run` writes nothing.
- The zip holds `solution.xml`, `customizations.xml`, `[Content_Types].xml` and a folder per environment variable: the packed format the Power Apps import takes.
- Each table is a **standard, user-owned** table. Forms and views are left out; Dataverse makes the default ones when it creates the table.
- Every lookup gets a one-to-many relationship, named `<Table>_<Column>_<Target>` unless you give `relationshipName`.
- Choice values are numbered from the publisher's option value prefix: prefix `12345` gives `123450000`, `123450001`…
- It checks the file first and stops with a list of problems: names without the publisher prefix, names used twice, unknown column types, a choice or default that doesn't exist, a lookup with no target.

Importing an unmanaged solution adds or updates what's in it. It never deletes tables or columns that are already in the environment. Dataverse won't import an unmanaged solution over a managed one with the same unique name: delete the managed one first.

## Requirements

- Python 3.9+. Standard library only.
- To import the result: a Power Apps environment where you can import solutions (System Customizer or System Administrator).
- Tested on Linux: the output was checked against a real Dataverse export, column by column. It hasn't been run on Windows or macOS, and each new kind of table you build should get a test import into a development environment before anything else.

## Files

| File | What it is |
|---|---|
| `New-DataverseSolution.py` | The tool |
| `table-template.xml` | A standard user-owned table as Dataverse exports it, with placeholders. Derived from a table in the [Microsoft Power Platform CoE Starter Kit](https://github.com/microsoft/coe-starter-kit) (MIT License, Copyright (c) Microsoft Corporation) |
| `example-solution.json` | A demo solution to copy: a Project table with each kind of column, and a Task table that looks up to it |

## Setup

1. Find your publisher in Power Apps (**Solutions > Publishers**): its name, prefix and choice value prefix. Or export any solution from that publisher and use `--publisher-from`.
2. Copy `example-solution.json` and replace the demo tables with yours. Every table, column, choice and environment variable name must start with the prefix and an underscore, for example `contoso_Invoice`.
3. Keep the JSON file in source control: change it and rebuild, rather than editing tables in the portal and the file separately.

## How to run it

**Option A: check the file and see what it would build (writes nothing)**

```bash
python3 New-DataverseSolution.py my-solution.json --dry-run
```

**Option B: build the zip**

```bash
python3 New-DataverseSolution.py my-solution.json
```

On Windows: `py New-DataverseSolution.py my-solution.json`.

**Option C: take the publisher from an exported solution**

```bash
python3 New-DataverseSolution.py my-solution.json --publisher-from MySolution_1_0_0_1_managed.zip
```

Then in Power Apps: **Solutions > Import solution**, pick the zip, and **Publish all customizations** when it finishes.

To try the tool first, build the demo: `python3 New-DataverseSolution.py example-solution.json --dry-run`.

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `config` | (required) | The solution JSON file |
| `-o`, `--output` | `<UniqueName>_<version>_unmanaged.zip` next to the JSON | The zip to write |
| `--publisher-from` | off | Take the publisher from an exported solution zip instead of the JSON `publisher` |
| `--keep-folder` | off | Also write the unpacked files to this folder, to read or diff them |
| `--dry-run` | off | Check the file and list what it would build; write nothing |

### The JSON file

| Key | What it is |
|---|---|
| `solution` | `uniqueName`, `displayName`, `version` (`1.0.0.0` form; raise it on each import), `description` |
| `publisher` | `uniqueName`, `displayName`, `prefix`, `optionValuePrefix` (10000–99999). Not needed with `--publisher-from` |
| `language` | Language code for every label, default `1033` (English) |
| `choices` | Global choices: `name`, `displayName`, `description`, `options` (a list of labels) |
| `environmentVariables` | `schemaName`, `displayName`, `description`, `type` (`string`, `number`, `boolean` or `json`), `required` |
| `tables` | `schemaName`, `displayName`, `pluralName`, `description`, `entitySetName` (default: lower-case name + `s`), `primaryName` (`schemaName`, `displayName`, `maxLength`, `required`) and `columns` |

Every column takes `type`, `schemaName`, `displayName`, `description`, and optionally `required`, `searchable` and `audit` (default on). The rest depend on the type:

| `type` | Dataverse type | Extra keys |
|---|---|---|
| `text` | Single line of text | `maxLength` (default 100), `format` (`text`, `email`, `url`, `phone`, `textarea`) |
| `memo` | Multiple lines of text | `maxLength` (default 4000, up to 1048576) |
| `int` | Whole number | `min`, `max` |
| `decimal` | Decimal number | `precision` (default 2), `min`, `max` |
| `bool` | Yes/No | `default` (`true`/`false`), `trueLabel`, `falseLabel` |
| `choice` | Choice, using a global choice | `choice` (its `name`), `default` (an option label) |
| `localchoice` | Choice, only for this column | `options` (labels), `default` (an option label) |
| `datetime` | Date and time | `behavior`: `userlocal` (default), `timezoneindependent` or `dateonly` |
| `date` | Date only | `behavior`: `dateonly` (default) or `userlocal` |
| `file` | File | `maxSizeKB` (default 32768 = 32 MB) |
| `lookup` | Lookup | `target` (a table's schema name), `onDelete`: `RemoveLink` (default), `Cascade` or `Restrict`, `relationshipName` |

A lookup's `target` can be a table already in the environment (for example `Account`): use its schema name. The tool notes it, because it can't check that table exists.

## Reading the results

- Printed: the solution, publisher and counts, one line per table with its columns, and the path of the zip.
- Problems in the file go to stderr, all at once, and the exit code is 1. Nothing is written.
- If the import fails in Power Apps, download its log (**Download log file** on the failed import). It names the component and the reason, and the matching XML is easiest to find with `--keep-folder`.

## How to modify it

- **A new column type:** add a branch in `column_xml()` with its `<Type>` and type-specific elements, and the name to `COLUMN_TYPES`. The easiest way to get the elements right is to add that kind of column to a table in the portal, export the solution and copy them from `customizations.xml`.
- **Table settings** (auditing, change tracking, mobile, quick create): edit `table-template.xml`. It applies to every table.
- **Organization-owned or other kinds of table:** export one from Dataverse and make a second template from it, using the same placeholders. The system columns and relationships differ (no owner columns), so `system_relationships()` needs its own list too.
- **Many-to-many relationships, forms, views, alternate keys:** not built. They go in `customizations.xml` beside the tables (`<EntityRelationships>`, `<FormXml>`, `<SavedQueries>`); copy their layout from an export.
- The template's `IntroducedVersion` values are set to the solution version, and every label uses `language`.
