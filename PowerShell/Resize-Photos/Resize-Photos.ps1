#Requires -Version 5.1
<#
.SYNOPSIS
    Shrinks JPEG and PNG pictures to a maximum size on their long side (2400 px by default), in place or into
    another folder, keeping the date taken and dropping the location (GPS).

.DESCRIPTION
    Photos straight from a phone or camera are often 4000 to 8000 px wide and 3 to 15 MB each, far more than a
    website or a git repository needs. This script finds every .jpg, .jpeg and .png under a folder and, for each
    one whose long side is over -MaxSize:

      - turns it upright first, if its EXIF says it was shot sideways (so it never ends up rotated),
      - resizes it with high-quality bicubic filtering so its long side is -MaxSize,
      - saves a JPEG as JPEG (quality -Quality) and a PNG as PNG (lossless, transparency kept),
      - copies the EXIF over (date taken, camera and so on), with the orientation reset to "upright" and the
        pixel size updated; the GPS location and the old embedded thumbnail are left out (keep the location
        with -KeepGps),
      - keeps the result only if it's smaller than the original. Otherwise the file is left alone.

    Pictures already within -MaxSize are not touched at all. To remove the location from those, run
    Remove-PhotoGps (in this repository) on the same folder.

    -Check changes nothing: it lists the pictures over -MaxSize and exits with code 1 if there are any.

    Each file is read into memory and closed before anything is written, so Windows never refuses the
    write because the file is still open (the bug fixed in Deovandski/Deovandski#405).

    Uses System.Drawing (GDI+), which comes with Windows, so nothing needs installing. Other formats
    (WebP, HEIC, GIF, TIFF) are skipped.

    Ported from scripts/photos-resize.mjs in github.com/Deovandski/Deovandski (which uses Node and sharp).

.PARAMETER Path
    The folder to search (with its subfolders), or a single picture. If you leave it out, the script asks.

.PARAMETER MaxSize
    The longest side, in pixels, a picture may have. Default 2400.

.PARAMETER Quality
    JPEG quality, 1 to 100. Default 88. PNGs are always lossless.

.PARAMETER OutDir
    Save the resized copies here (with the same subfolders) and leave the originals alone. Without it, the
    pictures are replaced in place.

.PARAMETER KeepGps
    Keep the GPS location in resized JPEGs. By default it's dropped.

.PARAMETER Check
    Report only: list pictures over -MaxSize and exit 1 if there are any. Nothing is written.

.PARAMETER NoRecurse
    Only look in the folder itself, not its subfolders.

.EXAMPLE
    .\Resize-Photos.ps1 -Path 'D:\Photos\Trip' -Check
    Lists the pictures over 2400 px. Changes nothing.

.EXAMPLE
    .\Resize-Photos.ps1 -Path 'D:\Photos\Trip' -OutDir 'D:\Photos\Trip-web'
    Writes resized copies to Trip-web and leaves the originals as they are.

.EXAMPLE
    .\Resize-Photos.ps1 -Path 'C:\Code\my-site\content' -MaxSize 1920 -Quality 85
    Shrinks the pictures in a website's content folder in place.

.NOTES
    Run it:   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Resize-Photos.ps1 -Path <folder>
    Exit codes: 0 = done (or nothing to do), 1 = -Check found pictures over -MaxSize,
                2 = bad path or option, 3 = some pictures failed (listed at the end, left as they were).
#>

[CmdletBinding()]
param(
    [string] $Path,
    [ValidateRange(16, 65000)] [int] $MaxSize = 2400,
    [ValidateRange(1, 100)] [int] $Quality = 88,
    [string] $OutDir,
    [switch] $KeepGps,
    [switch] $Check,
    [switch] $NoRecurse
)

Set-StrictMode -Version 2
Add-Type -AssemblyName System.Drawing

# EXIF property ids (as GDI+ numbers them).
$PropOrientation = 0x0112
$PropPixelX      = 0xA002
$PropPixelY      = 0xA003
$PropGpsPointer  = 0x8825

# How to turn a picture upright for each EXIF orientation value (1 = already upright).
$Upright = @{
    2 = [System.Drawing.RotateFlipType]::RotateNoneFlipX
    3 = [System.Drawing.RotateFlipType]::Rotate180FlipNone
    4 = [System.Drawing.RotateFlipType]::Rotate180FlipX
    5 = [System.Drawing.RotateFlipType]::Rotate90FlipX
    6 = [System.Drawing.RotateFlipType]::Rotate90FlipNone
    7 = [System.Drawing.RotateFlipType]::Rotate270FlipX
    8 = [System.Drawing.RotateFlipType]::Rotate270FlipNone
}

$JpegCodec = [System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object { $_.MimeType -eq 'image/jpeg' }

# The EXIF orientation of a loaded picture (1 when it has none).
function Get-Orientation([System.Drawing.Image]$Img) {
    if ($Img.PropertyIdList -notcontains $PropOrientation) { return 1 }
    $v = $Img.GetPropertyItem($PropOrientation).Value
    if ($null -eq $v -or $v.Length -lt 2) { return 1 }
    return [int][BitConverter]::ToUInt16($v, 0)
}

# True for EXIF entries that must not be copied to the resized picture.
function Test-SkipProperty([int]$Id) {
    if ($Id -ge 0x5000 -and $Id -le 0x5FFF) { return $true }                       # the old embedded thumbnail
    if (-not $KeepGps -and ($Id -le 0x001F -or $Id -eq $PropGpsPointer)) { return $true }   # GPS location
    return $false
}

# Writes a whole number into an EXIF entry of type SHORT (3) or LONG (4).
function Set-PropertyNumber($Prop, [int]$Value) {
    if ($Prop.Type -eq 3) { $Prop.Value = [BitConverter]::GetBytes([uint16]$Value); $Prop.Len = 2 }
    elseif ($Prop.Type -eq 4) { $Prop.Value = [BitConverter]::GetBytes([uint32]$Value); $Prop.Len = 4 }
}

# Loads a picture from bytes. The returned stream must stay open while the picture is used.
function Open-Picture([byte[]]$Bytes) {
    $stream = New-Object System.IO.MemoryStream(, $Bytes)
    try {
        $img = [System.Drawing.Image]::FromStream($stream, $true, $false)
    } catch {
        $stream.Dispose()
        throw
    }
    return @{ Image = $img; Stream = $stream }
}

# Width and height after turning upright.
function Get-UprightSize([System.Drawing.Image]$Img) {
    $o = Get-Orientation $Img
    if ($o -ge 5 -and $o -le 8) { return @($Img.Height, $Img.Width) }
    return @($Img.Width, $Img.Height)
}

# Resizes one picture and returns the new file's bytes.
function Convert-Picture([System.Drawing.Image]$Src, [bool]$IsPng) {
    $orientation = Get-Orientation $Src
    if ($Upright.ContainsKey($orientation)) { $Src.RotateFlip($Upright[$orientation]) }
    $w = $Src.Width
    $h = $Src.Height
    $scale = $MaxSize / [double][Math]::Max($w, $h)
    $nw = [Math]::Max(1, [int][Math]::Round($w * $scale))
    $nh = [Math]::Max(1, [int][Math]::Round($h * $scale))

    if ($IsPng) { $format = [System.Drawing.Imaging.PixelFormat]::Format32bppArgb }
    else { $format = [System.Drawing.Imaging.PixelFormat]::Format24bppRgb }
    $dst = New-Object System.Drawing.Bitmap($nw, $nh, $format)
    $attrs = New-Object System.Drawing.Imaging.ImageAttributes
    $out = New-Object System.IO.MemoryStream
    try {
        $dst.SetResolution($Src.HorizontalResolution, $Src.VerticalResolution)
        $g = [System.Drawing.Graphics]::FromImage($dst)
        try {
            $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
            $g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
            $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::HighQuality
            $g.CompositingQuality = [System.Drawing.Drawing2D.CompositingQuality]::HighQuality
            if ($IsPng) { $g.Clear([System.Drawing.Color]::Transparent) }
            # TileFlipXY stops the edges from fading into a thin dark border.
            $attrs.SetWrapMode([System.Drawing.Drawing2D.WrapMode]::TileFlipXY)
            $g.DrawImage($Src, (New-Object System.Drawing.Rectangle(0, 0, $nw, $nh)), 0, 0, $w, $h,
                [System.Drawing.GraphicsUnit]::Pixel, $attrs)
        } finally {
            $g.Dispose()
        }

        # Copy the EXIF: dates, camera, colour profile. Orientation becomes upright, pixel size the new one.
        foreach ($prop in $Src.PropertyItems) {
            if (Test-SkipProperty $prop.Id) { continue }
            if ($prop.Id -eq $PropOrientation) { Set-PropertyNumber $prop 1 }
            elseif ($prop.Id -eq $PropPixelX) { Set-PropertyNumber $prop $nw }
            elseif ($prop.Id -eq $PropPixelY) { Set-PropertyNumber $prop $nh }
            try { $dst.SetPropertyItem($prop) } catch { }   # a few entries can't be written back; they're left out
        }

        if ($IsPng) {
            $dst.Save($out, [System.Drawing.Imaging.ImageFormat]::Png)
        } else {
            $params = New-Object System.Drawing.Imaging.EncoderParameters(1)
            $params.Param[0] = New-Object System.Drawing.Imaging.EncoderParameter([System.Drawing.Imaging.Encoder]::Quality, [long]$Quality)
            $dst.Save($out, $JpegCodec, $params)
            $params.Dispose()
        }
        return , $out.ToArray()
    } finally {
        $out.Dispose()
        $attrs.Dispose()
        $dst.Dispose()
    }
}

function Format-MB([long]$Bytes) { return ('{0:N1} MB' -f ($Bytes / 1MB)) }

# ------------------------------------------------------------------------------------------------- main
if (-not $Path) { $Path = Read-Host 'Folder (or picture) to resize' }
$Path = $Path.Trim().Trim('"')
if (-not (Test-Path -LiteralPath $Path)) {
    Write-Host "Not found: $Path" -ForegroundColor Red
    exit 2
}
$item = Get-Item -LiteralPath $Path
if ($item.PSIsContainer) {
    $root = $item.FullName.TrimEnd('\', '/')
    $files = @(Get-ChildItem -LiteralPath $root -File -Recurse:(-not $NoRecurse) -ErrorAction SilentlyContinue |
        Where-Object { $_.Extension -match '^\.(jpe?g|png)$' })
} else {
    $root = $item.DirectoryName.TrimEnd('\', '/')
    $files = @($item)
}
if ($OutDir) {
    # Made absolute against PowerShell's folder (.NET would use the process's folder instead).
    $OutDir = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutDir.Trim().Trim('"')).TrimEnd('\', '/')
    if ($OutDir -eq $root) {
        Write-Host '-OutDir is the same folder as -Path. Leave -OutDir out to resize in place.' -ForegroundColor Red
        exit 2
    }
}

if ($Check) { $mode = 'Checking' } elseif ($OutDir) { $mode = "Resizing into $OutDir" } else { $mode = 'Resizing in place' }
Write-Host "$mode : $($files.Count) JPEG/PNG file(s) in $root, longest side $MaxSize px"

$over = 0
$resized = 0
$notSmaller = 0
$before = 0L
$after = 0L
$failed = @()
foreach ($f in $files) {
    $rel = $f.FullName.Substring($root.Length).TrimStart('\', '/')
    $isPng = $f.Extension -ieq '.png'
    $pic = $null
    try {
        $bytes = [IO.File]::ReadAllBytes($f.FullName)   # read whole and closed: nothing holds the file open
        $pic = Open-Picture $bytes
        $size = Get-UprightSize $pic.Image
        if ([Math]::Max($size[0], $size[1]) -le $MaxSize) { continue }
        $over++
        if ($Check) {
            Write-Host ("  over {0} px: {1} ({2} x {3}, {4})" -f $MaxSize, $rel, $size[0], $size[1], (Format-MB $bytes.Length)) -ForegroundColor Yellow
            continue
        }
        $new = Convert-Picture $pic.Image $isPng
        $pic.Image.Dispose(); $pic.Stream.Dispose(); $pic = $null

        if ($new.Length -ge $bytes.Length) {
            $notSmaller++
            Write-Host "  not smaller, left as it was: $rel" -ForegroundColor DarkYellow
            continue
        }
        if ($OutDir) {
            $target = Join-Path $OutDir $rel
            $dir = Split-Path -Parent $target
            if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
        } else {
            $target = $f.FullName
        }
        [IO.File]::WriteAllBytes($target, $new)
        $resized++
        $before += $bytes.Length
        $after += $new.Length
        Write-Host ("  {0}: {1} -> {2}" -f $rel, (Format-MB $bytes.Length), (Format-MB $new.Length))
    } catch {
        $failed += "$rel ($($_.Exception.Message))"
    } finally {
        if ($pic) { $pic.Image.Dispose(); $pic.Stream.Dispose() }
    }
}

Write-Host ''
if ($failed.Count -gt 0) {
    Write-Host "$($failed.Count) picture(s) failed and were left as they were:" -ForegroundColor Red
    foreach ($line in $failed) { Write-Host "  $line" -ForegroundColor Red }
}
if ($Check) {
    if ($over -gt 0) {
        Write-Host "$over picture(s) are over $MaxSize px. Run again without -Check to resize them." -ForegroundColor Yellow
        exit 1
    }
    Write-Host "No picture is over $MaxSize px." -ForegroundColor Green
} else {
    Write-Host ("Resized {0} picture(s): {1} -> {2}." -f $resized, (Format-MB $before), (Format-MB $after)) -ForegroundColor Green
    if ($notSmaller -gt 0) { Write-Host "$notSmaller picture(s) came out bigger and were left as they were." }
}
if ($failed.Count -gt 0) { exit 3 }
exit 0
