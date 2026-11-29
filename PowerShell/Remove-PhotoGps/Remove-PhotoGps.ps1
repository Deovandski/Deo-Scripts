#Requires -Version 5.1
<#
.SYNOPSIS
    Removes the location (GPS coordinates) from JPEG photos, in place, without re-encoding them.

.DESCRIPTION
    Phones save where every photo was taken in its EXIF data. This script finds the GPS block in each
    JPEG's EXIF and blanks it out: every GPS entry and the values it points to are zeroed, and the block's
    entry count is set to 0. Nothing else changes. The picture itself is not re-encoded (no quality loss),
    and the date taken, camera, orientation and everything else in the EXIF stay as they are.

    A photo with no GPS is left byte for byte alone. Only .jpg and .jpeg files are touched.

    -Check changes nothing: it lists the photos that still carry a location and exits with code 1 if
    there are any (useful in a build or before a commit).

    Each file is read into memory and closed before it's written back, so Windows never refuses the write
    because the file is still open.

    Ported from scripts/strip-gps.mjs in github.com/Deovandski/Deovandski (issue #373 there).

.PARAMETER Path
    A folder (searched with its subfolders) or a single .jpg file. If you leave it out, the script asks.

.PARAMETER Check
    Report only: list photos that still have GPS and exit 1 if any do. Nothing is written.

.PARAMETER NoRecurse
    Only look in the folder itself, not its subfolders.

.EXAMPLE
    .\Remove-PhotoGps.ps1 -Path 'D:\Photos\Trip' -Check
    Lists the photos that still have a location. Changes nothing.

.EXAMPLE
    .\Remove-PhotoGps.ps1 -Path 'D:\Photos\Trip'
    Removes the location from every photo in the folder and its subfolders.

.NOTES
    Run it:   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Remove-PhotoGps.ps1 -Path <folder>
    Exit codes: 0 = done (or nothing to do), 1 = -Check found photos with GPS,
                2 = the path doesn't exist, 3 = some files couldn't be written (left as they were).
#>

[CmdletBinding()]
param(
    [string] $Path,
    [switch] $Check,
    [switch] $NoRecurse
)

Set-StrictMode -Version 2

# Bytes per value for each EXIF (TIFF) field type: 1 BYTE, 2 ASCII, 3 SHORT, 4 LONG, 5 RATIONAL,
# 6 SBYTE, 7 UNDEFINED, 8 SSHORT, 9 SLONG, 10 SRATIONAL, 11 FLOAT, 12 DOUBLE.
$TypeSizes = @{ 1 = 1; 2 = 1; 3 = 2; 4 = 4; 5 = 8; 6 = 1; 7 = 1; 8 = 2; 9 = 4; 10 = 8; 11 = 4; 12 = 8 }

function Get-U16([byte[]]$B, [long]$O, [bool]$LittleEndian) {
    if ($LittleEndian) { return [long]$B[$O] -bor ([long]$B[$O + 1] -shl 8) }
    return ([long]$B[$O] -shl 8) -bor [long]$B[$O + 1]
}
function Get-U32([byte[]]$B, [long]$O, [bool]$LittleEndian) {
    if ($LittleEndian) {
        return [long]$B[$O] -bor ([long]$B[$O + 1] -shl 8) -bor ([long]$B[$O + 2] -shl 16) -bor ([long]$B[$O + 3] -shl 24)
    }
    return ([long]$B[$O] -shl 24) -bor ([long]$B[$O + 1] -shl 16) -bor ([long]$B[$O + 2] -shl 8) -bor [long]$B[$O + 3]
}

# Blanks the GPS block of one EXIF (TIFF) structure that starts at $Start and is $Length bytes long,
# in place. Returns $true if it held GPS entries.
function Remove-TiffGps([byte[]]$B, [long]$Start, [long]$Length) {
    if ($Length -lt 8) { return $false }
    $le = ($B[$Start] -eq 0x49 -and $B[$Start + 1] -eq 0x49)   # 'II' = little endian, 'MM' = big endian
    $ifd0 = Get-U32 $B ($Start + 4) $le
    if ($ifd0 + 2 -gt $Length) { return $false }
    $gps = 0
    $entries = Get-U16 $B ($Start + $ifd0) $le
    for ($i = 0; $i -lt $entries; $i++) {
        $e = $ifd0 + 2 + $i * 12
        if ($e + 12 -gt $Length) { break }
        if ((Get-U16 $B ($Start + $e) $le) -eq 0x8825) { $gps = Get-U32 $B ($Start + $e + 8) $le }   # GPSInfo pointer
    }
    if ($gps -eq 0 -or $gps + 2 -gt $Length) { return $false }
    $count = Get-U16 $B ($Start + $gps) $le
    if ($count -eq 0) { return $false }
    for ($i = 0; $i -lt $count; $i++) {
        $e = $gps + 2 + $i * 12
        if ($e + 12 -gt $Length) { break }
        $type = Get-U16 $B ($Start + $e + 2) $le
        $size = 1
        if ($TypeSizes.ContainsKey([int]$type)) { $size = $TypeSizes[[int]$type] }
        $bytes = $size * (Get-U32 $B ($Start + $e + 4) $le)
        if ($bytes -gt 4) {
            # Values longer than 4 bytes live elsewhere; the entry holds their offset.
            $at = Get-U32 $B ($Start + $e + 8) $le
            if ($at + $bytes -le $Length) { [Array]::Clear($B, [int]($Start + $at), [int]$bytes) }
        }
        [Array]::Clear($B, [int]($Start + $e), 12)
    }
    $B[$Start + $gps] = 0
    $B[$Start + $gps + 1] = 0
    return $true
}

# Walks a JPEG's segments and blanks the GPS in its EXIF. Returns $true if anything changed.
function Remove-JpegGps([byte[]]$B) {
    if ($B.Length -lt 4 -or $B[0] -ne 0xFF -or $B[1] -ne 0xD8) { return $false }   # not a JPEG
    $i = 2
    $changed = $false
    while ($i + 4 -le $B.Length -and $B[$i] -eq 0xFF) {
        $marker = $B[$i + 1]
        if ($marker -eq 0xDA -or $marker -eq 0xD9) { break }   # the picture data starts: no metadata after it
        $len = ([long]$B[$i + 2] -shl 8) -bor [long]$B[$i + 3]
        if ($marker -eq 0xE1 -and $i + 10 -le $B.Length -and [Text.Encoding]::ASCII.GetString($B, $i + 4, 6) -eq "Exif`0`0") {
            $start = $i + 10
            $end = [Math]::Min($i + 2 + $len, $B.Length)
            if (Remove-TiffGps $B $start ($end - $start)) { $changed = $true }
        }
        $i += 2 + $len
    }
    return $changed
}

# ------------------------------------------------------------------------------------------------- main
if (-not $Path) { $Path = Read-Host 'Folder (or .jpg file) to remove the location from' }
$Path = $Path.Trim().Trim('"')
if (-not (Test-Path -LiteralPath $Path)) {
    Write-Host "Not found: $Path" -ForegroundColor Red
    exit 2
}

$item = Get-Item -LiteralPath $Path
if ($item.PSIsContainer) {
    $files = @(Get-ChildItem -LiteralPath $Path -File -Recurse:(-not $NoRecurse) -ErrorAction SilentlyContinue |
        Where-Object { $_.Extension -match '^\.jpe?g$' })
} else {
    $files = @($item)
}
Write-Host "Checking $($files.Count) JPEG file(s) in $Path"

$found = 0
$failed = @()
foreach ($f in $files) {
    try {
        $bytes = [IO.File]::ReadAllBytes($f.FullName)   # read whole and closed, so the write below can't hit a lock
    } catch {
        $failed += "$($f.FullName) (couldn't read: $($_.Exception.Message))"
        continue
    }
    if (-not (Remove-JpegGps $bytes)) { continue }
    $found++
    if ($Check) {
        Write-Host "  has a location (GPS): $($f.FullName)" -ForegroundColor Yellow
        continue
    }
    try {
        [IO.File]::WriteAllBytes($f.FullName, $bytes)
        Write-Host "  location removed: $($f.FullName)"
    } catch {
        $found--
        $failed += "$($f.FullName) (couldn't write: $($_.Exception.Message))"
    }
}

Write-Host ''
if ($failed.Count -gt 0) {
    Write-Host "$($failed.Count) file(s) were left as they were:" -ForegroundColor Red
    foreach ($line in $failed) { Write-Host "  $line" -ForegroundColor Red }
}
if ($Check) {
    if ($found -gt 0) {
        Write-Host "$found photo(s) still carry a location. Run again without -Check to remove it." -ForegroundColor Yellow
        exit 1
    }
    Write-Host 'No photo has a location.' -ForegroundColor Green
} else {
    Write-Host "Removed the location from $found photo(s)." -ForegroundColor Green
}
if ($failed.Count -gt 0) { exit 3 }
exit 0
