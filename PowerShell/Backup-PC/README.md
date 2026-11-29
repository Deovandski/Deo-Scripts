# Backup-PC

Backs up a Windows PC's personal files and app settings to a network share (NAS), into a dated folder per machine:

```
<DestinationRoot>\<PC-Name>\<yyyy-MM-dd>
```

It uses `robocopy`, so it's fast and multi-threaded, and it never deletes anything at the destination. Running it twice on the same day just updates that day's folder.

> [!IMPORTANT]
> **Change the destination before you run it.** The default `DestinationRoot` is `\\DARKWATCH\Deep Storage\PC Backup`, which is my home server and won't exist on your network. Either edit the default in the `param()` block at the top of [`Backup-PC.ps1`](Backup-PC.ps1), or pass `-DestinationRoot '\\YOUR-NAS\Share\Folder'` every time you run it.

## What gets backed up

| Included | Excluded |
|---|---|
| Every user profile (all users when run as admin) plus `C:\Users\Public` | **Source code:** any folder that's a git repo (found anywhere in the profile), `~\source`, `~\go` |
| Documents, Desktop, Pictures, Videos, Music, Downloads, Favorites, Saved Games | **Build/dependency folders:** `node_modules`, `.nuget`, `.gradle`, `.venv`, `.vs`, `.idea` and similar |
| OneDrive files that are stored on the PC (cloud-only files are skipped, so nothing is forced to download) | **Installed software:** `AppData\Local\Programs`, Store app packages, installers (`*.exe`, `*.msi`, `*.iso`...) |
| App settings in `AppData\Roaming` and `AppData\LocalLow`, browser profiles (bookmarks, history, saved passwords) | **Windows files:** registry hives (`NTUSER.DAT`), `AppData\Local\Microsoft\Windows`, temp folders, recycle bin, legacy junctions |
| Dotfiles (`.gitconfig`, `.ssh`, `.aws`...), Windows Terminal settings, Sticky Notes | **Caches and lock files:** browser/GPU/web caches, cookies, open-tab sessions, Google Drive's cache, VM disks |
| Any extra folders you pass with `-AdditionalPaths` | |

It also writes a `_System` folder with:

- `installed-programs.csv`: everything in Add/Remove Programs
- `winget-packages.json`: reinstall your apps on a new PC with `winget import -i winget-packages.json`
- `HKCU-Software (<user>).reg`: your per-user registry settings, for reference
- your user environment variables, mapped drives, printers and OS info

## Requirements

- Windows 10 or 11 with Windows PowerShell 5.1 (built in) or PowerShell 7
- A network share you can write to
- Administrator rights are recommended (see below)

## Files

| File | What it is |
|---|---|
| [`Backup-PC.ps1`](Backup-PC.ps1) | The backup script |
| [`Backup-PC_Runner.cmd`](Backup-PC_Runner.cmd) | Double-click launcher: asks for admin rights and runs `Backup-PC.ps1` from the same folder |

## Setup (once)

1. **Put both files in one folder.** That can be a local folder like `C:\Scripts\`, or the backup share itself, like `\\YOUR-NAS\Share\PC Backup\`. Keeping them on the share means every PC on your network can run the same copy.
2. **Set your destination.** Edit the `$DestinationRoot` default in `Backup-PC.ps1` (see the warning above).
3. **Store the NAS login**, if your share needs one. Do this as the user who will run the backup:
   ```powershell
   cmdkey /add:<NAS-NAME> /user:<NAS-NAME>\<user> /pass
   ```

## How to run it

### Option A: double-click the runner (easiest)

Double-click **`Backup-PC_Runner.cmd`** and accept the administrator prompt. A window shows the progress, and when it's done it prints the exit code and waits for a key press.

To pass options, run the runner from a command prompt:

```bat
Backup-PC_Runner.cmd -DryRun
Backup-PC_Runner.cmd -KeepLast 8
```

### Option B: run it from PowerShell

Open **PowerShell as Administrator**, go to the folder with the script, unblock it, and run it. For example, with the script on the share:

```powershell
cd '\\YOUR-NAS\Share\PC Backup'
Unblock-File .\Backup-PC.ps1
powershell -ExecutionPolicy Bypass -File .\Backup-PC.ps1
```

Add options to the last line as needed. Use this option when an option needs quotes, which the runner can't pass through:

```powershell
powershell -ExecutionPolicy Bypass -File .\Backup-PC.ps1 -AdditionalPaths 'D:\Photos','E:\Archive'
```

### First time? Do a dry run

A dry run lists what would be copied and writes nothing to the NAS. Its logs go to `%TEMP%\PCBackup-DryRun-<date>`.

```powershell
powershell -ExecutionPolicy Bypass -File .\Backup-PC.ps1 -DryRun
```

### Why run as Administrator?

As admin, the script backs up **every** user profile and copies from a **Volume Shadow Copy** (a snapshot of the drive), so files that are open still get copied, like Outlook PSTs and browser databases. Without admin rights it backs up only the current user, and files that are in use get skipped.

### Parameters

| Parameter | What it does |
|---|---|
| `-DestinationRoot '<path>'` | Where backups go. Default is the author's server, so change it. |
| `-AdditionalPaths 'D:\Photos','E:\Archive'` | Extra folders to back up. They're stored under `Other\<Drive>\...`. |
| `-KeepLast 8` | Keep only the newest 8 dated backups for this PC and delete older ones. Default `0` keeps everything. Never runs after a run that failed outright. |
| `-CurrentUserOnly` | Back up only the user running the script, even as admin. |
| `-IncludeCodeRepos` | Don't skip git repos and dependency/build folders. |
| `-IncludeInstallers` | Don't skip `*.exe`, `*.msi`, `*.iso` and similar. |
| `-NoShadowCopy` | Copy live files even when running as admin. |
| `-SkipSystemInfo` | Don't write the `_System` exports. |
| `-Threads 16` | Robocopy threads (1 to 128). Lower it if the NAS struggles. |
| `-DryRun` | List what would be copied without copying anything. |

### Schedule it weekly

From an elevated PowerShell (the task runs while you're logged on, so it can use your stored NAS login). Point it at `Backup-PC.ps1`, not the runner, because the runner waits for a key press at the end:

```powershell
$a = New-ScheduledTaskAction -Execute 'powershell.exe' `
       -Argument '-NoProfile -ExecutionPolicy Bypass -File "C:\Scripts\Backup-PC.ps1"'
$t = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At 2am
Register-ScheduledTask -TaskName 'PC Backup to NAS' -Action $a -Trigger $t `
       -RunLevel Highest -User $env:USERNAME
```

## Reading the results

Each backup folder contains:

| File | What it tells you |
|---|---|
| `_Logs\backup-summary.log` | One line per step: what ran, its status, how long it took |
| `_Logs\failed-files.txt` | Exactly which files couldn't be copied (usually because they were in use) |
| `_Logs\excluded-code-repos.txt` | Every git repo that was skipped |
| `_Logs\robocopy-*.log` | Full robocopy log for each part |
| `backup-info.json` | Machine-readable summary of the run |

**Statuses**

| Status | Meaning |
|---|---|
| `OK` | Everything copied |
| `WARNINGS` | Robocopy found mismatches but nothing failed |
| `PARTIAL` | The backup completed, but some files were skipped. Check `failed-files.txt`. Running as admin fixes most of these. |
| `FATAL` | That part failed outright (for example, the NAS dropped off) |

**Exit codes** (for scheduled tasks or wrappers): `0` = clean, `3` = completed with skipped files, `1` = something failed outright, `2` = the share couldn't be reached.

## How to modify it

All exclusion rules are near the top of the script, under **EXCLUSION RULES**:

| List | Matches | Example use |
|---|---|---|
| `$ExcludeDirNames` | Folder **names**, wherever they appear | Add another cache folder name |
| `$CodeDirNames` | Folder names treated as code or build output (ignored with `-IncludeCodeRepos`) | Add `target` for Rust or Java builds |
| `$ProfileExcludes` | Folders **relative to each profile**, e.g. `AppData\Local\SomeApp` | Skip one app's data |
| `$ProfileCodeExcludes` | Profile-relative code and toolchain folders | Add `Projects` if that's where your code lives |
| `$ProfileFileExcludes` | Files relative to each profile | Skip an app's lock file |
| `$ExcludeFiles` | File name patterns (`*.ext`, `name*`) | Skip `*.log` |
| `$InstallerFiles` | Installer patterns (ignored with `-IncludeInstallers`) | |
| `$PackageAllowList` | Store-app folders under `AppData\Local\Packages` that **are** backed up | Keep another Store app's settings |

Some things to keep in mind:

- **Name-based exclusions match everywhere.** Excluding `Cache` also skips a folder called `Cache` in your Documents. Use `$ProfileExcludes` when you mean one specific folder.
- **`.ssh` and other dotfiles are backed up.** If you don't want SSH keys on the NAS, add `.ssh` to `$ProfileExcludes`.
- **Excluding something after the fact** doesn't remove it from older backups. It only affects new runs.
- **After changing the rules**, run `-DryRun` and check the robocopy logs before trusting the next real run.
- **If you rename `Backup-PC.ps1`**, update the `SCRIPT=` line in `Backup-PC_Runner.cmd` to match.
