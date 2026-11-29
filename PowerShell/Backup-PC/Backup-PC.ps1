#Requires -Version 5.1
<#
.SYNOPSIS
    Backs up documents, personal files and app settings to a network share (NAS).

.DESCRIPTION
    Copies every user profile (plus C:\Users\Public and any extra paths you list) to:

        <DestinationRoot>\<PC-Name>\<yyyy-MM-dd>

    >>> CHANGE THIS: the default DestinationRoot ('\\DARKWATCH\Deep Storage\PC Backup')
    >>> is the author's home server. Edit the $DestinationRoot default in the param()
    >>> block below, or pass -DestinationRoot '\\YOUR-NAS\Share\Folder' every time.

    INCLUDED
      Documents, Desktop, Pictures, Videos, Music, Downloads, Favorites, Saved Games,
      OneDrive (files that are stored locally), AppData\Roaming and AppData\LocalLow
      (app settings, game saves), browser profiles (bookmarks, passwords DB, extensions'
      settings), dotfiles (.gitconfig, .ssh, .aws, ...), Windows Terminal settings,
      Sticky Notes, and anything else in the profile that isn't excluded below.

    EXCLUDED
      Source code ...... any folder that is a git repo (detected anywhere in the
                         profile), ~\source, ~\go, plus dependency/build folders
                         (node_modules, .nuget, .gradle, .venv, .vs, ...)
      Software ......... AppData\Local\Programs, UWP packages, installers
                         (*.exe, *.msi, *.iso ...), VM disks, package caches
      Windows .......... registry hives (NTUSER.DAT), AppData\Local\Microsoft\Windows,
                         temp folders, recycle bin, thumbnail/web/GPU/browser caches

    ALSO SAVED (in _System)
      Installed programs list (CSV), winget package export (re-install everything with
      "winget import"), HKCU\Software registry export, user environment variables,
      mapped drives and printers.

    Run as Administrator to (a) back up every user profile and (b) copy from a Volume
    Shadow Copy, so files that are open (Outlook PSTs, browser databases...) still copy.
    Without admin rights it backs up only the current user, live.

.PARAMETER AdditionalPaths
    Extra folders to back up, e.g. 'D:\Photos','E:\Archive'. Stored under Other\<Drive>\...

.PARAMETER KeepLast
    Keep only the newest N dated backups for this PC (0 = keep everything, the default).
    Pruning only happens after a run with no failures.

.PARAMETER DryRun
    List what would be copied (robocopy /L). Nothing is written to the NAS; logs go to %TEMP%.

.EXAMPLE
    .\Backup-PC.ps1
.EXAMPLE
    .\Backup-PC.ps1 -AdditionalPaths 'D:\Photos','E:\Archive' -KeepLast 8
.EXAMPLE
    .\Backup-PC.ps1 -DryRun

.NOTES
    Run it:   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Backup-PC.ps1

    If the NAS asks for credentials, store them once (as the user that runs the backup):
              cmdkey /add:<NAS-NAME> /user:<NAS-NAME>\<user> /pass

    Schedule weekly, from an elevated PowerShell (runs while you're logged on):
      $a = New-ScheduledTaskAction -Execute 'powershell.exe' `
             -Argument '-NoProfile -ExecutionPolicy Bypass -File "C:\Scripts\Backup-PC.ps1"'
      $t = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At 2am
      Register-ScheduledTask -TaskName 'PC Backup to NAS' -Action $a -Trigger $t `
             -RunLevel Highest -User $env:USERNAME
#>

[CmdletBinding()]
param(
    # CHANGE THIS to your own NAS / share. This default is the author's home server.
    [string]   $DestinationRoot = '\\DARKWATCH\Deep Storage\PC Backup',
    [string[]] $AdditionalPaths = @(),
    [switch]   $CurrentUserOnly,     # back up only the user running the script
    [switch]   $IncludeCodeRepos,    # don't skip git repos / dependency folders
    [switch]   $IncludeInstallers,   # don't skip *.exe, *.msi, *.iso ...
    [switch]   $NoShadowCopy,        # copy live files even when running as admin
    [switch]   $SkipSystemInfo,      # don't export programs list / registry / etc.
    [int]      $KeepLast = 0,
    [ValidateRange(1, 128)]
    [int]      $Threads = 16,
    [switch]   $DryRun
)

$ErrorActionPreference = 'Stop'

# ============================================================================
#  EXCLUSION RULES  (edit to taste)
# ============================================================================

# Folder NAMES skipped wherever they appear (caches, junk)
$ExcludeDirNames = @(
    'Cache', 'Caches', 'Code Cache', 'GPUCache', 'DawnCache', 'DawnWebGPUCache',
    'DawnGraphiteCache', 'GrShaderCache', 'GraphiteDawnCache', 'ShaderCache',
    'CacheStorage', 'Service Worker', 'CachedData', 'CachedExtensionVSIXs',
    'INetCache', 'Crashpad', 'CrashDumps', 'D3DSCache',
    'Safe Browsing Network', 'CRXTelemetry',        # browser internals, always locked/volatile
    'Sessions', 'Sessions_Encrypted',               # Chromium open-tab state (locked while running)
    'htmlcache', 'media_cache', 'DXCache', 'GLCache',
    '$RECYCLE.BIN', 'System Volume Information'
)

# Folder NAMES that are code / build / dependency output (skipped unless -IncludeCodeRepos)
$CodeDirNames = @(
    'node_modules', 'bower_components', '.git', '.svn', '.hg', '.vs', '.idea',
    '__pycache__', '.venv', 'venv', '.tox', '.pytest_cache', '.mypy_cache', '.ruff_cache',
    '.terraform', '.next', '.nuxt', '.angular', '.parcel-cache', '.svelte-kit',
    '.gradle', '.m2', '.nuget', '.cargo', '.rustup', '.npm', '.pnpm-store', '.yarn', '.cache'
)

# Paths relative to each profile root: Windows internals, installed software, caches
$ProfileExcludes = @(
    'AppData\Local\Temp',
    'AppData\Local\Microsoft\Windows',
    'AppData\Local\Microsoft\WindowsApps',
    'AppData\Local\Microsoft\OneDrive',          # OneDrive app binaries, not your files
    'AppData\Local\Microsoft\WinGet',
    'AppData\Local\Comms',                       # Windows Mail/People/Calendar store (always locked)
    'AppData\Local\Packages',                    # UWP apps (allow-listed bits copied separately)
    'AppData\Local\Programs',                    # per-user installed software
    'AppData\Local\Package Cache',
    'AppData\Local\Docker',
    'AppData\Local\NVIDIA',
    'AppData\Local\NVIDIA Corporation',
    'AppData\LocalLow\NVIDIA',
    'AppData\Local\AMD',
    'AppData\Local\Google\DriveFS',              # Google Drive's local cache of cloud files
    'AppData\Local\Google\Nearby',
    'AppData\Local\docker-secrets-engine',
    'AppData\Local\JetBrains',                   # IDE indexes (settings live in Roaming)
    'AppData\Local\pip',
    'AppData\Local\npm-cache',
    'AppData\Local\Yarn',
    'AppData\Local\pnpm',
    'AppData\Local\NuGet',
    'AppData\Roaming\Microsoft\Windows\Recent',
    'MicrosoftEdgeBackups',
    # Legacy XP-era junctions (they point at other folders and hold no data)
    'Application Data', 'Cookies', 'Local Settings', 'My Documents', 'NetHood', 'PrintHood',
    'Recent', 'SendTo', 'Start Menu', 'Templates',
    'AppData\Local\Application Data', 'AppData\Local\History', 'AppData\Local\Temporary Internet Files',
    'Documents\My Music', 'Documents\My Pictures', 'Documents\My Videos'
)

# Files relative to each profile root to skip (lock files that are always in use)
$ProfileFileExcludes = @(
    'AppData\Roaming\Telegram Desktop\tdata\working'
)

# Paths relative to each profile root that are code or dev toolchains (skipped unless -IncludeCodeRepos)
$ProfileCodeExcludes = @(
    'source', 'go', '.vscode', '.vscode-insiders', '.dotnet', '.android',
    '.conda', 'anaconda3', 'miniconda3', 'scoop'
)

# UWP app data worth keeping even though AppData\Local\Packages is excluded
$PackageAllowList = @(
    'Microsoft.WindowsTerminal_*',
    'Microsoft.WindowsTerminalPreview_*',
    'Microsoft.MicrosoftStickyNotes_*'
)

# File patterns: Windows registry hives, temp files, VM disks
$ExcludeFiles = @(
    'ntuser.dat*', 'ntuser.ini', 'ntuser.pol', 'UsrClass.dat*',
    '*.tmp', '~$*', 'Thumbs.db', '*.vhd', '*.vhdx', '*.avhdx',
    '.????????-????-????-????-????????????',     # OneDrive's hidden internal lock file
    'Cookies', 'Cookies-journal',                # browser/app login cookies (locked while running)
    '*.sock'                                     # Unix sockets (e.g. Docker), not real files
)
# Installers (skipped unless -IncludeInstallers)
$InstallerFiles = @('*.exe', '*.msi', '*.msix', '*.msixbundle', '*.appx', '*.appxbundle', '*.iso')

# ============================================================================
#  SETUP
# ============================================================================

$StartTime = Get-Date
$Stamp     = Get-Date -Format 'yyyy-MM-dd'
$PcName    = $env:COMPUTERNAME
$PcRoot    = Join-Path $DestinationRoot $PcName
$Dest      = Join-Path $PcRoot $Stamp
$IsAdmin   = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
             ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

if ($DryRun) {
    $LogDir = Join-Path $env:TEMP "PCBackup-DryRun-$Stamp"
} else {
    $LogDir = Join-Path $Dest '_Logs'
}
$script:SummaryLog = $null
$script:ShadowLink = $null
$script:Shadow     = $null
$Results           = [System.Collections.Generic.List[object]]::new()

function Write-Log {
    param([string]$Message, [ValidateSet('INFO', 'WARN', 'ERROR', 'OK')][string]$Level = 'INFO')
    $line  = '{0} [{1,-5}] {2}' -f (Get-Date -Format 'HH:mm:ss'), $Level, $Message
    $color = @{ INFO = 'Gray'; WARN = 'Yellow'; ERROR = 'Red'; OK = 'Green' }[$Level]
    Write-Host $line -ForegroundColor $color
    if ($script:SummaryLog) { Add-Content -LiteralPath $script:SummaryLog -Value $line -Encoding UTF8 }
}

function Get-ProfilesToBackup {
    if ($CurrentUserOnly -or -not $IsAdmin) {
        return @([pscustomobject]@{ Name = (Split-Path $env:USERPROFILE -Leaf); Path = $env:USERPROFILE })
    }
    $usersRoot = Join-Path $env:SystemDrive 'Users'
    $list = @(Get-CimInstance Win32_UserProfile |
        Where-Object {
            -not $_.Special -and $_.LocalPath -and
            $_.LocalPath.StartsWith("$usersRoot\", [StringComparison]::OrdinalIgnoreCase) -and
            (Split-Path $_.LocalPath -Leaf) -notmatch '^(defaultuser\d*|TEMP.*)$' -and
            (Test-Path -LiteralPath $_.LocalPath)
        } |
        ForEach-Object { [pscustomobject]@{ Name = (Split-Path $_.LocalPath -Leaf); Path = $_.LocalPath } })

    $public = Join-Path $usersRoot 'Public'
    if (Test-Path -LiteralPath $public) { $list += [pscustomobject]@{ Name = 'Public'; Path = $public } }
    return $list
}

# Maps a live path on the system drive to the same path inside the shadow copy (if one is active)
function Get-EffectivePath([string]$LivePath) {
    if ($script:ShadowLink -and $LivePath.StartsWith("$env:SystemDrive\", [StringComparison]::OrdinalIgnoreCase)) {
        return $script:ShadowLink + $LivePath.Substring($env:SystemDrive.Length)
    }
    return $LivePath
}

function New-SystemShadow {
    $volume = "$env:SystemDrive\"
    $r = Invoke-CimMethod -ClassName Win32_ShadowCopy -MethodName Create `
            -Arguments @{ Volume = $volume; Context = 'ClientAccessible' }
    if ($r.ReturnValue -ne 0) { throw "Win32_ShadowCopy.Create returned $($r.ReturnValue)" }

    $script:Shadow = Get-CimInstance Win32_ShadowCopy | Where-Object { $_.ID -eq $r.ShadowID }
    if (-not $script:Shadow) { throw 'Shadow copy was created but could not be found.' }

    $link = Join-Path $env:SystemDrive "_PCBackupShadow_$Stamp"
    if (Test-Path -LiteralPath $link) { [IO.Directory]::Delete($link) }   # removes a stale link only
    & cmd.exe /c mklink /d $link ($script:Shadow.DeviceObject + '\') | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "mklink failed creating $link" }
    $script:ShadowLink = $link
}

function Remove-SystemShadow {
    # [IO.Directory]::Delete removes the symlink itself and never touches the target.
    if ($script:ShadowLink -and (Test-Path -LiteralPath $script:ShadowLink)) {
        try { [IO.Directory]::Delete($script:ShadowLink) } catch { Write-Log "Could not remove link $($script:ShadowLink): $_" 'WARN' }
    }
    if ($script:Shadow) {
        try { $script:Shadow | Remove-CimInstance; Write-Log 'Shadow copy removed.' }
        catch { Write-Log "Could not remove shadow copy $($script:Shadow.ID): $_" 'WARN' }
    }
    $script:ShadowLink = $null
    $script:Shadow     = $null
}

# Finds every git repository (folder containing .git) under $Root, without descending into
# excluded folders, AppData, or junctions/symlinks.
function Find-CodeRepos([string]$Root) {
    $skip  = @($ExcludeDirNames + $CodeDirNames + 'AppData')
    $found = [System.Collections.Generic.List[string]]::new()
    $stack = [System.Collections.Generic.Stack[string]]::new()
    $stack.Push($Root)
    while ($stack.Count -gt 0) {
        $dir = $stack.Pop()
        $marker = Join-Path $dir '.git'
        if ($dir -ne $Root -and ([IO.Directory]::Exists($marker) -or [IO.File]::Exists($marker))) {
            $found.Add($dir)
            continue
        }
        try { $subs = [IO.Directory]::GetDirectories($dir) } catch { continue }
        foreach ($s in $subs) {
            if ($skip -contains [IO.Path]::GetFileName($s)) { continue }
            try {
                if (([IO.File]::GetAttributes($s) -band [IO.FileAttributes]::ReparsePoint) -ne 0) { continue }
            } catch { continue }
            $stack.Push($s)
        }
    }
    return $found.ToArray()
}

function Invoke-Backup {
    param(
        [string]   $Label,
        [string]   $Source,
        [string]   $Target,
        [string[]] $RelativeExcludes = @(),
        [string[]] $RelativeFileExcludes = @(),
        [switch]   $NoRepoScan
    )

    if (-not (Test-Path -LiteralPath $Source)) {
        Write-Log "SKIP  $Label (not found: $Source)" 'WARN'
        return
    }
    Write-Log "Backing up $Label"

    $xd = [System.Collections.Generic.List[string]]::new()
    $ExcludeDirNames | ForEach-Object { $xd.Add($_) }
    if (-not $IncludeCodeRepos) { $CodeDirNames | ForEach-Object { $xd.Add($_) } }
    foreach ($rel in $RelativeExcludes) { $xd.Add((Join-Path $Source $rel)) }

    if (-not $IncludeCodeRepos -and -not $NoRepoScan) {
        $repos = @(Find-CodeRepos $Source)
        if ($repos.Count -gt 0) {
            Write-Log "      skipping $($repos.Count) code repo(s)"
            $repos | ForEach-Object { $xd.Add($_) }
            $repoList = Join-Path $LogDir 'excluded-code-repos.txt'
            Add-Content -LiteralPath $repoList -Value (@("# $Label") + $repos) -Encoding UTF8
        }
    }

    $xf = [System.Collections.Generic.List[string]]::new()
    $ExcludeFiles | ForEach-Object { $xf.Add($_) }
    foreach ($rel in $RelativeFileExcludes) { $xf.Add((Join-Path $Source $rel)) }
    if (-not $IncludeInstallers) { $InstallerFiles | ForEach-Object { $xf.Add($_) } }

    $roboLog = Join-Path $LogDir ('robocopy-' + ($Label -replace '[\\/:*?"<>| ]', '_') + '.log')

    $rcArgs = @(
        $Source, $Target,
        '/E',                 # subfolders incl. empty ones (no /MIR: never deletes anything)
        '/COPY:DAT', '/DCOPY:DAT',
        '/XJ',                # skip junctions (avoids "Application Data" loops)
        '/XA:O',              # skip offline / cloud-only files (doesn't force OneDrive downloads)
        '/FFT',               # 2-second timestamp tolerance for NAS file systems
        '/R:1', '/W:2',
        "/MT:$Threads",
        '/NP',
        "/UNILOG:$roboLog"
    )
    if (-not $DryRun)                { $rcArgs += @('/NFL', '/NDL') } else { $rcArgs += '/L' }
    if ($IsAdmin)                    { $rcArgs += '/B' }   # backup mode: read regardless of ACLs
    $rcArgs += '/XD'; $rcArgs += $xd.ToArray()
    $rcArgs += '/XF'; $rcArgs += $xf.ToArray()

    $t0 = Get-Date
    & robocopy.exe @rcArgs | Out-Null
    $code = $LASTEXITCODE
    $mins = [math]::Round(((Get-Date) - $t0).TotalMinutes, 1)

    # Robocopy exit code: 16 = fatal (nothing copied), 8 = some files failed, 4 = mismatches, 1 = copied
    # Pull the distinct failed files out of the log (works regardless of Windows display language)
    $failedFiles = @()
    if ($code -ge 8 -and (Test-Path -LiteralPath $roboLog)) {
        $failedFiles = @(Get-Content -LiteralPath $roboLog -Encoding Unicode |
            ForEach-Object { if ($_ -match '\(0x[0-9A-Fa-f]{8}\)\s.*?\s((?:[A-Za-z]:|\\\\)\\.+)$') { $Matches[1].Trim() } } |
            Sort-Object -Unique)
        if ($failedFiles.Count -gt 0) {
            Add-Content -LiteralPath (Join-Path $LogDir 'failed-files.txt') `
                -Value (@("# $Label") + $failedFiles) -Encoding UTF8
        }
    }

    $status = if ($code -ge 16) { 'FATAL' }
              elseif ($code -ge 8) { 'PARTIAL' }
              elseif ($code -ge 4) { 'WARNINGS' }
              else { 'OK' }
    $level  = @{ OK = 'OK'; WARNINGS = 'WARN'; PARTIAL = 'WARN'; FATAL = 'ERROR' }[$status]
    $detail = if ($status -eq 'PARTIAL') { ", $($failedFiles.Count) file(s) could not be copied - see failed-files.txt" } else { '' }
    Write-Log ("      {0} (robocopy code {1}, {2} min{3}) - log: {4}" -f $status, $code, $mins, $detail, (Split-Path $roboLog -Leaf)) $level

    $Results.Add([pscustomobject]@{
        Item = $Label; Source = $Source; Target = $Target
        RobocopyCode = $code; Status = $status; FailedFiles = $failedFiles.Count; Minutes = $mins
    })
}

function Export-SystemInfo([string]$Dir) {
    # Native tools writing to stderr must not abort the run (PowerShell 5.1 + 'Stop' quirk)
    $ErrorActionPreference = 'Continue'
    New-Item -ItemType Directory -Path $Dir -Force | Out-Null
    Write-Log 'Exporting settings / system info'

    try {
        $keys = @(
            'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
            'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
            'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*'
        )
        Get-ItemProperty -Path $keys -ErrorAction SilentlyContinue |
            Where-Object { $_.DisplayName -and -not $_.SystemComponent } |
            Select-Object DisplayName, DisplayVersion, Publisher, InstallDate, InstallLocation |
            Sort-Object DisplayName -Unique |
            Export-Csv -LiteralPath (Join-Path $Dir 'installed-programs.csv') -NoTypeInformation -Encoding UTF8
    } catch { Write-Log "      installed programs list failed: $_" 'WARN' }

    if (Get-Command winget.exe -ErrorAction SilentlyContinue) {
        try {
            & winget.exe export -o (Join-Path $Dir 'winget-packages.json') --accept-source-agreements 2>&1 |
                Out-File -LiteralPath (Join-Path $Dir 'winget-export.log') -Encoding UTF8
        } catch { Write-Log "      winget export failed: $_" 'WARN' }
    }

    try {
        $tmpReg = Join-Path $env:TEMP "HKCU-Software-$Stamp.reg"
        & reg.exe export 'HKCU\Software' $tmpReg /y | Out-Null
        if ($LASTEXITCODE -eq 0) {
            Copy-Item -LiteralPath $tmpReg -Destination (Join-Path $Dir "HKCU-Software ($env:USERNAME).reg") -Force
        }
        Remove-Item -LiteralPath $tmpReg -Force -ErrorAction SilentlyContinue
    } catch { Write-Log "      registry export failed: $_" 'WARN' }

    try {
        [Environment]::GetEnvironmentVariables('User') | ConvertTo-Json |
            Out-File -LiteralPath (Join-Path $Dir "environment-user ($env:USERNAME).json") -Encoding UTF8
    } catch { Write-Log "      environment export failed: $_" 'WARN' }

    try { & net.exe use 2>&1 | Out-File -LiteralPath (Join-Path $Dir 'mapped-drives.txt') -Encoding UTF8 } catch {}

    try {
        Get-Printer -ErrorAction Stop | Select-Object Name, DriverName, PortName, Shared, Type |
            Export-Csv -LiteralPath (Join-Path $Dir 'printers.csv') -NoTypeInformation -Encoding UTF8
    } catch {}

    try {
        Get-CimInstance Win32_OperatingSystem |
            Select-Object CSName, Caption, Version, BuildNumber, OSArchitecture, InstallDate |
            Export-Csv -LiteralPath (Join-Path $Dir 'os-info.csv') -NoTypeInformation -Encoding UTF8
    } catch {}
}

# ============================================================================
#  MAIN
# ============================================================================

# Check the NAS share is reachable before doing anything
$shareRoot = '\\' + (($DestinationRoot.TrimStart('\') -split '\\')[0..1] -join '\')
if (-not (Test-Path -LiteralPath $shareRoot)) {
    Write-Host "Cannot reach $shareRoot. Is the NAS online, is -DestinationRoot correct, and are credentials stored (cmdkey)?" -ForegroundColor Red
    exit 2
}

New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
$script:SummaryLog = Join-Path $LogDir 'backup-summary.log'

Write-Log "PC backup: $PcName -> $Dest$(if ($DryRun) { '   [DRY RUN]' })"
if (-not $IsAdmin) {
    Write-Log 'Not running as Administrator: backing up only the current user, without a shadow copy (open files may be skipped).' 'WARN'
}

try {
    if ($IsAdmin -and -not $NoShadowCopy -and -not $DryRun) {
        try {
            New-SystemShadow
            Write-Log "Shadow copy of $env:SystemDrive created (open files will be copied)."
        } catch {
            Write-Log "Shadow copy unavailable, copying live files instead: $_" 'WARN'
            Remove-SystemShadow
        }
    }

    # ---- User profiles --------------------------------------------------------
    $profiles = @(Get-ProfilesToBackup)
    Write-Log ("Profiles: " + (($profiles | ForEach-Object Name) -join ', '))

    foreach ($p in $profiles) {
        $src  = Get-EffectivePath $p.Path
        $tgt  = Join-Path $Dest "Users\$($p.Name)"
        $excl = @($ProfileExcludes)
        if (-not $IncludeCodeRepos) { $excl += $ProfileCodeExcludes }

        Invoke-Backup -Label "Users\$($p.Name)" -Source $src -Target $tgt -RelativeExcludes $excl -RelativeFileExcludes $ProfileFileExcludes

        # Allow-listed UWP app settings (Windows Terminal, Sticky Notes)
        $pkgRoot = Join-Path $src 'AppData\Local\Packages'
        foreach ($pattern in $PackageAllowList) {
            Get-ChildItem -LiteralPath $pkgRoot -Directory -Filter $pattern -ErrorAction SilentlyContinue | ForEach-Object {
                $ls = Join-Path $_.FullName 'LocalState'
                if (Test-Path -LiteralPath $ls) {
                    Invoke-Backup -Label "Users\$($p.Name)\Packages\$($_.Name)" -Source $ls `
                        -Target (Join-Path $tgt "AppData\Local\Packages\$($_.Name)\LocalState") -NoRepoScan
                }
            }
        }
    }

    # ---- Extra folders ---------------------------------------------------------
    foreach ($path in $AdditionalPaths) {
        $clean = $path.TrimEnd('\')
        if ($clean -match '^[A-Za-z]:$') { $clean += '\' }
        $rel = ($clean.TrimEnd('\') -replace '^\\\\', 'UNC\') -replace ':', ''
        Invoke-Backup -Label "Other\$rel" -Source (Get-EffectivePath $clean) -Target (Join-Path $Dest "Other\$rel")
    }

    # ---- Settings / system info --------------------------------------------------
    if (-not $SkipSystemInfo -and -not $DryRun) { Export-SystemInfo (Join-Path $Dest '_System') }
}
finally {
    Remove-SystemShadow
}

# ============================================================================
#  SUMMARY & RETENTION
# ============================================================================

$fatal   = @($Results | Where-Object Status -eq 'FATAL')
$partial = @($Results | Where-Object Status -eq 'PARTIAL')
$elapsed = (Get-Date) - $StartTime

Write-Host ''
$Results | Format-Table Item, Status, RobocopyCode, FailedFiles, Minutes -AutoSize | Out-String | Write-Host

if (-not $DryRun) {
    [pscustomobject]@{
        Computer   = $PcName
        Date       = $Stamp
        Started    = $StartTime.ToString('s')
        Finished   = (Get-Date).ToString('s')
        RanAsAdmin = $IsAdmin
        Results    = $Results
    } | ConvertTo-Json -Depth 4 | Out-File -LiteralPath (Join-Path $Dest 'backup-info.json') -Encoding UTF8
}

if ($KeepLast -gt 0 -and -not $DryRun) {
    if ($fatal.Count -eq 0) {
        Get-ChildItem -LiteralPath $PcRoot -Directory |
            Where-Object { $_.Name -match '^\d{4}-\d{2}-\d{2}$' } |
            Sort-Object Name -Descending |
            Select-Object -Skip $KeepLast |
            ForEach-Object {
                Write-Log "Pruning old backup $($_.Name)"
                try { Remove-Item -LiteralPath $_.FullName -Recurse -Force }
                catch { Write-Log "      could not fully remove $($_.FullName): $_" 'WARN' }
            }
    } else {
        Write-Log 'Skipping pruning of old backups because part of this run failed outright.' 'WARN'
    }
}

$doneMsg = 'Finished in {0:hh\:mm\:ss}. Logs: {1}' -f $elapsed, $LogDir
if ($fatal.Count -gt 0) {
    Write-Log "$doneMsg  ($($fatal.Count) item(s) FAILED outright - check the robocopy logs)" 'ERROR'
    exit 1
}
if ($partial.Count -gt 0) {
    $n = ($partial | Measure-Object FailedFiles -Sum).Sum
    $hint = if (-not $IsAdmin) { ' Run as Administrator so open files are copied from a shadow copy.' } else { '' }
    Write-Log "$doneMsg  (completed; $n file(s) skipped, usually because they were in use - see failed-files.txt.$hint)" 'WARN'
    exit 3
}
Write-Log $doneMsg 'OK'
exit 0
