#Requires -Version 5.1
<#
.SYNOPSIS
    Removes old pictures (and other big files you name) from a git repository's HISTORY, to shrink the repo and
    take old photo locations (GPS) out of it, then force-pushes the cleaned history. Step by step, with checks.

.DESCRIPTION
    Resizing photos or removing their GPS only fixes the latest commit: every older version stays in the git
    history, so the repo stays just as big and anyone who clones it can still read the old locations. This
    script cleans the history itself, on a separate mirror clone, never on your working copy:

      1. Checks the tools: git, Python and git-filter-repo 2.47 or newer (offers to install it with pip), and,
         for GitHub repos, lists open pull requests (a rewrite breaks them).
      2. Makes a mirror clone of the whole history in a work folder.
      3. Works out what would go, and writes a report (drop-report.csv):
           - every OLDER version of a picture that's still in the repo (for example the full-size originals
             you replaced with resized copies),
           - every picture that's no longer in the repo (removed or renamed) and still holds a GPS location,
           - with -IncludeDeleted: every picture that's no longer in the repo,
           - with -DropPatterns: every version of the files you name (for example '*.xcf' art sources). Those
             files must already be gone from every branch: the script stops if they aren't.
         Nothing that's in the latest commit of any branch or tag is ever touched.
      4. Optionally saves a copy of everything that would go (-ExportDroppedTo), with a manifest.
      5. Rewrites the mirror with git-filter-repo --sensitive-data-removal, after you type REWRITE, and checks
         that the latest commit of every branch and tag still has exactly the same files.
      6. Force-pushes the new history, after you type PUSH, checks that the server has it, and writes the
         request for GitHub Support (who purge the old pull request diffs and cached views).

    Start with -ReportOnly: it does steps 1 to 4 and changes nothing.

    THIS REWRITES HISTORY. Every commit from the first changed one gets a new id. Afterwards every clone of
    the repo must be deleted and cloned again: one push from an old clone brings every dropped file back.

    Ported from scripts/photos-history-rewrite.mjs and .ps1 in github.com/Deovandski/Deovandski (issue #373
    there). This version is pure PowerShell, so it needs no Node.

.PARAMETER Repo
    The repository's clone URL, for example https://github.com/you/your-repo.git. If you leave it out, the
    script asks.

.PARAMETER WorkDir
    The work folder for the mirror, logs and report. Default: git-history-cleanup in your TEMP folder. It
    needs room for the whole history (check the repo's size first).

.PARAMETER Extensions
    The file types that count as pictures. Default: jpg, jpeg, png, gif, webp, heic, heif, avif, tif, tiff.

.PARAMETER DropPatterns
    Extra files to remove from the whole history, as wildcards on the path inside the repo, for example
    '*.xcf' or 'art/sources/*'. They must already be removed from every branch.

.PARAMETER IncludeDeleted
    Also drop every picture that's no longer in the repo, with or without a location.

.PARAMETER ExportDroppedTo
    Save a copy of every file that would be dropped into this folder first (same folders as in the repo,
    each name with its short id added), plus manifest.csv. Works with -ReportOnly too.

.PARAMETER ReportOnly
    Check and report only: nothing is rewritten or pushed. Start with this.

.EXAMPLE
    .\Remove-GitHistoryFiles.ps1 -Repo https://github.com/you/your-repo.git -ReportOnly
    Shows what would go. Changes nothing.

.EXAMPLE
    .\Remove-GitHistoryFiles.ps1 -Repo https://github.com/you/your-repo.git -DropPatterns '*.xcf','*.psd' -ExportDroppedTo 'D:\Repo art sources'
    Saves a copy of the old pictures and every .xcf and .psd ever committed, then removes them from history.

.NOTES
    Run it:   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Remove-GitHistoryFiles.ps1 -Repo <url>
    Exit codes: 0 = done (or report only), 1 = stopped or failed (the message says where), 2 = bad option.
#>

[CmdletBinding()]
param(
    [string] $Repo,
    [string] $WorkDir = (Join-Path $env:TEMP 'git-history-cleanup'),
    [string[]] $Extensions = @('jpg', 'jpeg', 'png', 'gif', 'webp', 'heic', 'heif', 'avif', 'tif', 'tiff'),
    [string[]] $DropPatterns = @(),
    [switch] $IncludeDeleted,
    [string] $ExportDroppedTo,
    [switch] $ReportOnly
)

Set-StrictMode -Version 2
# git writes its progress to stderr, so errors are judged by exit codes, checked by hand below.
$ErrorActionPreference = 'Continue'
$Transcript = $false
# Read git's output as UTF-8, so file names with accents or other scripts come through the same everywhere.
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch { }

function Write-Step([string]$Text) { Write-Host ''; Write-Host "== $Text" -ForegroundColor Cyan }
function Write-Ok([string]$Text) { Write-Host "   $Text" -ForegroundColor Green }
function Write-Note([string]$Text) { Write-Host "   $Text" -ForegroundColor Yellow }
function Stop-Run([string]$Text, [int]$Code = 1) {
    Write-Host ''
    if ($Code -eq 0) { Write-Host $Text -ForegroundColor Green } else { Write-Host $Text -ForegroundColor Red }
    if ($script:Transcript) { try { Stop-Transcript | Out-Null } catch { } }
    exit $Code
}
function Confirm-Word([string]$Word, [string]$Question) {
    $answer = Read-Host "$Question Type $Word to go on (anything else stops)"
    if ($answer -cne $Word) { Stop-Run 'Stopped. Nothing past this point was changed.' }
}
# Runs a program, shows its output, and returns its exit code (stops the run on failure unless -AllowFail).
function Invoke-Tool {
    param([string]$Exe, [string[]]$ArgList, [switch]$AllowFail)
    & $Exe @ArgList | Out-Host
    $code = $LASTEXITCODE
    if ($code -ne 0 -and -not $AllowFail) { Stop-Run "Failed (exit $code): $Exe $($ArgList -join ' ')" }
    return $code
}
# Runs git in the mirror and returns its output lines (stops the run on failure).
function Get-GitLines([string[]]$ArgList) {
    $lines = @(& git -C $script:Mirror @ArgList)
    if ($LASTEXITCODE -ne 0) { Stop-Run "Failed (exit $LASTEXITCODE): git $($ArgList -join ' ')" }
    return $lines
}
# Copies one blob's bytes out of the mirror into a stream (binary safe, unlike PowerShell's pipeline).
function Copy-GitBlob([string]$Id, [System.IO.Stream]$To) {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $script:GitExe
    $psi.Arguments = "-C `"$script:Mirror`" cat-file blob $Id"
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.CreateNoWindow = $true
    $p = [System.Diagnostics.Process]::Start($psi)
    $p.StandardOutput.BaseStream.CopyTo($To)
    $p.WaitForExit()
    return ($p.ExitCode -eq 0)
}
function Read-GitBlob([string]$Id) {
    $ms = New-Object System.IO.MemoryStream
    try {
        if (-not (Copy-GitBlob $Id $ms)) { return $null }
        return , $ms.ToArray()
    } finally { $ms.Dispose() }
}
function Get-PackedBytes {
    foreach ($line in (Get-GitLines @('count-objects', '-v'))) {
        if ($line -match '^size-pack: (\d+)') { return [long]$Matches[1] * 1024 }
    }
    return 0L
}
function Format-GB([double]$Bytes) { return ('{0:N2} GB' -f ($Bytes / 1e9)) }
# True when a path inside the repo matches one of -DropPatterns (a plain loop: much faster than a pipeline here).
function Test-DropPattern([string]$P) {
    foreach ($pattern in $script:DropPatterns) { if ($P -like $pattern) { return $true } }
    return $false
}

# Reads a big-endian or little-endian number out of a byte array (0 when it's past the end).
function Get-U16([byte[]]$B, [long]$O, [bool]$LittleEndian) {
    if ($O -lt 0 -or $O + 2 -gt $B.Length) { return 0 }
    if ($LittleEndian) { return [long]$B[$O] -bor ([long]$B[$O + 1] -shl 8) }
    return ([long]$B[$O] -shl 8) -bor [long]$B[$O + 1]
}
function Get-U32([byte[]]$B, [long]$O, [bool]$LittleEndian) {
    if ($O -lt 0 -or $O + 4 -gt $B.Length) { return 0 }
    if ($LittleEndian) {
        return [long]$B[$O] -bor ([long]$B[$O + 1] -shl 8) -bor ([long]$B[$O + 2] -shl 16) -bor ([long]$B[$O + 3] -shl 24)
    }
    return ([long]$B[$O] -shl 24) -bor ([long]$B[$O + 1] -shl 16) -bor ([long]$B[$O + 2] -shl 8) -bor [long]$B[$O + 3]
}
# True when a JPEG's EXIF holds a GPS location (latitude or longitude entries in its GPS block).
# The same reading as Remove-PhotoGps.ps1, kept here so this script stands alone.
function Test-JpegGps([byte[]]$B) {
    if ($null -eq $B -or $B.Length -lt 4 -or $B[0] -ne 0xFF -or $B[1] -ne 0xD8) { return $false }
    $o = 2
    while ($o + 4 -le $B.Length -and $B[$o] -eq 0xFF) {
        $marker = $B[$o + 1]
        if ($marker -eq 0xDA -or $marker -eq 0xD9) { break }   # the picture data starts: no metadata after it
        $len = ([long]$B[$o + 2] -shl 8) -bor [long]$B[$o + 3]
        if ($marker -eq 0xE1 -and $o + 10 -le $B.Length -and [Text.Encoding]::ASCII.GetString($B, $o + 4, 6) -eq "Exif`0`0") {
            $t = $o + 10
            $le = ($B[$t] -eq 0x49)
            $ifd0 = $t + (Get-U32 $B ($t + 4) $le)
            $n = Get-U16 $B $ifd0 $le
            for ($i = 0; $i -lt $n; $i++) {
                $e = $ifd0 + 2 + $i * 12
                if ((Get-U16 $B $e $le) -ne 0x8825) { continue }
                $gps = $t + (Get-U32 $B ($e + 8) $le)
                $m = Get-U16 $B $gps $le
                for ($j = 0; $j -lt $m; $j++) {
                    $tag = Get-U16 $B ($gps + 2 + $j * 12) $le
                    if ($tag -ge 1 -and $tag -le 4) { return $true }
                }
            }
            return $false
        }
        $o += 2 + $len
    }
    return $false
}

# ------------------------------------------------------------------------------------------------- 1. tools
if (-not $Repo) { $Repo = Read-Host 'Clone URL of the repository (for example https://github.com/you/your-repo.git)' }
$Repo = $Repo.Trim().Trim('"')
if (-not $Repo) { Stop-Run 'No repository given.' 2 }
# .NET calls resolve relative paths against the process's folder, not PowerShell's, so make them absolute first.
$WorkDir = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($WorkDir.Trim().Trim('"'))
if ($ExportDroppedTo) { $ExportDroppedTo = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($ExportDroppedTo.Trim().Trim('"')) }
$Extensions = @($Extensions | ForEach-Object { $_.Trim().TrimStart('.').ToLowerInvariant() } | Where-Object { $_ })
$GitHubName = $null
if ($Repo -match 'github\.com[/:]([^/]+)/([^/]+?)(\.git)?/?$') { $GitHubName = "$($Matches[1])/$($Matches[2])" }

Write-Step '1. Checking the tools'
$gitCommand = Get-Command git -ErrorAction SilentlyContinue
if (-not $gitCommand) { Stop-Run "git isn't installed, or isn't on PATH. Install Git for Windows from https://git-scm.com, then run this again." }
$GitExe = $gitCommand.Source
Write-Ok (& git --version)

$Python = $null
foreach ($candidate in @('python', 'py', 'python3')) {
    if (Get-Command $candidate -ErrorAction SilentlyContinue) {
        & $candidate --version *> $null
        if ($LASTEXITCODE -eq 0) { $Python = $candidate; break }
    }
}
# git-filter-repo runs as "git filter-repo", or through Python when pip's Scripts folder isn't on PATH.
function Find-FilterRepo {
    $help = (& git filter-repo -h 2>$null) -join "`n"
    if ($help -match 'sensitive-data-removal') { return @('git', 'filter-repo') }
    if ($script:Python) {
        $help = (& $script:Python -m git_filter_repo -h 2>$null) -join "`n"
        if ($help -match 'sensitive-data-removal') { return @($script:Python, '-m', 'git_filter_repo') }
    }
    return $null
}
$FilterRepo = Find-FilterRepo
if (-not $FilterRepo) {
    if (-not $Python) { Stop-Run 'git-filter-repo needs Python 3. Install it from python.org (tick "Add python.exe to PATH"), then run this again.' }
    Write-Note 'git-filter-repo 2.47 or newer is missing (it does the history rewrite).'
    $yes = Read-Host 'Install it now with pip? [y/N]'
    if ($yes -notmatch '^[Yy]') { Stop-Run 'Install it with "pip install --upgrade git-filter-repo", then run this again.' }
    Invoke-Tool $Python @('-m', 'pip', 'install', '--upgrade', 'git-filter-repo') | Out-Null
    $FilterRepo = Find-FilterRepo
    if (-not $FilterRepo) { Stop-Run 'git-filter-repo still not found after installing. Open a new PowerShell window and try again.' }
}
Write-Ok 'git-filter-repo 2.47+ found.'

if ($GitHubName) {
    if (Get-Command gh -ErrorAction SilentlyContinue) {
        $open = @(& gh pr list --repo $GitHubName --state open --json number,title --jq '.[] | "#\(.number) \(.title)"' 2>$null)
        if ($LASTEXITCODE -eq 0) {
            if ($open.Count -gt 0) {
                Write-Note 'Open pull requests (a rewrite breaks them; merge or close them first):'
                foreach ($line in $open) { Write-Note "  $line" }
                if (-not $ReportOnly) { Confirm-Word 'OK' 'Go on anyway?' }
            } else { Write-Ok 'No open pull requests.' }
        } else { Write-Note "Couldn't list pull requests with gh. Check https://github.com/$GitHubName/pulls yourself: merge or close them first." }
    } else { Write-Note "gh isn't installed: check https://github.com/$GitHubName/pulls yourself and merge or close open pull requests first." }
}

# ------------------------------------------------------------------------------------------------- 2. mirror
if (Test-Path -LiteralPath $WorkDir) {
    Write-Note "$WorkDir is left from an earlier run."
    if (Test-Path -LiteralPath (Join-Path $WorkDir 'REWRITTEN.txt')) {
        Write-Note 'Its mirror was already rewritten. If that run stopped before the push finished, push it yourself first:'
        Write-Note "  git -C `"$(Join-Path $WorkDir 'mirror.git')`" push --force --mirror origin"
    }
    Confirm-Word 'DELETE' 'Delete it and start fresh?'
    Remove-Item -LiteralPath $WorkDir -Recurse -Force
}
New-Item -ItemType Directory -Path $WorkDir | Out-Null
Start-Transcript -Path (Join-Path $WorkDir 'run.log') | Out-Null
$Transcript = $true
Write-Ok "Working in $WorkDir"

Write-Step '2. Mirroring the whole history (this can take a while for a big repo)'
$Mirror = Join-Path $WorkDir 'mirror.git'
Invoke-Tool git @('clone', '--mirror', $Repo, $Mirror) | Out-Null

# ------------------------------------------------------------------------------------------------- 3. report
Write-Step '3. What would go'
# The latest commit of every branch and tag: none of their files may change.
$tips = @(Get-GitLines @('for-each-ref', '--format=%(refname)', 'refs/heads', 'refs/tags'))
if ($tips.Count -eq 0) { Stop-Run 'The repository has no branches.' }
$trees = @{}
$keep = New-Object 'System.Collections.Generic.HashSet[string]'
$current = New-Object 'System.Collections.Generic.HashSet[string]'
foreach ($ref in $tips) {
    $tree = @(& git -C $Mirror rev-parse --verify --quiet "$ref^{tree}")
    if ($LASTEXITCODE -ne 0 -or $tree.Count -eq 0) { continue }   # a tag that points at something other than a commit
    $trees[$ref] = $tree[0]
    foreach ($line in (Get-GitLines @('-c', 'core.quotePath=false', 'ls-tree', '-r', $ref))) {
        $tab = $line.IndexOf("`t")
        if ($tab -lt 0) { continue }
        $meta = $line.Substring(0, $tab) -split ' '
        if ($meta[1] -ne 'blob') { continue }
        [void]$keep.Add($meta[2])
        [void]$current.Add($line.Substring($tab + 1))
    }
}
$headRef = (& git -C $Mirror symbolic-ref HEAD 2>$null)
Write-Ok "$($trees.Count) branches and tags; $($current.Count) files in their latest commits are kept as they are."

# Files named by -DropPatterns must already be gone from every branch and tag.
if ($DropPatterns.Count -gt 0) {
    $stillThere = @($current | Where-Object { Test-DropPattern $_ })
    if ($stillThere.Count -gt 0) {
        Write-Note "$($stillThere.Count) file(s) matching -DropPatterns are still in the latest commit of a branch or tag, for example:"
        foreach ($p in ($stillThere | Select-Object -First 10)) { Write-Note "  $p" }
        Stop-Run 'Remove them (git rm), commit and push, then run this again. Only history can be cleaned here.'
    }
}

# Every blob in history, with one path it was seen at (objects git can't reach from a branch, tag or pull
# request have no path and are skipped: they aren't pushed anyway).
$pathOf = @{}
foreach ($line in (Get-GitLines @('rev-list', '--objects', '--all'))) {
    $space = $line.IndexOf(' ')
    if ($space -gt 0) { $pathOf[$line.Substring(0, $space)] = $line.Substring($space + 1) }
}
$info = @(& git -C $Mirror cat-file --batch-all-objects '--batch-check=%(objectname) %(objecttype) %(objectsize)')
if ($LASTEXITCODE -ne 0) { Stop-Run 'Could not read the mirror''s objects.' }

$drop = New-Object System.Collections.Generic.List[object]
$counts = @{ 'older version' = 0; 'removed, has GPS' = 0; 'removed' = 0; 'matches -DropPatterns' = 0 }
$gpsCount = 0
$bytes = 0L
foreach ($line in $info) {
    $parts = $line -split ' '
    if ($parts.Count -lt 3 -or $parts[1] -ne 'blob' -or $keep.Contains($parts[0]) -or -not $pathOf.ContainsKey($parts[0])) { continue }
    $id = $parts[0]
    $path = $pathOf[$id]
    $reason = $null
    $gps = $false
    if ($DropPatterns.Count -gt 0 -and (Test-DropPattern $path)) {
        $reason = 'matches -DropPatterns'
    } else {
        $ext = ''
        if ($path -match '\.([^./]+)$') { $ext = $Matches[1].ToLowerInvariant() }
        if ($Extensions -notcontains $ext) { continue }
        if ($ext -eq 'jpg' -or $ext -eq 'jpeg') { $gps = Test-JpegGps (Read-GitBlob $id) }
        if ($current.Contains($path)) { $reason = 'older version' }
        elseif ($gps) { $reason = 'removed, has GPS' }
        elseif ($IncludeDeleted) { $reason = 'removed' }
        else { continue }
    }
    $counts[$reason]++
    if ($gps) { $gpsCount++ }
    $bytes += [long]$parts[2]
    $drop.Add([pscustomobject]@{ Id = $id; Bytes = [long]$parts[2]; Reason = $reason; Gps = $gps; Path = $path })
}

$packed = Get-PackedBytes
Write-Ok "Mirror: $(Format-GB $packed) packed, default branch $headRef"
Write-Host "   To drop: $($drop.Count) file versions, $(Format-GB $bytes) before compression"
Write-Host "     $($counts['older version']) older versions of pictures still in the repo"
Write-Host "     $($counts['removed, has GPS']) pictures no longer in the repo that still hold a GPS location"
if ($IncludeDeleted) { Write-Host "     $($counts['removed']) other pictures no longer in the repo" }
else { Write-Host '     (other pictures no longer in the repo are kept; add -IncludeDeleted to drop them too)' }
if ($DropPatterns.Count -gt 0) { Write-Host "     $($counts['matches -DropPatterns']) versions of files matching $($DropPatterns -join ', ')" }
Write-Host "     $gpsCount of them hold a GPS location"

$List = Join-Path $WorkDir 'blobs-to-drop.txt'
$Report = Join-Path $WorkDir 'drop-report.csv'
# One id per line, Unix line endings, no byte order mark: the format git-filter-repo reads.
[IO.File]::WriteAllText($List, ((@($drop | ForEach-Object { $_.Id }) -join "`n") + "`n"))
$drop | Export-Csv -LiteralPath $Report -NoTypeInformation -Encoding UTF8
Write-Ok "The full list is in $Report"

# ------------------------------------------------------------------------------------------------- 4. export
if ($ExportDroppedTo -and $drop.Count -gt 0) {
    Write-Step "4. Saving a copy of what would go to $ExportDroppedTo"
    $saved = 0
    foreach ($d in $drop) {
        $rel = ($d.Path -replace '[:*?"<>|]', '_') -replace '/', '\'
        $dir = Split-Path -Parent $rel
        $name = [IO.Path]::GetFileNameWithoutExtension($rel) + '.' + $d.Id.Substring(0, 10) + [IO.Path]::GetExtension($rel)
        if ($dir) { $folder = Join-Path $ExportDroppedTo $dir } else { $folder = $ExportDroppedTo }
        if (-not (Test-Path -LiteralPath $folder)) { New-Item -ItemType Directory -Path $folder -Force | Out-Null }
        $target = Join-Path $folder $name
        $fs = [IO.File]::Create($target)
        try { $ok = Copy-GitBlob $d.Id $fs } finally { $fs.Dispose() }
        if (-not $ok) { Stop-Run "Could not save $($d.Path) ($($d.Id)). Nothing was rewritten." }
        $saved++
    }
    $drop | Export-Csv -LiteralPath (Join-Path $ExportDroppedTo 'manifest.csv') -NoTypeInformation -Encoding UTF8
    Write-Ok "Saved $saved file(s) and manifest.csv. Check the copy before you go on."
}

if ($ReportOnly) { Stop-Run 'Report only: nothing was rewritten or pushed. Run without -ReportOnly to do it.' 0 }
if ($drop.Count -eq 0) { Stop-Run 'Nothing to drop. The history is already clean.' 0 }

# ------------------------------------------------------------------------------------------------- 5. rewrite
Write-Step '5. Rewriting the mirror''s history'
Confirm-Word 'REWRITE' 'Rewrite the mirror''s history? (Nothing reaches the server yet.)'
$frExe = $FilterRepo[0]
$frArgs = @($FilterRepo | Select-Object -Skip 1) + @('--sensitive-data-removal', '--strip-blobs-with-ids', $List)
Push-Location $Mirror
try {
    $code = Invoke-Tool $frExe $frArgs -AllowFail
} finally { Pop-Location }
if ($code -ne 0) { Stop-Run 'git-filter-repo failed; the mirror may be half-done. Run this script again: it starts from a fresh mirror.' }
Set-Content -LiteralPath (Join-Path $WorkDir 'REWRITTEN.txt') -Value "Rewritten $(Get-Date -Format s)"

$changed = @()
foreach ($ref in $trees.Keys) {
    $tree = @(& git -C $Mirror rev-parse --verify --quiet "$ref^{tree}")
    if ($tree.Count -eq 0 -or $tree[0] -ne $trees[$ref]) { $changed += $ref }
}
if ($changed.Count -gt 0) {
    Stop-Run "The latest files changed on: $($changed -join ', '). Don't push this mirror. Delete $WorkDir and report the problem."
}
Write-Ok "The latest commit of every branch and tag has exactly the same files. Packed size $(Format-GB $packed) -> $(Format-GB (Get-PackedBytes))."

# The request for GitHub Support, filled in from what git-filter-repo wrote.
function Read-FilterRepoFile([string]$Name) {
    $p = Join-Path (Join-Path $Mirror 'filter-repo') $Name
    if (Test-Path -LiteralPath $p) { return @(Get-Content -LiteralPath $p) }
    return @()
}
$firsts = @(Read-FilterRepoFile 'first-changed-commits' | ForEach-Object { ($_ -split ' ')[0] } | Where-Object { $_ })
$prRefs = @(Read-FilterRepoFile 'changed-refs' | Where-Object { $_ -match '^refs/pull/\d+/head$' }).Count
$Request = Join-Path $WorkDir 'github-support-request.txt'
$repoName = $Repo
if ($GitHubName) { $repoName = $GitHubName }
$firstText = '(see filter-repo/first-changed-commits in the mirror)'
if ($firsts.Count -gt 0) { $firstText = $firsts -join ', ' }
@(
    "Subject: Remove cached views and pull request references after a sensitive data removal ($repoName)",
    '',
    "I rewrote the history of $repoName with git-filter-repo --sensitive-data-removal to remove old versions of",
    'files (photos that carried GPS location data, and large files), and force-pushed the result.',
    'Please remove the cached views and the pull request references that still point at the old commits, and run',
    'garbage collection, so the old files and their location data are no longer reachable.',
    '',
    "First Changed Commit(s): $firstText",
    "Pull requests whose refs point at rewritten commits: $prRefs"
) | Set-Content -LiteralPath $Request -Encoding UTF8

# ------------------------------------------------------------------------------------------------- 6. push
Write-Step '6. Pushing the new history'
Write-Note 'This replaces the history of every branch and tag on the server. Before you go on:'
if ($GitHubName) { Write-Note "  - In https://github.com/$GitHubName/settings/rules (or Settings > Branches), allow force pushes for now." }
else { Write-Note '  - Allow force pushes on the protected branches for now.' }
Write-Note '  - Make sure nobody (you, a teammate, an AI session) pushes anything until this is done.'
Confirm-Word 'PUSH' 'Force-push the rewritten history?'
$OutLog = Join-Path $WorkDir 'push-out.log'
$ErrLog = Join-Path $WorkDir 'push-err.log'
Start-Process -FilePath $GitExe -ArgumentList "-C `"$Mirror`" push --force --mirror origin" -NoNewWindow -Wait `
    -RedirectStandardOutput $OutLog -RedirectStandardError $ErrLog | Out-Null
$lines = @(Get-Content -LiteralPath $OutLog, $ErrLog)
$lines | Out-Host
# GitHub keeps refs/pull/* read-only, so those always come back rejected. Anything else rejected is a real problem.
$rejected = @($lines | Where-Object { $_ -match '\[(remote )?rejected\]' })
$pullRefs = @($rejected | Where-Object { $_ -match 'refs/pull/' })
$problems = @($rejected | Where-Object { $_ -notmatch 'refs/pull/' })
if ($pullRefs.Count -gt 0) { Write-Ok "$($pullRefs.Count) pull request refs refused, as expected (GitHub keeps them read-only)." }
if ($problems.Count -gt 0) {
    Write-Note 'These were refused too:'
    foreach ($line in $problems) { Write-Note "  $line" }
}
# Every branch and tag on the server must now point at the rewritten commits.
$localRefs = @{}
foreach ($line in (Get-GitLines @('for-each-ref', '--format=%(refname) %(objectname)', 'refs/heads', 'refs/tags'))) {
    $parts = $line -split ' '
    $localRefs[$parts[0]] = $parts[1]
}
$wrong = @()
foreach ($line in (& git ls-remote --heads --tags $Repo)) {
    $parts = $line -split '\s+'
    if ($parts.Count -ge 2 -and $localRefs.ContainsKey($parts[1]) -and $localRefs[$parts[1]] -ne $parts[0]) { $wrong += $parts[1] }
}
if ($wrong.Count -gt 0 -or $problems.Count -gt 0) {
    Stop-Run ("The server doesn't have the new history for: $($wrong -join ', '). Allow force pushes there, then push again " +
        "from the mirror: git -C `"$Mirror`" push --force --mirror origin")
}
Write-Ok 'The server has the new history on every branch and tag.'

# ------------------------------------------------------------------------------------------------- what's left
Write-Step 'Done. What''s left for you'
Write-Host '   1. Turn the branch protection (no force pushes) back on.'
Write-Host '   2. Clone the repo again everywhere it lives. Rename each old folder (keep it until you''re sure), then'
Write-Host "      git clone $Repo. Never push from an old clone: it would bring every dropped file back."
if ($GitHubName) {
    Write-Host '   3. Ask GitHub Support to purge the old pull request diffs and cached views (until then the repo''s size'
    Write-Host "      on GitHub may not drop): https://support.github.com/request, with the text in $Request"
    $openIt = Read-Host 'Open the request text and the Support page now? [y/N]'
    if ($openIt -match '^[Yy]') {
        Start-Process notepad.exe -ArgumentList "`"$Request`""
        Start-Process 'https://support.github.com/request'
    }
}
Stop-Run "All done. The work folder ($WorkDir) can be deleted once you're happy." 0
