<#
.SYNOPSIS
    Backs up every public GitHub repository for a user as plain files (no git history).

.DESCRIPTION
    Creates "Github Full Backup MM-dd-yyyy" in the folder you run it from (or -Destination)
    and, inside it, one folder per public repository holding a snapshot of its default branch.

    Download method, per repo:
      * Git (preferred) - shallow clone (depth 1) including submodules and Git LFS files,
        then every .git folder/file is deleted so only the plain files remain.
      * Zip (fallback)  - downloads GitHub's source archive of the default branch and
        extracts it. Used automatically when git isn't installed or a clone fails.

    The backup folder also gets:
      _backup-summary.csv     one row per repo: status, method, commit, size, notes
      _repos-metadata.json    raw GitHub API metadata (description, topics, license, dates...)
      _backup-log.txt         full console transcript

    Each repo is downloaded into a local staging folder (your %TEMP%) and only the finished
    files are copied to the destination, so network shares (\\server\share) and mapped drives
    work well. While a repo is being copied its folder holds a _BACKUP-INCOMPLETE.txt marker,
    which is deleted once the copy finishes.

    Running it again on the same day resumes: repos already backed up are skipped and
    incomplete ones (e.g. interrupted mid-copy) are redone. Use -Force to redo everything.

.PARAMETER UserName
    GitHub user whose public repositories are backed up. Defaults to Deovandski (the author):
    CHANGE THIS default in the param() block below, or pass -UserName <you> every time.

.PARAMETER Destination
    Folder in which the dated backup folder is created. Defaults to the current folder.

.PARAMETER Method
    Auto (default): git when available, zip as fallback. Git: git only. Zip: archives only.

.PARAMETER ExcludeForks
    Skip repositories that are forks of someone else's repo.

.PARAMETER ExcludeArchived
    Skip repositories marked as archived on GitHub.

.PARAMETER Force
    Re-download repos even if they already exist in today's backup folder.

.PARAMETER Token
    Optional GitHub token, only needed if you hit the anonymous API rate limit
    (60 calls/hour; listing repos costs 1 call per 100 repos). Defaults to $env:GITHUB_TOKEN.

.PARAMETER StagingPath
    Local folder used as scratch space while each repo is downloaded. Defaults to %TEMP%.
    Needs free space for the largest single repo; it is emptied when the script finishes.

.EXAMPLE
    cd $HOME\Downloads
    .\Backup-GitHubRepos.ps1

.EXAMPLE
    cd '\\YOUR-NAS\Share\Github Backups'
    powershell -ExecutionPolicy Bypass -File .\Backup-GitHubRepos.ps1

.EXAMPLE
    .\Backup-GitHubRepos.ps1 -ExcludeForks -Destination D:\Backups

.NOTES
    Works on Windows PowerShell 5.1 and PowerShell 7+ (Windows, macOS, Linux).
    For the best result install Git for Windows (includes Git LFS): https://git-scm.com
#>
[CmdletBinding()]
param(
    # CHANGE THIS to your own GitHub user name. This default is the author's account.
    [string]$UserName = 'Deovandski',
    [string]$Destination = (Get-Location -PSProvider FileSystem).ProviderPath,
    [ValidateSet('Auto', 'Git', 'Zip')]
    [string]$Method = 'Auto',
    [switch]$ExcludeForks,
    [switch]$ExcludeArchived,
    [switch]$Force,
    [string]$Token = $env:GITHUB_TOKEN,
    [string]$StagingPath = [IO.Path]::GetTempPath()
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest is drastically slower with the progress bar on 5.1
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
Add-Type -AssemblyName System.IO.Compression.FileSystem

$UserAgent = 'GitHub-Backup-Script'
$script:IncompleteMarker = '_BACKUP-INCOMPLETE.txt'

# Never let git (or Git Credential Manager) stop and wait for a password, e.g. for a private submodule.
$env:GIT_TERMINAL_PROMPT = '0'
$env:GCM_INTERACTIVE = 'Never'

#region Helpers --------------------------------------------------------------------------------

function Invoke-Git {
    # Runs git without PowerShell turning its progress messages on stderr into errors.
    param([string[]]$Arguments)
    $ErrorActionPreference = 'Continue'
    # safe.directory=* stops git refusing to work on folders it thinks another user owns
    # ("dubious ownership"), which happens a lot on network shares and NAS drives.
    $output = & git -c 'safe.directory=*' @Arguments 2>&1 | ForEach-Object { "$_" }
    [pscustomobject]@{ ExitCode = $LASTEXITCODE; Output = (@($output) -join [Environment]::NewLine).Trim() }
}

function Remove-Tree {
    # Deletes a folder, retrying briefly in case antivirus or the indexer holds a file open.
    param([string]$Path)
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        if (-not (Test-Path -LiteralPath $Path)) { return }
        try { Remove-Item -LiteralPath $Path -Recurse -Force -ErrorAction Stop; return }
        catch { if ($attempt -eq 3) { throw }; Start-Sleep -Milliseconds 750 }
    }
}

function Get-SafeName {
    param([string]$Name)
    $invalid = [IO.Path]::GetInvalidFileNameChars()
    $safe = -join ($Name.ToCharArray() | ForEach-Object { if ($invalid -contains $_) { '_' } else { $_ } })
    $safe = $safe.TrimEnd('.', ' ')               # Windows can't handle trailing dots/spaces
    if ([string]::IsNullOrWhiteSpace($safe)) { $safe = '_repo' }
    $safe
}

function Remove-GitMetadata {
    # Strips source control: the root .git folder plus the .git files left by submodules.
    param([string]$Path)
    Remove-Tree (Join-Path $Path '.git')
    Get-ChildItem -LiteralPath $Path -Recurse -Force -Filter '.git' -ErrorAction SilentlyContinue |
        Sort-Object { $_.FullName.Length } -Descending |
        ForEach-Object { Remove-Tree $_.FullName }
}

function Test-UsesLfs {
    param([string]$Path)
    $hits = Get-ChildItem -LiteralPath $Path -Recurse -Force -File -Filter '.gitattributes' -ErrorAction SilentlyContinue |
        Select-String -Pattern 'filter=lfs' -SimpleMatch -List
    @($hits).Count -gt 0
}

function Get-FolderSizeMB {
    param([string]$Path)
    $sum = (Get-ChildItem -LiteralPath $Path -Recurse -Force -File -ErrorAction SilentlyContinue |
        Measure-Object -Property Length -Sum).Sum
    if ($null -eq $sum) { $sum = 0 }
    [math]::Round($sum / 1MB, 2)
}

function Publish-Folder {
    # Copies a finished repo from the local staging folder to the backup location (local disk,
    # mapped drive or \\server\share). A marker file sits in the folder until the copy is done,
    # so an interrupted copy is never mistaken for a finished backup.
    # (No folder rename at the end: NAS/Samba shares refuse to rename a folder while anything,
    # such as an indexer or virus scanner, has one of the new files inside it open.)
    param([string]$Source, [string]$Target)
    New-Item -ItemType Directory -Path $Target -Force | Out-Null
    $marker = Join-Path $Target $script:IncompleteMarker
    New-Item -ItemType File -Path $marker -Force | Out-Null
    if ($env:OS -eq 'Windows_NT') {
        # robocopy: retries on network hiccups, handles paths over 260 characters, copies in parallel
        $null = & robocopy $Source $Target /E /R:3 /W:5 /MT:16 /NFL /NDL /NJH /NJS /NP
        if ($LASTEXITCODE -ge 8) { throw "robocopy failed copying to '$Target' (exit code $LASTEXITCODE)." }
    }
    else {
        Get-ChildItem -LiteralPath $Source -Force | Copy-Item -Destination $Target -Recurse -Force
    }
    Remove-Tree $marker
}

function Get-PublicRepos {
    param([string]$User, [hashtable]$Headers)
    $all = New-Object System.Collections.Generic.List[object]
    $page = 1
    do {
        $uri = "https://api.github.com/users/$User/repos?type=owner&sort=full_name&per_page=100&page=$page"
        try {
            $response = Invoke-RestMethod -Uri $uri -Headers $Headers -Method Get -UseBasicParsing
        }
        catch {
            $status = $null
            if ($_.Exception.PSObject.Properties['Response'] -and $_.Exception.Response) {
                $status = [int]$_.Exception.Response.StatusCode
            }
            if ($status -eq 404) { throw "GitHub user '$User' was not found." }
            if ($status -eq 403 -or $status -eq 429) {
                throw "GitHub API rate limit reached. Wait an hour, or set `$env:GITHUB_TOKEN to a personal access token and run again."
            }
            throw
        }
        $batch = if ($null -eq $response) { @() } else { @($response) }
        foreach ($repo in $batch) { $all.Add($repo) }
        $page++
    } while ($batch.Count -eq 100)
    $all.ToArray()
}

function Backup-WithGit {
    param($Repo, [string]$Target)
    $notes = New-Object System.Collections.Generic.List[string]

    # Skip LFS downloads during the clone; they're pulled explicitly afterwards, which also
    # works when git-lfs is installed but `git lfs install` was never run.
    $env:GIT_LFS_SKIP_SMUDGE = '1'
    try {
        $clone = Invoke-Git @(
            '-c', 'core.longpaths=true', '-c', 'credential.helper=', '-c', 'advice.detachedHead=false',
            'clone', '--depth', '1', '--recurse-submodules', '--shallow-submodules', '--quiet',
            $Repo.clone_url, $Target)
    }
    finally { Remove-Item Env:\GIT_LFS_SKIP_SMUDGE -ErrorAction SilentlyContinue }

    $hasHead = $false
    $commit = ''
    if (Test-Path -LiteralPath (Join-Path $Target '.git')) {
        $head = Invoke-Git @('-C', $Target, 'rev-parse', 'HEAD')
        if ($head.ExitCode -eq 0) { $hasHead = $true; $commit = $head.Output }
    }

    if ($clone.ExitCode -ne 0) {
        if (-not $hasHead) {
            return [pscustomobject]@{ Success = $false; Empty = $false; Commit = ''; Notes = "git clone failed: $($clone.Output)" }
        }
        $notes.Add('Some submodules could not be downloaded (private or no longer exist).')
    }

    if (-not $hasHead) {
        Remove-GitMetadata $Target
        return [pscustomobject]@{ Success = $true; Empty = $true; Commit = ''; Notes = 'Repository is empty (no commits).' }
    }

    if (Test-UsesLfs $Target) {
        if ($script:HasGitLfs) {
            $lfs = Invoke-Git @('-C', $Target, 'lfs', 'pull')
            $lfsSub = Invoke-Git @('-C', $Target, 'submodule', 'foreach', '--recursive', 'git lfs pull')
            if ($lfs.ExitCode -ne 0 -or $lfsSub.ExitCode -ne 0) {
                $notes.Add('Git LFS download failed; some large files may be pointer stubs.')
            }
            else { $notes.Add('Git LFS files downloaded.') }
        }
        else {
            $notes.Add('Uses Git LFS but git-lfs is not installed; large files are pointer stubs.')
        }
    }

    Remove-GitMetadata $Target
    [pscustomobject]@{ Success = $true; Empty = $false; Commit = $commit; Notes = ($notes -join ' ') }
}

function Backup-WithZip {
    param($Repo, [string]$Target)
    # Temp folder sits next to the local staging folder so the move below never crosses drives.
    $tmp = Join-Path $script:WorkRoot ('_zip_' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $tmp -Force | Out-Null
    try {
        $branch = (($Repo.default_branch -split '/') | ForEach-Object { [uri]::EscapeDataString($_) }) -join '/'
        $url = "https://github.com/$($Repo.full_name)/archive/refs/heads/$branch.zip"
        $zip = Join-Path $tmp 'repo.zip'
        try {
            Invoke-WebRequest -Uri $url -OutFile $zip -Headers @{ 'User-Agent' = $UserAgent } -UseBasicParsing
        }
        catch {
            if ($Repo.size -eq 0) { return [pscustomobject]@{ Success = $true; Empty = $true; Notes = 'Repository is empty (no commits).' } }
            throw
        }
        $extract = Join-Path $tmp 'x'
        [IO.Compression.ZipFile]::ExtractToDirectory($zip, $extract)

        $top = @(Get-ChildItem -LiteralPath $extract -Force)
        $source = if ($top.Count -eq 1 -and $top[0].PSIsContainer) { $top[0].FullName } else { $extract }
        New-Item -ItemType Directory -Path $Target -Force | Out-Null
        Get-ChildItem -LiteralPath $source -Force | Move-Item -Destination $Target

        $notes = 'Default-branch archive.'
        if (Test-Path -LiteralPath (Join-Path $Target '.gitmodules')) { $notes += ' Submodule folders are empty in zip archives.' }
        if (Test-UsesLfs $Target) { $notes += ' Uses Git LFS; large files may be pointer stubs.' }
        [pscustomobject]@{ Success = $true; Empty = $false; Notes = $notes }
    }
    finally { Remove-Tree $tmp }
}

#endregion

#region Main -----------------------------------------------------------------------------------

$gitCmd = Get-Command git -ErrorAction SilentlyContinue
$script:HasGitLfs = $false
if ($gitCmd) { $script:HasGitLfs = ((Invoke-Git @('lfs', 'version')).ExitCode -eq 0) }

switch ($Method) {
    'Auto' { $useGit = [bool]$gitCmd }
    'Git' { if (-not $gitCmd) { throw 'git was not found on PATH. Install Git (https://git-scm.com) or use -Method Zip.' }; $useGit = $true }
    'Zip' { $useGit = $false }
}

$dateStamp = (Get-Date).ToString('MM-dd-yyyy')
$script:BackupRoot = Join-Path $Destination "Github Full Backup $dateStamp"
New-Item -ItemType Directory -Path $script:BackupRoot -Force | Out-Null

$transcriptStarted = $false
try { Start-Transcript -LiteralPath (Join-Path $script:BackupRoot '_backup-log.txt') -Append | Out-Null; $transcriptStarted = $true } catch { }

# Local scratch folder. Cloning straight onto a network share is slow (thousands of tiny writes)
# and trips git's ownership checks, so all the work happens here and only finished folders are copied.
$script:WorkRoot = Join-Path $StagingPath ('gh-backup-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Path $script:WorkRoot -Force | Out-Null
Push-Location -LiteralPath $script:WorkRoot   # keeps git/robocopy from running with a \\server working directory

try {
    Write-Host "Backup folder : $script:BackupRoot"
    Write-Host "Staging folder: $script:WorkRoot"
    if ($useGit) {
        $lfsText = if ($script:HasGitLfs) { 'with Git LFS' } else { 'without Git LFS (install it for LFS repos)' }
        Write-Host "Method        : git shallow clone, $lfsText; zip fallback = $($Method -eq 'Auto')"
    }
    else {
        if ($Method -eq 'Auto') { Write-Warning 'git not found; using zip archives. Install Git for submodule and LFS support.' }
        Write-Host 'Method        : zip archives'
    }

    $headers = @{ 'User-Agent' = $UserAgent; 'Accept' = 'application/vnd.github+json'; 'X-GitHub-Api-Version' = '2022-11-28' }
    if ($Token) { $headers['Authorization'] = "Bearer $Token" }

    Write-Host "Listing public repositories for '$UserName'..."
    $repos = @(Get-PublicRepos -User $UserName -Headers $headers)
    if ($ExcludeForks) { $repos = @($repos | Where-Object { -not $_.fork }) }
    if ($ExcludeArchived) { $repos = @($repos | Where-Object { -not $_.archived }) }
    Write-Host "Found $($repos.Count) repositories.`n"

    ConvertTo-Json -InputObject $repos -Depth 10 |
        Set-Content -LiteralPath (Join-Path $script:BackupRoot '_repos-metadata.json') -Encoding UTF8

    $results = New-Object System.Collections.Generic.List[object]
    $i = 0
    foreach ($repo in $repos) {
        $i++
        $target = Join-Path $script:BackupRoot (Get-SafeName $repo.name)
        Write-Host ("[{0}/{1}] {2}" -f $i, $repos.Count, $repo.full_name) -ForegroundColor Cyan

        $row = [ordered]@{
            Repository    = $repo.full_name
            Status        = ''
            Method        = ''
            Commit        = ''
            DefaultBranch = $repo.default_branch
            IsFork        = $repo.fork
            IsArchived    = $repo.archived
            LastPush      = $repo.pushed_at
            SizeMB        = $null
            Notes         = ''
            Url           = $repo.html_url
        }

        # Leftover from older versions of this script, which copied to "<repo>.partial" first.
        if (Test-Path -LiteralPath "$target.partial") {
            try { Remove-Tree "$target.partial" } catch { Write-Warning "      could not delete leftover $target.partial; delete it by hand" }
        }

        if (Test-Path -LiteralPath $target) {
            $incomplete = (Test-Path -LiteralPath (Join-Path $target '.git')) -or
                          (Test-Path -LiteralPath (Join-Path $target $script:IncompleteMarker))
            $hasContent = @(Get-ChildItem -LiteralPath $target -Force).Count -gt 0
            if ($hasContent -and -not $incomplete -and -not $Force) {
                Write-Host '      already backed up, skipping (use -Force to redo)' -ForegroundColor DarkGray
                $row.Status = 'Skipped'; $row.Notes = 'Already present in this backup.'
                $row.SizeMB = Get-FolderSizeMB $target
                $results.Add([pscustomobject]$row); continue
            }
            Remove-Tree $target
        }

        # Each repo is built on the local disk first, then copied to the backup location in one go.
        $stage = Join-Path $script:WorkRoot (Get-SafeName $repo.name)
        try {
            Remove-Tree $stage
            $outcome = $null
            if ($useGit) {
                $outcome = Backup-WithGit -Repo $repo -Target $stage
                $row.Method = 'git'
                if (-not $outcome.Success) {
                    Remove-Tree $stage
                    if ($Method -ne 'Auto') { throw $outcome.Notes }
                    Write-Warning "      $($outcome.Notes)"
                    Write-Warning '      falling back to zip archive'
                    $outcome = $null
                }
            }
            if (-not $outcome) {
                $outcome = Backup-WithZip -Repo $repo -Target $stage
                $row.Method = 'zip'
            }

            if (-not (Test-Path -LiteralPath $stage)) { New-Item -ItemType Directory -Path $stage | Out-Null }
            $row.Status = if ($outcome.Empty) { 'Empty' } else { 'OK' }
            if ($outcome.PSObject.Properties['Commit']) { $row.Commit = $outcome.Commit }
            $row.Notes = $outcome.Notes
            $row.SizeMB = Get-FolderSizeMB $stage

            Publish-Folder -Source $stage -Target $target

            $color = if ($row.Notes -match 'stub|could not|failed') { 'Yellow' } else { 'Green' }
            Write-Host ("      {0} via {1}, {2} MB {3}" -f $row.Status, $row.Method, $row.SizeMB, $row.Notes) -ForegroundColor $color
        }
        catch {
            $row.Status = 'Failed'
            $row.Notes = $_.Exception.Message
            Write-Host "      FAILED: $($_.Exception.Message)" -ForegroundColor Red
            # If this delete fails too, the marker file stays, so the next run still redoes the repo.
            try { Remove-Tree $target } catch { }
        }
        finally {
            try { Remove-Tree $stage } catch { }
        }
        $results.Add([pscustomobject]$row)
    }

    $results | Export-Csv -LiteralPath (Join-Path $script:BackupRoot '_backup-summary.csv') -NoTypeInformation -Encoding UTF8

    $ok = @($results | Where-Object { $_.Status -in 'OK', 'Empty', 'Skipped' }).Count
    $failed = @($results | Where-Object { $_.Status -eq 'Failed' })
    $totalMB = 0
    foreach ($r in $results) { if ($r.SizeMB) { $totalMB += $r.SizeMB } }
    $totalMB = [math]::Round($totalMB, 2)

    Write-Host ''
    Write-Host "Done: $ok of $($results.Count) repositories backed up ($totalMB MB) to:" -ForegroundColor Green
    Write-Host "  $script:BackupRoot"
    if ($failed.Count) {
        Write-Host "$($failed.Count) failed (run the script again to retry them):" -ForegroundColor Red
        $failed | ForEach-Object { Write-Host "  - $($_.Repository): $($_.Notes)" -ForegroundColor Red }
    }
}
finally {
    Pop-Location
    try { Remove-Tree $script:WorkRoot } catch { Write-Warning "Could not delete staging folder $script:WorkRoot" }
    if ($transcriptStarted) { Stop-Transcript | Out-Null }
}

if ($failed.Count) { exit 1 }

#endregion
