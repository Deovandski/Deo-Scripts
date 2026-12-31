#Requires -Version 5.1
<#
.SYNOPSIS
    Builds an unsigned .msix for the Microsoft Store from a .NET project (or any folder with your app in it).

.DESCRIPTION
    For a desktop app you publish through Partner Center as an MSIX:

      1. dotnet publish (Release) your project into <OutDir>\layout, or copies a folder you built yourself
      2. Copies your logos into layout\Assets and writes layout\AppxManifest.xml from a template,
         filling in {{tokens}} such as {{IdentityName}}, {{Publisher}}, {{DisplayName}} and {{Version}}
      3. Builds resources.pri (makepri.exe) and packs the layout (makeappx.exe) into
         <OutDir>\<Name>_<version>_<arch>.msix

    The package is not signed: the Store signs it after certification, so upload it as it is.
    -Register installs the unpacked layout on this PC for testing (needs Developer Mode).

    The Store identity (Partner Center > your app > Product identity) is never written into your
    repository. It's read from, first match wins:
      - environment variables STORE_IDENTITY_NAME, STORE_PUBLISHER, STORE_PUBLISHER_DISPLAY_NAME and
        STORE_DISPLAY_NAME (for a build server)
      - a JSON file, packaging\store-identity.json by default (keep it out of git)
      - otherwise a local-test identity. That package works with -Register, but the Store rejects it,
        so its file name ends in _LOCALTEST.

    Settings can also come from packaging\msix-package.json in your project (same names as the
    parameters below), so a plain run with no parameters builds your app. Parameters win over the file.

    Needs the Windows 10/11 SDK (makeappx.exe, makepri.exe) and, to publish a .NET project, the .NET SDK.

.PARAMETER Root
    Your project's folder. Relative paths (in parameters and in msix-package.json) are read from here.
    Default: the current folder.

.PARAMETER Project
    The .csproj (or other project dotnet can publish) to publish into the package.

.PARAMETER PublishDir
    A folder that already holds the finished app, used instead of -Project (for apps not built with dotnet).

.PARAMETER ManifestTemplate
    The AppxManifest template with {{tokens}}. Default: packaging\AppxManifest.template.xml

.PARAMETER AssetsDir
    The folder of logo images the manifest refers to. Default: packaging\Assets

.PARAMETER IdentityFile
    The JSON file with your Store identity. Default: packaging\store-identity.json

.PARAMETER OutDir
    Where the layout and the .msix go. Default: artifacts\store

.PARAMETER Name
    The start of the .msix file name. Default: the project's file name, or the root folder's name.

.PARAMETER Version
    The app version as 1.2.3; the package gets 1.2.3.0 (the Store needs the last part to be 0).
    Default: <Version> from Directory.Build.props in the root, or from the project file.

.PARAMETER Architecture
    x64 (default), x86 or arm64. Goes into the file name and the {{Architecture}} token, and is passed
    to dotnet publish as -r win-<arch>.

.PARAMETER Language
    The default resource language for makepri. Default: en-US

.PARAMETER PublishArgs
    Extra arguments for dotnet publish, e.g. '--self-contained','true'.

.PARAMETER Register
    After building, install the unpacked layout on this PC (Developer Mode must be on).

.PARAMETER SkipPublish
    Reuse <OutDir>\layout from the last run instead of publishing again.

.PARAMETER DryRun
    Check everything (settings, identity, template, SDK tools) and say what would be built. Nothing is
    published, deleted or written.

.EXAMPLE
    .\Build-MsixStorePackage.ps1 -Root 'C:\Code\MyApp' -DryRun
    Checks the settings and the identity, and shows the version and package name. Builds nothing.

.EXAMPLE
    .\Build-MsixStorePackage.ps1 -Root 'C:\Code\MyApp' -Project 'src\MyApp\MyApp.csproj'
    Builds artifacts\store\MyApp_<version>_x64.msix to upload to Partner Center.

.EXAMPLE
    .\Build-MsixStorePackage.ps1 -Root 'C:\Code\MyApp' -Register
    Builds with the settings in packaging\msix-package.json, then installs the package on this PC.

.NOTES
    Run it:   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Build-MsixStorePackage.ps1 -Root <project folder>
    Exit code 0 = built (or -DryRun passed), 1 = something was wrong (the message says what).
    Based on tools/Build-StorePackage.ps1 in github.com/Deovandski/Deo-s-Framework16-LED-Matrix-Manager.
#>
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [string]$Root = (Get-Location).Path,
    [string]$Project,
    [string]$PublishDir,
    [string]$ManifestTemplate,
    [string]$AssetsDir,
    [string]$IdentityFile,
    [string]$OutDir,
    [string]$Name,
    [string]$Version,
    [string]$Architecture,
    [string]$Language,
    [string[]]$PublishArgs,
    [switch]$Register,
    [switch]$SkipPublish,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'

function Fail([string]$message) {
    Write-Host ''
    Write-Host "ERROR: $message" -ForegroundColor Red
    exit 1
}

if (-not (Test-Path -LiteralPath $Root -PathType Container)) { Fail "Project folder not found: $Root" }
$Root = (Resolve-Path -LiteralPath $Root).Path

# --- Settings file: packaging\msix-package.json (parameters given on the command line win) ---
$settingNames = 'Project', 'PublishDir', 'ManifestTemplate', 'AssetsDir', 'IdentityFile', 'OutDir',
                'Name', 'Version', 'Architecture', 'Language', 'PublishArgs'
$settingsFile = Join-Path $Root 'packaging\msix-package.json'
if (Test-Path -LiteralPath $settingsFile) {
    try { $settings = Get-Content -LiteralPath $settingsFile -Raw -Encoding UTF8 | ConvertFrom-Json }
    catch { Fail "packaging\msix-package.json isn't valid JSON: $($_.Exception.Message)" }
    foreach ($property in $settings.PSObject.Properties) {
        if ($settingNames -notcontains $property.Name) {
            Fail "Unknown setting '$($property.Name)' in packaging\msix-package.json. Known: $($settingNames -join ', ')"
        }
        if (-not $PSBoundParameters.ContainsKey($property.Name)) {
            Set-Variable -Name $property.Name -Value $property.Value
        }
    }
    Write-Host "Settings from packaging\msix-package.json"
}

# --- Defaults (relative to the root) ---
if (-not $ManifestTemplate) { $ManifestTemplate = 'packaging\AppxManifest.template.xml' }
if (-not $AssetsDir) { $AssetsDir = 'packaging\Assets' }
if (-not $IdentityFile) { $IdentityFile = 'packaging\store-identity.json' }
if (-not $OutDir) { $OutDir = 'artifacts\store' }
if (-not $Architecture) { $Architecture = 'x64' }
if (-not $Language) { $Language = 'en-US' }
if ($Architecture -notin 'x64', 'x86', 'arm64') { Fail "Architecture must be x64, x86 or arm64, not '$Architecture'." }

function Resolve-FromRoot([string]$path) {
    if (-not $path) { return $null }
    if ([System.IO.Path]::IsPathRooted($path)) { return $path }
    return Join-Path $Root $path
}

$Project = Resolve-FromRoot $Project
$PublishDir = Resolve-FromRoot $PublishDir
$ManifestTemplate = Resolve-FromRoot $ManifestTemplate
$AssetsDir = Resolve-FromRoot $AssetsDir
$IdentityFile = Resolve-FromRoot $IdentityFile
$OutDir = Resolve-FromRoot $OutDir
$layout = Join-Path $OutDir 'layout'

if ($Project -and $PublishDir) { Fail 'Give -Project or -PublishDir, not both.' }
if (-not $Project -and -not $PublishDir -and -not $SkipPublish) {
    Fail 'Nothing to package: give -Project (a .csproj to publish) or -PublishDir (a folder with the built app), or set one in packaging\msix-package.json.'
}
if ($Project -and -not (Test-Path -LiteralPath $Project -PathType Leaf)) { Fail "Project not found: $Project" }
if ($PublishDir -and -not (Test-Path -LiteralPath $PublishDir -PathType Container)) { Fail "Folder not found: $PublishDir" }
if (-not (Test-Path -LiteralPath $ManifestTemplate -PathType Leaf)) {
    Fail "Manifest template not found: $ManifestTemplate. Start from AppxManifest.template.example.xml next to this script."
}

if (-not $Name) {
    if ($Project) { $Name = [System.IO.Path]::GetFileNameWithoutExtension($Project) }
    else { $Name = Split-Path -Leaf $Root }
}

# --- Version: 1.2.3 -> 1.2.3.0 ---
function Read-XmlVersion([string]$file) {
    if (-not $file -or -not (Test-Path -LiteralPath $file -PathType Leaf)) { return $null }
    try { $xml = [xml](Get-Content -LiteralPath $file -Raw -Encoding UTF8) } catch { return $null }
    foreach ($node in $xml.SelectNodes("//*[local-name()='Version']")) {
        if ($node.InnerText.Trim()) { return $node.InnerText.Trim() }
    }
    return $null
}

if (-not $Version) { $Version = Read-XmlVersion (Join-Path $Root 'Directory.Build.props') }
if (-not $Version) { $Version = Read-XmlVersion $Project }
if (-not $Version) { Fail 'No version found. Pass -Version 1.2.3, or set <Version> in Directory.Build.props or the project file.' }
if ($Version -notmatch '^(\d+)\.(\d+)\.(\d+)') { Fail "Version '$Version' doesn't look like 1.2.3" }
$msixVersion = '{0}.{1}.{2}.0' -f $Matches[1], $Matches[2], $Matches[3]

# --- Store identity (never committed) ---
$storeIdentity = $true
if ($env:STORE_IDENTITY_NAME) {
    $identity = [pscustomobject]@{
        IdentityName         = $env:STORE_IDENTITY_NAME
        Publisher            = $env:STORE_PUBLISHER
        PublisherDisplayName = $env:STORE_PUBLISHER_DISPLAY_NAME
        DisplayName          = $env:STORE_DISPLAY_NAME
    }
    $source = 'environment variables'
}
elseif (Test-Path -LiteralPath $IdentityFile -PathType Leaf) {
    try { $identity = Get-Content -LiteralPath $IdentityFile -Raw -Encoding UTF8 | ConvertFrom-Json }
    catch { Fail "$IdentityFile isn't valid JSON: $($_.Exception.Message)" }
    $source = $IdentityFile
}
else {
    # A file that's nearly right is usually a hidden extra extension (store-identity.json.json or .json.txt).
    $folder = Split-Path -Parent $IdentityFile
    $stem = [System.IO.Path]::GetFileNameWithoutExtension($IdentityFile)
    $nearMisses = @(Get-ChildItem -LiteralPath $folder -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -like "$stem*" -and $_.Name -notlike '*example*' })
    if ($nearMisses.Count -gt 0) {
        $found = ($nearMisses | ForEach-Object { $_.Name }) -join ', '
        $wanted = Split-Path -Leaf $IdentityFile
        Fail "Found $found but not $wanted. Windows hides known extensions, so the real name may have an extra one. Rename it to $wanted."
    }

    $storeIdentity = $false
    $identity = [pscustomobject]@{
        IdentityName         = "$Name.LocalTest"
        Publisher            = "CN=$Name-LocalTest"
        PublisherDisplayName = 'Local test build'
        DisplayName          = "$Name (local test)"
    }
    $source = 'a local-test identity (the Store will reject this package)'
    Write-Warning "No Store identity found ($IdentityFile): building with a local-test identity."
}

foreach ($field in 'IdentityName', 'Publisher', 'PublisherDisplayName', 'DisplayName') {
    if (-not $identity.PSObject.Properties[$field] -or -not $identity.$field) {
        $hint = ''
        if ($field -eq 'DisplayName') { $hint = ' Use the app name you reserved in Partner Center, exactly.' }
        Fail "The Store identity from $source has no '$field'.$hint"
    }
}

$suffix = ''
if (-not $storeIdentity) { $suffix = '_LOCALTEST' }
$msix = Join-Path $OutDir ("{0}_{1}_{2}{3}.msix" -f $Name, $msixVersion, $Architecture, $suffix)

# --- Fill in the manifest ---
# Every field of the identity becomes a {{token}}, plus Version, Architecture and Name.
$values = @{}
foreach ($property in $identity.PSObject.Properties) { $values[$property.Name] = [string]$property.Value }
$values['Version'] = $msixVersion
$values['Architecture'] = $Architecture
if (-not $values.ContainsKey('Name')) { $values['Name'] = $Name }

$manifest = Get-Content -LiteralPath $ManifestTemplate -Raw -Encoding UTF8
foreach ($key in $values.Keys) {
    $manifest = $manifest.Replace("{{$key}}", [System.Security.SecurityElement]::Escape($values[$key]))
}
if ($manifest -match '\{\{(\w+)\}\}') {
    Fail "The manifest template uses {{$($Matches[1])}}, which nothing fills in. Add '$($Matches[1])' to the identity file, or take it out of the template."
}
try { $manifestXml = [xml]$manifest }
catch { Fail "The filled-in manifest isn't valid XML: $($_.Exception.Message)" }

$executables = @($manifestXml.SelectNodes('//*[@Executable]') | ForEach-Object { $_.GetAttribute('Executable') } | Sort-Object -Unique)

# --- SDK tools ---
function Find-SdkTool([string]$toolName) {
    $bin = Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10\bin'
    $tool = Get-ChildItem -LiteralPath $bin -Directory -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match '^10\.\d+\.\d+\.\d+$' } |
        Sort-Object { [version]$_.Name } -Descending |
        ForEach-Object { Join-Path $_.FullName "x64\$toolName" } |
        Where-Object { Test-Path -LiteralPath $_ } |
        Select-Object -First 1
    if (-not $tool) {
        Fail "$toolName not found. Install a Windows SDK (Visual Studio Installer > Individual components > Windows 11 SDK)."
    }
    return $tool
}

function Invoke-Tool([string]$exe, [string[]]$arguments) {
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { Fail "$(Split-Path -Leaf $exe) failed with exit code $LASTEXITCODE" }
}

$makepri = Find-SdkTool 'makepri.exe'
$makeappx = Find-SdkTool 'makeappx.exe'
if ($Project -and -not $SkipPublish -and -not (Get-Command dotnet -ErrorAction SilentlyContinue)) {
    Fail 'dotnet not found. Install the .NET SDK, or build the app yourself and pass -PublishDir.'
}

Write-Host ''
Write-Host "App:       $($identity.DisplayName)"
Write-Host "Version:   $msixVersion ($Architecture)"
Write-Host "Identity:  from $source"
if ($SkipPublish) { Write-Host "App files: reusing $layout" }
elseif ($Project) { Write-Host "App files: dotnet publish $Project" }
else { Write-Host "App files: copied from $PublishDir" }
Write-Host "Package:   $msix"

if ($DryRun) {
    Write-Host ''
    Write-Host 'Dry run: settings, identity, manifest and SDK tools are fine. Nothing was built.' -ForegroundColor Green
    exit 0
}

# --- 1. The app files ---
if (-not $SkipPublish) {
    if (Test-Path -LiteralPath $layout) { Remove-Item -LiteralPath $layout -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $layout | Out-Null
    if ($Project) {
        $arguments = @('publish', $Project, '-c', 'Release', '-o', $layout, "-p:Version=$Version", '-r', "win-$Architecture")
        if ($PublishArgs) { $arguments += $PublishArgs }
        Invoke-Tool 'dotnet' $arguments
    }
    else {
        Copy-Item -Path (Join-Path $PublishDir '*') -Destination $layout -Recurse -Force
    }
}
elseif (-not (Test-Path -LiteralPath $layout)) {
    Fail "Nothing to reuse in $layout. Run without -SkipPublish."
}

foreach ($exe in $executables) {
    if (-not (Test-Path -LiteralPath (Join-Path $layout $exe))) {
        Fail "The manifest starts '$exe', but the app files don't have it. Check the Executable names in the template."
    }
}

# --- 2. Logos and manifest ---
$layoutAssets = Join-Path $layout 'Assets'
New-Item -ItemType Directory -Force -Path $layoutAssets | Out-Null
if (Test-Path -LiteralPath $AssetsDir -PathType Container) {
    Copy-Item -Path (Join-Path $AssetsDir '*') -Destination $layoutAssets -Recurse -Force
}
else {
    Write-Warning "No logos folder ($AssetsDir). makeappx will fail if the manifest refers to images."
}

$manifestPath = Join-Path $layout 'AppxManifest.xml'
[System.IO.File]::WriteAllText($manifestPath, $manifest, (New-Object System.Text.UTF8Encoding $false))

# --- 3. Resource index: picks the right logo size per scale and target size ---
# Indexed from a small folder with just the logos and the manifest, so the app's own files stay out of it.
$priRoot = Join-Path $OutDir 'pri'
if (Test-Path -LiteralPath $priRoot) { Remove-Item -LiteralPath $priRoot -Recurse -Force }
New-Item -ItemType Directory -Force -Path (Join-Path $priRoot 'Assets') | Out-Null
if (Test-Path -LiteralPath $AssetsDir -PathType Container) {
    Copy-Item -Path (Join-Path $AssetsDir '*') -Destination (Join-Path $priRoot 'Assets') -Recurse -Force
}
Copy-Item -LiteralPath $manifestPath -Destination $priRoot
$priConfig = Join-Path $OutDir 'priconfig.xml'
Invoke-Tool $makepri @('createconfig', '/cf', $priConfig, '/dq', $Language, '/pv', '10.0.0', '/o')
Invoke-Tool $makepri @('new', '/pr', $priRoot, '/cf', $priConfig, '/mn', (Join-Path $priRoot 'AppxManifest.xml'),
    '/of', (Join-Path $layout 'resources.pri'), '/o')

# --- 4. Pack ---
Invoke-Tool $makeappx @('pack', '/d', $layout, '/p', $msix, '/o')
Write-Host ''
Write-Host "Package: $msix" -ForegroundColor Green
if (-not $storeIdentity) {
    Write-Warning 'Built with a local-test identity: fine for -Register, but don''t upload it to the Store.'
}

# --- Optional: install the unpacked layout on this PC ---
if ($Register) {
    if ($PSVersionTable.PSEdition -eq 'Core') {
        Import-Module Appx -UseWindowsPowerShell -WarningAction SilentlyContinue
    }
    Get-AppxPackage -Name $identity.IdentityName | Remove-AppxPackage
    Add-AppxPackage -Register $manifestPath
    Write-Host 'Installed for testing. Find it in Start; remove it in Settings > Apps.'
}

exit 0
