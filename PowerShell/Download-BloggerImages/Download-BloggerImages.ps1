#Requires -Version 5.1
<#
.SYNOPSIS
    Downloads every image used in a Blogger (blogspot) blog's posts and pages, at full size, one folder per post.

.DESCRIPTION
    Blogger keeps its pictures on Google's servers (blogger.googleusercontent.com, *.bp.blogspot.com,
    lh*.googleusercontent.com), and posts usually show smaller copies of them. This script reads the blog's
    public JSON feed (posts, then pages), finds every Google-hosted image link, turns each into the link to the
    original size (/s0/ or =s0), and downloads it.

    Images are saved in one folder per post (yyyy-MM-dd_post-title), pages under pages\, and manifest.csv maps
    each file to its post. That makes it easier to move a blog to another host. An image used in several posts
    is downloaded once, into the first post's folder.

    Images that were uploaded but never used in a post aren't in the feed. Blogger's Media Manager lists them,
    but only to the signed-in owner, so the script can't read it. Copy its links with the browser snippet at the
    bottom of this file, then run the script with -UrlFile.

    Written for moving deovandski.blogspot.com to GitHub Pages (Deovandski/Deovandski).

.PARAMETER BlogUrl
    The blog's address, for example https://yourblog.blogspot.com. CHANGE THIS: the default is the author's blog.

.PARAMETER BlogId
    Optional. The blog's numeric id, if the address doesn't work (for example a custom domain that has moved).
    It's in the blog's dashboard address: blogger.com/blog/posts/<id>. It is NOT the number in a Media Manager
    album address.

.PARAMETER OutDir
    Where to save the images. Default: a BloggerImages folder in the current folder.

.PARAMETER UrlFile
    A text file of image links, one per line (for example copied from the Media Manager). Downloads those
    instead of reading the feed.

.PARAMETER Flat
    Put every image in one folder instead of one folder per post.

.EXAMPLE
    .\Download-BloggerImages.ps1 -BlogUrl https://yourblog.blogspot.com

.EXAMPLE
    .\Download-BloggerImages.ps1 -BlogUrl https://yourblog.blogspot.com -OutDir D:\BlogBackup\images -Flat

.EXAMPLE
    .\Download-BloggerImages.ps1 -UrlFile .\mediamanager-urls.txt -OutDir .\BloggerImages-MediaManager

.NOTES
    Run it:   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Download-BloggerImages.ps1 -BlogUrl <address>
    Exit codes: 0 = every image downloaded, 1 = some failed (listed in manifest.csv), 2 = no images found.
#>

[CmdletBinding()]
param(
    [string] $BlogUrl = 'https://deovandski.blogspot.com',   # CHANGE THIS to your blog's address
    [string] $BlogId,
    [string] $OutDir = (Join-Path (Get-Location) 'BloggerImages'),
    [string] $UrlFile,
    [switch] $Flat
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # makes Invoke-WebRequest much faster on PowerShell 5.1
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$ImgRegex = '(?i)https?://(?:blogger\.googleusercontent\.com/img/|\d+\.bp\.blogspot\.com/|lh\d+\.googleusercontent\.com/)[^"''\s<>)\\]+'

# The link to an image's original size.
function Get-FullSizeUrl([string]$u) {
    $u = $u -replace '&amp;', '&'
    # New style:  .../img/a/AVvXsE...=s1600  or  =w640-h480-rw
    if ($u -match '=[swh]\d+[^/]*$') { return ($u -replace '=[swh]\d+[^/]*$', '=s0') }
    # Old style:  .../s1600/name.jpg  or  .../w640-h480/name.jpg  or  .../s1600-h/name.jpg
    return ($u -replace '/(?:s\d+|w\d+-h\d+)(?:-[a-zA-Z0-9-]*)?/(?=[^/]+$)', '/s0/')
}

function Get-ShortHash([string]$s) {
    $md5 = [Security.Cryptography.MD5]::Create()
    $hex = [BitConverter]::ToString($md5.ComputeHash([Text.Encoding]::UTF8.GetBytes($s))) -replace '-', ''
    return $hex.Substring(0, 10).ToLower()
}

# A name that's safe as a Windows file or folder name.
function Get-SafeName([string]$s, [int]$max = 60) {
    $s = [Uri]::UnescapeDataString($s)
    $s = ($s -replace '[\\/:*?"<>|\r\n\t]', '').Trim()
    $s = ($s -replace '\s+', '-')
    if ($s.Length -gt $max) { $s = $s.Substring(0, $max) }
    return $s.Trim('.', '-', ' ')
}

function Get-ExtFromContentType([string]$ct) {
    switch -Regex ($ct) {
        'jpeg|jpg' { return '.jpg' }
        'png'      { return '.png' }
        'gif'      { return '.gif' }
        'webp'     { return '.webp' }
        'heic'     { return '.heic' }
        'bmp'      { return '.bmp' }
    }
    return '.jpg'
}

# Every entry of a Blogger feed, 150 at a time.
function Get-FeedEntries([string]$feedBase) {
    $all = @()
    $start = 1
    $page = 150
    while ($true) {
        $url = "$feedBase`?alt=json&max-results=$page&start-index=$start"
        Write-Host "  Reading feed: start-index=$start"
        $data = Invoke-RestMethod -Uri $url -UseBasicParsing
        if (-not ($data.feed.PSObject.Properties.Name -contains 'entry')) { break }   # no (more) entries
        $entries = @($data.feed.entry)
        if ($entries.Count -eq 0 -or $null -eq $entries[0]) { break }
        $all += $entries
        if ($entries.Count -lt $page) { break }
        $start += $page
    }
    return $all
}

# ---------- 1. Collect image links ----------
$items = New-Object System.Collections.Generic.List[object]
$seen = New-Object 'System.Collections.Generic.HashSet[string]'

function Add-Image($folder, $postTitle, $postUrl, $rawUrl) {
    $full = Get-FullSizeUrl $rawUrl
    if ($seen.Add($full)) {
        $items.Add([pscustomobject]@{ Folder = $folder; PostTitle = $postTitle; PostUrl = $postUrl; Url = $full; Original = ($rawUrl -replace '&amp;', '&') })
    }
}

if ($UrlFile) {
    Write-Host "Reading links from $UrlFile"
    Get-Content -LiteralPath $UrlFile | Where-Object { $_ -match $ImgRegex } | ForEach-Object {
        Add-Image 'mediamanager' '' '' $_.Trim()
    }
} else {
    $feeds = @()
    if ($BlogUrl) { $feeds += "$($BlogUrl.TrimEnd('/'))/feeds" }
    if ($BlogId) { $feeds += "https://www.blogger.com/feeds/$BlogId" }
    if ($feeds.Count -eq 0) { Write-Host 'Give -BlogUrl (or -BlogId, or -UrlFile).' -ForegroundColor Red; exit 2 }
    foreach ($kind in 'posts', 'pages') {
        Write-Host "Collecting $kind..."
        $entries = $null
        foreach ($feed in $feeds) {
            try {
                $entries = @(Get-FeedEntries "$feed/$kind/default")
                break
            } catch {
                Write-Warning "Could not read $feed/$kind/default ($($_.Exception.Message))"
            }
        }
        if ($null -eq $entries) { continue }
        Write-Host "  $($entries.Count) $kind"
        foreach ($e in $entries) {
            $title = "$($e.title.'$t')"
            if (-not $title) { $title = 'untitled' }
            $link = ($e.link | Where-Object { $_.rel -eq 'alternate' } | Select-Object -First 1).href
            $date = 'nodate'
            try { $date = ([datetime]$e.published.'$t').ToString('yyyy-MM-dd') } catch { }
            if ($kind -eq 'pages') { $folder = "pages\$(Get-SafeName $title)" }
            else { $folder = "$date`_$(Get-SafeName $title)" }
            $html = ''
            if ($e.PSObject.Properties.Name -contains 'content') { $html += "$($e.content.'$t')" }
            if ($e.PSObject.Properties.Name -contains 'summary') { $html += "$($e.summary.'$t')" }
            foreach ($m in [regex]::Matches($html, $ImgRegex)) { Add-Image $folder $title $link $m.Value }
        }
    }
}

Write-Host "`nFound $($items.Count) unique images.`n"
if ($items.Count -eq 0) {
    Write-Host 'Nothing to download. If the blog has no posts left (or none with pictures), its images may only be' -ForegroundColor Yellow
    Write-Host 'in the Media Manager: see the note at the bottom of this script, then run it again with -UrlFile.' -ForegroundColor Yellow
    exit 2
}

# ---------- 2. Download ----------
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$manifest = New-Object System.Collections.Generic.List[object]
$i = 0
$ok = 0
$fail = 0

foreach ($it in $items) {
    $i++
    if ($Flat) { $dir = $OutDir } else { $dir = Join-Path $OutDir $it.Folder }
    New-Item -ItemType Directory -Force -Path $dir | Out-Null

    $leaf = ([Uri]$it.Url).Segments[-1]
    $name = Get-SafeName ($leaf -replace '=s0$', '') 120
    $hasExt = $name -match '\.(jpe?g|png|gif|webp|bmp|heic)$'
    if (-not $hasExt -or $name.Length -lt 3 -or $name -like 'AVvXsE*') { $name = "img_$(Get-ShortHash $it.Url)"; $hasExt = $false }

    $tmp = Join-Path $dir ".download_$i.tmp"
    $resp = $null
    foreach ($try in @($it.Url, $it.Url, $it.Original)) {   # retry once, then fall back to the link as the post had it
        try { $resp = Invoke-WebRequest -Uri $try -OutFile $tmp -PassThru -UseBasicParsing -TimeoutSec 120; break }
        catch { Start-Sleep -Seconds 2 }
    }

    if (-not $resp) {
        $fail++
        Write-Warning "[$i/$($items.Count)] FAILED $($it.Url)"
        Remove-Item -LiteralPath $tmp -ErrorAction SilentlyContinue
        $manifest.Add([pscustomobject]@{ Status = 'failed'; File = ''; PostTitle = $it.PostTitle; PostUrl = $it.PostUrl; ImageUrl = $it.Url })
        continue
    }

    if (-not $hasExt) { $name += Get-ExtFromContentType "$($resp.Headers['Content-Type'])" }
    $target = Join-Path $dir $name
    $n = 1
    while (Test-Path -LiteralPath $target) {
        $target = Join-Path $dir ('{0}_{1}{2}' -f [IO.Path]::GetFileNameWithoutExtension($name), $n, [IO.Path]::GetExtension($name))
        $n++
    }
    Move-Item -LiteralPath $tmp -Destination $target
    $ok++
    $rel = $target.Substring($OutDir.Length).TrimStart('\', '/')
    Write-Host ('[{0}/{1}] {2}' -f $i, $items.Count, $rel)
    $manifest.Add([pscustomobject]@{ Status = 'ok'; File = $rel; PostTitle = $it.PostTitle; PostUrl = $it.PostUrl; ImageUrl = $it.Url })
}

$manifestPath = Join-Path $OutDir 'manifest.csv'
$manifest | Export-Csv -LiteralPath $manifestPath -NoTypeInformation -Encoding UTF8
Write-Host "`nDone. $ok downloaded, $fail failed. Manifest: $manifestPath"
if ($fail -gt 0) { exit 1 }
exit 0

<#
---------- OPTIONAL: get the links straight from the Media Manager ----------
Use this for images that were uploaded but never used in a post.

1. Sign in to Blogger and open your Media Manager album (blogger.com/mediamanager/album/<number>).
2. Scroll to the very bottom so every thumbnail loads.
3. Press F12, go to Console, paste the line below and press Enter (Chrome or Edge):

   copy([...new Set([...document.querySelectorAll('img')].map(i=>i.currentSrc||i.src).filter(s=>/googleusercontent|bp\.blogspot/.test(s)))].join('\n'))

4. Paste the clipboard into mediamanager-urls.txt and run:
   .\Download-BloggerImages.ps1 -UrlFile .\mediamanager-urls.txt -OutDir .\BloggerImages-MediaManager

The thumbnails are small copies; the script turns each link into the full-size one.
#>
