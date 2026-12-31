# New-DataverseSolution

Builds an unmanaged Dataverse solution (`.zip`) of tables, columns, choices, environment variables, views, forms, a model-driven app, security roles, plug-in assemblies, custom APIs and cloud flows from one JSON file, ready to import into Power Apps, plus a data package for starting rows. You describe them in JSON; the tool writes the solution XML the way Dataverse exports it, so you don't click each table, column, view and form together by hand in the maker portal. Each table gets its system columns (owner, created by, status and the rest), table settings and system relationships from `table-template.xml`, which comes from a real Dataverse export.

> [!IMPORTANT]
> Copy `example-solution.json` and change it for your project: `solution.uniqueName`, the `publisher` (its `prefix` and `optionValuePrefix` must match the publisher in your environment, or pass `--publisher-from` an exported solution), and the `tables`. The example builds a demo project tracker under a `demo` publisher.

## What it does / what it touches

- Reads the JSON file (and, with `--publisher-from`, an exported solution zip). It never connects to Dataverse.
- Writes one zip, `<UniqueName>_<version>_unmanaged.zip`, next to the JSON file (or where `-o` says). With `--keep-folder` it also writes the unpacked files. `--dry-run` writes nothing.
- If the file has `data`, it also writes `<UniqueName>_<version>_data.zip`: a Configuration Migration package of those rows, for `pac data import`. A solution can't carry rows itself. With `--data-csv` it also writes the rows as one CSV per table, for machines without `pac`.
- **Plug-in assemblies** you list are copied into the zip from your build output. The tool reads each DLL itself (its name, version, public key token and the classes that implement `IPlugin`), so the solution always matches the file. It doesn't compile anything.
- **Custom APIs** you list are added with their request parameters and response properties, linked to a plug-in class from those assemblies.
- **Cloud flows** you list are copied into the zip from their JSON files (the format Power Automate exports), with the **connection references** they use. The import doesn't carry connections: after importing, pick a connection for each connection reference, then turn the flows on. See **Cloud flows** below.
- The zip holds `solution.xml`, `customizations.xml`, `[Content_Types].xml`, a folder per environment variable, and, when listed, `PluginAssemblies/`, `customapis/` and `Workflows/`: the packed format the Power Apps import takes.
- Each table is a **standard, user-owned** table. Dataverse makes its default views (Active, Quick Find, Lookup and the rest) and a default form when it creates the table; the tool never touches those.
- **Views** you list are added as public views. **Forms** you list are added as main forms, with fields in sections and tabs, and grids of related rows (subgrids).
- An **app** is a model-driven app with its own menu (areas, groups, tables). It shows only the views and forms you list for its tables, so the Dataverse defaults stay out of the way; set `allViews` to show them all.
- **Roles** are security roles with table privileges at the organization level unless you choose another. People also need the built-in **Basic User** role to open an app. A role's member privilege inheritance isn't set by the import (Dataverse ignores it in unmanaged solutions); change it on the role in Power Apps if you need team-based access.
- Views, forms, roles, rows and their grid cells get stable GUIDs made from their names, so a rebuild updates them instead of adding copies. Renaming one makes a new one; delete the old one in Power Apps.
- Every lookup gets a one-to-many relationship, named `<Table>_<Column>_<Target>` unless you give `relationshipName`.
- Choice values are numbered from the publisher's option value prefix: prefix `12345` gives `123450000`, `123450001`…
- It checks the file first and stops with a list of problems: names without the publisher prefix, names used twice, unknown column types, a choice or default that doesn't exist, a lookup with no target, a view or form column that isn't in its table, a grid without a view or a lookup back to the form's table, an app role that isn't defined, a data row that points at a row that isn't loaded, a text or memo column longer than Dataverse allows, an assembly that is missing, unsigned or has no plug-in class, a custom API without the prefix, with an unknown parameter type, an optional response property, or a plug-in class that isn't in the assemblies, a connection reference without the prefix or connector, a flow file that is missing or isn't a flow, or a flow that uses a connection reference you didn't list.

Importing an unmanaged solution adds or updates what's in it. It never deletes tables or columns that are already in the environment. Dataverse won't import an unmanaged solution over a managed one with the same unique name: delete the managed one first.

## Requirements

- Python 3.9+. Standard library only.
- For plug-ins: an assembly you have built and strong-name signed (a .NET Framework 4.6.2 class library referencing `Microsoft.CrmSdk.CoreAssemblies`, with `SignAssembly` on). The tool reads the DLL; it needs no .NET to do so.
- To import the result: a Power Apps environment where you can import solutions (System Customizer or System Administrator).
- Tested on Linux: the output was checked against a real Dataverse export, column by column. The plug-in and custom API layout was checked against a real export that carries both, and the DLL reader against .NET's own answer for several assemblies. The example also builds on Windows and macOS in [the repository's checks](../../.github/checks/). Each new kind of table you build should get a test import into a development environment before anything else.

## Files

| File | What it is |
|---|---|
| `New-DataverseSolution.py` | The tool |
| `table-template.xml` | A standard user-owned table as Dataverse exports it, with placeholders. Derived from a table in the [Microsoft Power Platform CoE Starter Kit](https://github.com/microsoft/coe-starter-kit) (MIT License, Copyright (c) Microsoft Corporation) |
| `example-solution.json` | A demo solution to copy: a Project table with each kind of column, a Task table that looks up to it, their views and forms (the Project form shows its tasks in a grid), two roles, a Project Tracker app, a cloud flow and a few starting rows |
| `example-flow.json` | The demo's cloud flow: every morning it counts the tasks that are past their due date |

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

**Option D: load the starting rows (after the solution import)**

```bash
pac auth create --environment https://yourorg.crm.dynamics.com
pac data import --data MySolution_1_0_0_0_data.zip
```

Rows keep the same GUID on every build, so loading the package again updates them instead of adding copies. The Configuration Migration tool (`pac tool cmt`) loads the same zip if you prefer a window.

`pac data` only exists in the Windows (.NET Framework) build of the Power Platform CLI. Without it, write CSV files and load them in the app:

```bash
python3 New-DataverseSolution.py my-solution.json --data-csv starting-rows
```

Then in the app, open each table's grid, choose **Import from CSV** (it may sit under **Import from Excel** or the **⋯** menu), pick the file, check the mapping and finish. Load a table before the tables that look up to it. CSV imports give rows new random IDs, so loading a file twice adds copies; use the data zip where you can.

**Option E: a solution with a plug-in and a custom API**

Build the plug-in project first (`dotnet build -c Release`), then point the JSON at the DLL:

```json
"pluginAssemblies": [
  {"path": "../MyPlugins/bin/Release/net462/Contoso.Plugins.dll"}
],
"customApis": [
  {
    "uniqueName": "contoso_CloseProject",
    "displayName": "Close Project",
    "description": "Closes a project and its open tasks.",
    "plugin": "Contoso.Plugins.CloseProject",
    "requestParameters": [
      {"uniqueName": "ProjectId", "type": "guid", "displayName": "Project ID"},
      {"uniqueName": "Reason", "type": "string", "optional": true}
    ],
    "responseProperties": [
      {"uniqueName": "ClosedTasks", "type": "int"}
    ]
  }
]
```

Raise the solution `version` each time the DLL changes, and import as usual.

To try the tool first, build the demo: `python3 New-DataverseSolution.py example-solution.json --dry-run`.

## Parameters / options

| Option | Default | What it does |
|---|---|---|
| `config` | (required) | The solution JSON file |
| `-o`, `--output` | `<UniqueName>_<version>_unmanaged.zip` next to the JSON | The zip to write |
| `--publisher-from` | off | Take the publisher from an exported solution zip instead of the JSON `publisher` |
| `--keep-folder` | off | Also write the unpacked files to this folder, to read or diff them |
| `--data-output` | `<UniqueName>_<version>_data.zip` next to the zip | The data package to write, when the file has `data` |
| `--data-csv` | off | Also write the `data` rows to this folder as one CSV per table, headed with display names, for **Import from CSV** in an app |
| `--dry-run` | off | Check the file and list what it would build; write nothing |

### The JSON file

| Key | What it is |
|---|---|
| `solution` | `uniqueName`, `displayName`, `version` (`1.0.0.0` form; raise it on each import), `description` |
| `publisher` | `uniqueName`, `displayName`, `prefix`, `optionValuePrefix` (10000–99999). Not needed with `--publisher-from` |
| `language` | Language code for every label, default `1033` (English) |
| `choices` | Global choices: `name`, `displayName`, `description`, `options` (a list of labels) |
| `environmentVariables` | `schemaName`, `displayName`, `description`, `type` (`string`, `number`, `boolean` or `json`), `required`, `defaultValue` (for `json`, an object or array is written as JSON text). Leave secrets out of `defaultValue`: it travels in the zip; set them as current values in each environment |
| `tables` | `schemaName`, `displayName`, `pluralName`, `description`, `entitySetName` (default: lower-case name + `s`), `primaryName` (`schemaName`, `displayName`, `maxLength`, `required`), `columns`, and optionally `views` and `forms` |
| `roles` | `name`, `level` (`organization` by default; or `businessunit`, `parentchild`, `user`), `tables`: `{"table": access}` where access is `read` (Read, AppendTo), `write` (Create, Read, Write, Append, AppendTo), `full` (all eight) or a list such as `["Read", "Write"]`. `privileges`: extra privilege names, for example `prvReadSdkMessage` |
| `apps` | `uniqueName` (with the prefix), `displayName`, `description`, `roles` (role names), `areas`: `[{"name", "groups": [{"name", "tables": [...]}]}]`, `allViews` |
| `data` | `[{"table", "rows": [{column: value}]}]`. Each row needs its primary name, which identifies it. Choices take labels, yes/no takes `true`/`false`, and a lookup takes the primary name of a row loaded in the same file |
| `pluginAssemblies` | `[{"path", "types"}]`. `path`: the built DLL, relative to the JSON file. `types`: the plug-in classes to register (full names); leave it out to register every public class that implements `IPlugin`, directly or through a base class |
| `customApis` | See **Custom APIs** below |
| `connectionReferences` | `[{"logicalName", "displayName", "connector"}]`. `logicalName` starts with the prefix; `connector` is the connector's API name, such as `shared_commondataserviceforapps` (Dataverse) or `shared_office365`, or its full `/providers/...` id |
| `flows` | `[{"name", "file", "on"}]`. See **Cloud flows** below |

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

**Views** (`views` on a table):

| Key | What it is |
|---|---|
| `name`, `description` | Shown in the view picker |
| `columns` | Column names, or `{"column", "width"}`. Table columns plus `createdon`, `modifiedon`, `createdby`, `modifiedby`, `ownerid`, `statecode`, `statuscode`. File columns can't be shown |
| `filter` | `[{"column", "operator", "value"}]`, all must match. Operators: `eq` (default), `ne`, `gt`, `ge`, `lt`, `le`, `like`, `not-like`, `null`, `not-null`, `in` and `not-in` (value is a list), `eq-userid`, `ne-userid`, `today`, `yesterday`, `this-week`, `this-month`, `last-x-days`, `next-x-days`. Choices take labels |
| `sort` | `[{"column", "descending"}]`; default: the primary name |
| `activeOnly` | Only active rows (default `true`) |

**Forms** (`forms` on a table): `name`, `description`, and `tabs`: `[{"name", "sections": [...]}]` (or `sections` alone for one tab called General). A section has a `name` and either `fields` (column names, or `{"column", "label", "readOnly"}`) or a `subgrid`: `{"table", "view", "rows", "lookup"}`, a grid of the rows in `table` that point back at this one through `lookup` (needed only when that table has more than one lookup here), shown through one of that table's `views`. File columns can't go on a form yet: add them in the form designer.

**Custom APIs** (`customApis`):

| Key | What it is |
|---|---|
| `uniqueName` | With the prefix, for example `contoso_CloseProject`. It is also the message name you call |
| `displayName`, `description` | Shown in the maker portal |
| `plugin` | Full name of the plug-in class that runs it, from `pluginAssemblies`. Leave it out for an API with no code of its own |
| `binding` | `"global"` (default), `{"entity": "contoso_project"}` (bound to one row) or `{"collection": "contoso_project"}` |
| `function` | `true` for a function (called with GET, no side effects); default `false`, an action |
| `private` | `true` hides it from the metadata other people see; default `false` |
| `stepType` | Other plug-ins on this message: `none` (default), `asyncOnly` or `syncAndAsync` |
| `executePrivilege` | A privilege name callers need, for example `prvReadcontoso_project` |
| `workflowAction` | `true` to offer it as a classic workflow step |
| `requestParameters` | `[{"uniqueName", "type", "displayName", "description", "optional", "table"}]` |
| | Lengths: the API's `description` up to 300 characters and `displayName` up to 100; each parameter's and property's `description` and `displayName` up to 100. Dataverse rejects the whole import past these, so the tool refuses them first |
| `responseProperties` | `[{"uniqueName", "type", "displayName", "description", "table"}]`; no `optional` here, Dataverse rejects it |

Parameter types: `bool`, `datetime`, `decimal`, `entity`, `entitycollection`, `entityreference`, `float`, `int`, `money`, `picklist`, `string`, `stringarray`, `guid`. `table` limits an `entity` or `entityreference` to one table.

### Cloud flows

| Key | What it is |
|---|---|
| `name` | The flow's name in Power Automate. Its GUID is made from the name, so a rebuild updates the same flow |
| `file` | The flow's JSON, relative to the JSON file: `{"properties": {"connectionReferences": {...}, "definition": {...}}, "schemaVersion": "1.0.0.0"}`, the same as the file under `Workflows/` in an exported solution |
| `on` | `true` to import it turned on. Default `false`: a flow can't run until its connection references have connections, so import it off, set the connections, then turn it on |

The easiest way to get a flow's JSON is to build it in Power Automate inside a solution, export the solution and copy the file from `Workflows/`. Each `connectionReferenceLogicalName` in it must be in `connectionReferences`; the tool stops if one isn't. In a flow's actions, `host.connectionName` is the key in the flow's `connectionReferences` (for example `shared_commondataserviceforapps`), not the reference's logical name. The tool copies the flow as it is and doesn't check its actions; Power Automate checks them when you turn it on or open it.

## Reading the results

- Printed: the solution, publisher and counts, one line per table with its columns, then the views, forms, roles, app, data rows, each plug-in assembly with its full name and classes, each custom API with its parameters, each connection reference and flow (and whether it imports off), and the paths written.
- If the import says a plug-in type isn't found in the assembly, the DLL in the zip isn't the one the classes were read from: rebuild the solution after every plug-in build.
- A flow that imports off shows as **Off** in the solution. Open each connection reference in the solution, choose or create a connection, then turn the flow on. If turning it on fails, Power Automate names the action and the problem.
- Problems in the file go to stderr, all at once, and the exit code is 1. Nothing is written.
- If the import fails in Power Apps, download its log (**Download log file** on the failed import). It names the component and the reason, and the matching XML is easiest to find with `--keep-folder`.

## How to modify it

- **A new column type:** add a branch in `column_xml()` with its `<Type>` and type-specific elements, and the name to `COLUMN_TYPES`. The easiest way to get the elements right is to add that kind of column to a table in the portal, export the solution and copy them from `customizations.xml`.
- **Table settings** (auditing, change tracking, mobile, quick create): edit `table-template.xml`. It applies to every table.
- **Organization-owned or other kinds of table:** export one from Dataverse and make a second template from it, using the same placeholders. The system columns and relationships differ (no owner columns), so `system_relationships()` needs its own list too.
- **A form control for another column type:** add its class id to `CONTROL` (Microsoft's form XML schema lists them).
- **Default views and forms:** the tool never sends Quick Find, Lookup or other system views, because Dataverse made them when it created the table, with GUIDs only your environment knows; sending new ones would add copies. To change them, export the solution after the first import and edit them in Power Apps.
- **Plug-in steps** (code that runs on create, update and so on) aren't built: custom APIs need none. They would go in `SdkMessageProcessingSteps` after `SolutionPluginAssemblies`; copy the layout from an export.
- **The DLL reader** (`read_assembly()`) reads the ECMA-335 metadata tables up to Assembly. If a future .NET adds columns to those tables, update `TABLE_COLUMNS`.
- **Flows** are written by `flow_parts()` (the `<Workflow>` entry and the file under `Workflows/`) and connection references by `connection_reference_xml()`. Only modern cloud flows (category 5) are built; classic workflows, business process flows and desktop flows have other categories and their own XML.
- **Not built:** many-to-many relationships, alternate keys, charts, dashboards, business rules, quick create and quick view forms. They go in `customizations.xml` beside the tables; copy their layout from an export.
- The template's `IntroducedVersion` values are set to the solution version, and every label uses `language`.
