# Remove-GitHistoryFiles

Removes old pictures, and any other big files you name, from a git repository's **history**, then force-pushes the cleaned history. Resizing photos or removing their location (GPS) only fixes the latest commit: every older version stays in the history, so the repository stays just as big and anyone who clones it can still read where the old photos were taken. This script cleans the history itself, step by step: it mirrors the repository, reports what would go, rewrites the mirror with git-filter-repo after you type `REWRITE`, checks that the latest files didn't change, and pushes after you type `PUSH`. A `-ReportOnly` mode does the checks and the report and changes nothing.

> [!IMPORTANT]
> **This rewrites the repository's history, for everyone.** Every commit from the first changed one gets a new id, open pull requests break, and links to old commits stop working.
>
> - **Start with `-ReportOnly`**, and read `drop-report.csv`.
> - **Merge or close open pull requests first**, and make sure nobody pushes while it runs.
> - **Afterwards, delete and re-clone every copy of the repository** (your computers, teammates, CI caches, AI sessions). One push from an old clone brings every dropped file back.
> - **Make a backup first** if you might want the old files: `-ExportDroppedTo` saves a copy of everything that goes.
>
> There's nothing to change in the script itself: you give it the repository's URL each time.

## What it does

The work happens in a separate mirror clone (in your TEMP folder by default), never in your working copy.

| Step | What happens |
|---|---|
| 1. Tools | Checks git, Python and git-filter-repo 2.47 or newer (offers to install it with pip). For GitHub repos, lists open pull requests with `gh`, if you have it. |
| 2. Mirror | `git clone --mirror` of the whole history: every branch, tag and pull request ref. |
| 3. Report | Works out what would go (below), prints the totals and writes `drop-report.csv` and `blobs-to-drop.txt`. |
| 4. Export | With `-ExportDroppedTo`: saves a copy of every file that would go, plus `manifest.csv`. |
| 5. Rewrite | After you type `REWRITE`: `git filter-repo --sensitive-data-removal --strip-blobs-with-ids`. Then checks that the latest commit of every branch and tag has exactly the same files as before, and stops if not. |
| 6. Push | After you type `PUSH`: `git push --force --mirror`, then checks that the server has the new history on every branch and tag. Writes `github-support-request.txt`. |

**What goes** (pictures are `jpg jpeg png gif webp heic heif avif tif tiff`, see `-Extensions`):

- Every **older version** of a picture that's still in the repository, for example the full-size originals you replaced with [resized](../Resize-Photos/) copies, or the copies from before you [removed their GPS](../Remove-PhotoGps/).
- Every picture that's **no longer in the repository** (removed or renamed) and still holds a **GPS location**.
- With `-IncludeDeleted`: every picture that's no longer in the repository, with or without a location.
- With `-DropPatterns`: every version of the files you name, of any type (for example `'*.xcf'` art sources you've moved to a home server). They must already be removed from every branch: the script stops and lists them if they aren't.

**What stays:** every file in the latest commit of every branch and tag, byte for byte, plus all other history. Only file contents are dropped: the commits, their messages, authors and dates stay (with new ids).

## Requirements

- Windows PowerShell 5.1 (comes with Windows 10 and 11) or PowerShell 7
- [Git for Windows](https://git-scm.com)
- [Python 3](https://www.python.org/downloads/) (tick "Add python.exe to PATH") for git-filter-repo 2.47 or newer. The script installs git-filter-repo with `pip install --upgrade git-filter-repo` if you say yes.
- Optional: the [GitHub CLI](https://cli.github.com) (`gh`), to list open pull requests
- Push access to the repository, and force pushes allowed on its protected branches while it runs
- Disk space for the whole history in the work folder, and for the export if you use one
- No admin rights

## Files

| File | What it is |
|---|---|
| [`Remove-GitHistoryFiles.ps1`](Remove-GitHistoryFiles.ps1) | The script |
| [`Remove-GitHistoryFiles_Runner.cmd`](Remove-GitHistoryFiles_Runner.cmd) | Double-click launcher: asks for the URL, then runs step by step |

## Setup (once)

1. Install Git and Python (see *Requirements*). The script handles git-filter-repo.
2. Put both files in the same folder, anywhere.
3. If the pictures should be smaller or without GPS on the branch too, do that **first** and push it: run [Resize-Photos](../Resize-Photos/) and [Remove-PhotoGps](../Remove-PhotoGps/) in your working copy, commit, push, merge. Then the old full-size and GPS versions are "older versions" and this script drops them.

## How to run it

### Option A: double-click the runner

Double-click **`Remove-GitHistoryFiles_Runner.cmd`** and paste the repository's URL when it asks. It goes all the way unless you stop it at a `REWRITE` or `PUSH` question (type anything else to stop). To start with the safe report, run it from a command prompt:

```bat
Remove-GitHistoryFiles_Runner.cmd -Repo https://github.com/you/your-repo.git -ReportOnly
```

### Option B: run it from PowerShell

```powershell
Unblock-File .\Remove-GitHistoryFiles.ps1
# 1. Safe: report only, changes nothing.
powershell -ExecutionPolicy Bypass -File .\Remove-GitHistoryFiles.ps1 -Repo https://github.com/you/your-repo.git -ReportOnly
# 2. Do it, keeping a copy of what goes, and dropping old art sources too.
powershell -ExecutionPolicy Bypass -File .\Remove-GitHistoryFiles.ps1 -Repo https://github.com/you/your-repo.git `
    -DropPatterns '*.xcf','*.psd' -ExportDroppedTo 'D:\your-repo dropped files'
```

### Parameters

| Parameter | What it does |
|---|---|
| `-Repo <url>` | The repository's clone URL. Asked for if left out. |
| `-WorkDir <folder>` | The work folder. Default `%TEMP%\git-history-cleanup`. A folder left from an earlier run is deleted (after you type `DELETE`). |
| `-Extensions <list>` | File types that count as pictures. Default `jpg, jpeg, png, gif, webp, heic, heif, avif, tif, tiff`. |
| `-DropPatterns <list>` | Extra files to drop from all history, as wildcards on the path inside the repo (`*` matches across folders, case doesn't matter): `'*.xcf'`, `'art/sources/*'`. |
| `-IncludeDeleted` | Also drop pictures that are no longer in the repo even when they have no location. |
| `-ExportDroppedTo <folder>` | Save a copy of everything that would go first (same folders as in the repo, each name with its short id added, plus `manifest.csv`). Works with `-ReportOnly`. |
| `-ReportOnly` | Check and report only. Nothing is rewritten or pushed. |

## Reading the results

In the work folder:

| File | Contents |
|---|---|
| `drop-report.csv` | One row per file version that goes: id, size, reason, whether it has GPS, path |
| `blobs-to-drop.txt` | The ids handed to git-filter-repo |
| `run.log` | The whole run, as shown on screen |
| `push-out.log`, `push-err.log` | git's push output |
| `github-support-request.txt` | The request text for GitHub Support (see below) |
| `mirror.git\` | The mirror. `REWRITTEN.txt` next to it means it has been rewritten. |

During the push, **refused pull request refs are expected** on GitHub: it keeps `refs/pull/*` read-only, so the old commits stay reachable from closed pull requests until GitHub Support removes them. Anything else refused is a problem, and the script tells you how to push again from the mirror.

**Exit codes:** `0` = done (or report only), `1` = stopped or failed (the red message says where; nothing past that point changed), `2` = bad option.

**Afterwards:**

1. Turn branch protection (no force pushes) back on.
2. Clone the repository again everywhere. Rename each old folder first and keep it until you're sure; never push from it.
3. On GitHub, open a request at [support.github.com/request](https://support.github.com/request) with the text from `github-support-request.txt`, so they purge the old pull request diffs and cached views (GitHub's [Removing sensitive data](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository) page describes this). Until then the repository's size on GitHub may not drop.

## How to modify it

- **What counts as a picture:** `-Extensions` (default in the `param()` block).
- **What goes:** the loop after `# Every blob in history` sorts each old file version into a reason. To drop older versions of every file type, not just pictures, remove the `if ($Extensions -notcontains $ext) { continue }` line (and read the report carefully).
- **GPS detection:** `Test-JpegGps` looks for latitude or longitude entries (tags 1 to 4) in a JPEG's GPS block. It's the same reading as [Remove-PhotoGps](../Remove-PhotoGps/), copied so this script stands alone.
- **What's protected:** `$keep` holds every file in the latest commit of each branch and tag (`refs/heads`, `refs/tags`). Don't narrow it: the tree check after the rewrite relies on it.
- **Other hosts:** it works with any git server. The pull request list, the force-push hint and the Support request are GitHub only.

Ported from `scripts/photos-history-rewrite.mjs` and `photos-history-rewrite.ps1` in [Deovandski/Deovandski](https://github.com/Deovandski/Deovandski), where the Node version shrank the history and took every GPS copy out of it. This version is pure PowerShell (no Node). It runs in Windows PowerShell 5.1 in [the repository's checks](../../.github/checks/) at every change, on made-up repositories, from the report to the push. Deovandski has also used it on a real repository on GitHub. It rewrites history, so still use `-ReportOnly` first.
