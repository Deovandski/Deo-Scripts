# Backup-GitHubRepos

Backs up every **public** GitHub repository of a user as plain files, with no git history. It creates a dated folder, `Github Full Backup MM-dd-yyyy`, containing one folder per repository with a snapshot of its default branch. It works on a local disk, a mapped drive or a NAS share, and if a run gets interrupted, running it again the same day picks up where it left off.

> [!IMPORTANT]
> **Change the GitHub user before you run it.** The default `UserName` is `Deovandski`, which is my account. Either edit the default in the `param()` block at the top of [`Backup-GitHubRepos.ps1`](Backup-GitHubRepos.ps1), or pass `-UserName <your-github-name>` every time you run it.
>
> The examples below use `\\YOUR-NAS\Share\Github Backups`. Replace that with your own folder or share.

## What it does

For each public repo (forks and archived repos included, unless you exclude them):

- **Git method (preferred, used when Git is installed):** a shallow clone of the latest commit, including submodules and Git LFS files. Then every `.git` folder is deleted, so only plain files remain.
- **Zip method (fallback):** downloads GitHub's source archive of the default branch and extracts it. It's used automatically when Git isn't installed or a clone fails. Zip archives don't include submodule contents or LFS files.

Each repo is downloaded to a local staging folder (`%TEMP%` by default) and only then copied to the destination, so network shares stay fast. While a repo is being copied, its folder holds a `_BACKUP-INCOMPLETE.txt` marker, which is removed when the copy finishes.

The backup folder also gets:

| File | Contents |
|---|---|
| `_backup-summary.csv` | One row per repo: status, method, commit, size, notes |
| `_repos-metadata.json` | Raw GitHub API data: description, topics, license, dates |
| `_backup-log.txt` | Full console transcript |

**Private repositories are not backed up.** The script lists repos through the public API.

## Requirements

- Windows PowerShell 5.1 or PowerShell 7+ (Windows, macOS or Linux)
- Internet access to `api.github.com` and `github.com`
- **Recommended:** [Git for Windows](https://git-scm.com), which includes Git LFS. Without it, the script uses zip archives.
- No admin rights needed

## Files

| File | What it is |
|---|---|
| [`Backup-GitHubRepos.ps1`](Backup-GitHubRepos.ps1) | The backup script |
| [`Backup-GitHubRepos_Runner.cmd`](Backup-GitHubRepos_Runner.cmd) | Double-click launcher: runs the script and saves the backup **in the runner's own folder** |

## Setup (once)

1. **Put both files in the folder where you want backups to go**, for example `\\YOUR-NAS\Share\Github Backups\` or `D:\Backups\`. The dated backup folder is created next to them.
2. **Set your GitHub user.** Edit the `$UserName` default in `Backup-GitHubRepos.ps1` (see the warning above).
3. **Optional:** install Git for Windows for submodule and LFS support.

## How to run it

### Option A: double-click the runner (easiest)

Double-click **`Backup-GitHubRepos_Runner.cmd`**. It saves the backup in the folder the runner is in, including when that folder is a network share. When it's done, it prints the exit code and waits for a key press.

To pass options, run the runner from a command prompt:

```bat
Backup-GitHubRepos_Runner.cmd -ExcludeForks
Backup-GitHubRepos_Runner.cmd -UserName someone-else -Force
```

### Option B: run it from PowerShell

Go to the folder you want the backup in, unblock the script, and run it. The backup is created in the **current folder**:

```powershell
cd '\\YOUR-NAS\Share\Github Backups'
Unblock-File .\Backup-GitHubRepos.ps1
powershell -ExecutionPolicy Bypass -File .\Backup-GitHubRepos.ps1
```

Add options to the last line as needed, for example `-ExcludeForks -ExcludeArchived`. To save somewhere else without changing folder, use `-Destination D:\Backups`.

### Parameters

| Parameter | What it does |
|---|---|
| `-UserName <name>` | GitHub user to back up. Default is the author's account, so change it. |
| `-Destination <folder>` | Where the dated backup folder is created. Default is the current folder (or the runner's folder when using the runner). |
| `-Method Auto\|Git\|Zip` | `Auto` (default) uses Git when installed and falls back to zip. `Git` uses Git only. `Zip` uses archives only. |
| `-ExcludeForks` | Skip repos that are forks of someone else's. |
| `-ExcludeArchived` | Skip repos marked as archived. |
| `-Force` | Re-download repos that are already in today's backup. |
| `-Token <token>` | GitHub token, only needed if you hit the anonymous rate limit of 60 API calls per hour. Defaults to `$env:GITHUB_TOKEN`. |
| `-StagingPath <folder>` | Local scratch folder. Default `%TEMP%`. It needs room for the largest single repo and is emptied at the end. |

### Schedule it

Point the scheduled task at `Backup-GitHubRepos.ps1` with `-Destination`, not at the runner, because the runner waits for a key press at the end:

```powershell
$a = New-ScheduledTaskAction -Execute 'powershell.exe' `
       -Argument '-NoProfile -ExecutionPolicy Bypass -File "C:\Scripts\Backup-GitHubRepos.ps1" -Destination "\\YOUR-NAS\Share\Github Backups"'
$t = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At 3am
Register-ScheduledTask -TaskName 'GitHub Repos Backup' -Action $a -Trigger $t -User $env:USERNAME
```

## Reading the results

The console shows one line per repo, and `_backup-summary.csv` lists the same:

| Status | Meaning |
|---|---|
| `OK` | Backed up |
| `Empty` | The repo has no commits. An empty folder is created. |
| `Skipped` | Already in today's backup (use `-Force` to redo it) |
| `Failed` | Couldn't be downloaded. Run the script again to retry only the failed and incomplete repos. |

Notes in yellow flag partial results, like submodules that couldn't be downloaded or LFS files that are only pointer stubs.

**Exit codes:** `0` = every repo backed up, `1` = at least one repo failed.

## How to modify it

- **Default user:** change `$UserName` in the `param()` block.
- **Other defaults:** the rest of the `param()` block, for example change `$Method` to `'Zip'` to never use Git, or make `ExcludeForks` the default.
- **Backup folder name:** `$dateStamp` and the `"Github Full Backup $dateStamp"` line in the *Main* region. If you change the date format, keep it to one folder per day, or the resume logic will treat every run as new.
- **Which repos are listed:** `Get-PublicRepos` calls `/users/<name>/repos?type=owner`. To back up an organization instead, change the URL to `/orgs/<name>/repos`.
- **Copy behavior:** `Publish-Folder` uses robocopy on Windows (`/R:3 /W:5 /MT:16`). Lower `/MT` if your NAS struggles.
- **If you rename `Backup-GitHubRepos.ps1`**, update the `SCRIPT=` line in `Backup-GitHubRepos_Runner.cmd` to match.
