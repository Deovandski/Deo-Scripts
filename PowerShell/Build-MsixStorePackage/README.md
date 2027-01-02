# Build-MsixStorePackage

Builds the `.msix` package you upload to the Microsoft Store for a Windows desktop app. It publishes your .NET project (or takes a folder with an app you built another way), adds your logos, writes the package manifest from a template, and packs everything with Microsoft's `makepri` and `makeappx` tools. Your Store identity (the values from Partner Center) is read from a file or environment variables at build time, so it never has to be committed. A `-DryRun` mode checks everything without building, and `-Register` installs the result on your PC to try it.

> [!IMPORTANT]
> **Nothing to change in the script itself**, but your project needs three things first (see [Setup](#setup-once-per-app)):
> - a manifest template in `packaging\AppxManifest.template.xml`, copied from [`AppxManifest.template.example.xml`](AppxManifest.template.example.xml). Change the parts marked `CHANGE THIS`, above all the `.exe` name.
> - your logos in `packaging\Assets`
> - your Store identity in `packaging\store-identity.json`, copied from [`store-identity.example.json`](store-identity.example.json), **with git ignoring it**
>
> `DisplayName` must be the exact app name you reserved in Partner Center, or the upload is rejected.

## What it does

1. **App files:** runs `dotnet publish <project> -c Release -r win-<arch> -p:Version=<version>` into `artifacts\store\layout`, or copies the folder you give with `-PublishDir`. The layout folder is deleted and rebuilt each time.
2. **Manifest:** fills the template's `{{tokens}}` and writes `layout\AppxManifest.xml`. The script stops if a token is left unfilled, if the result isn't valid XML, or if an `.exe` the manifest names isn't in the app files.
3. **Logos:** copies `packaging\Assets` into `layout\Assets`, and builds `resources.pri` from just the logos and the manifest, so Windows picks the right size for each scale.
4. **Pack:** `makeappx pack` writes `artifacts\store\<Name>_<version>_<arch>.msix`.

It doesn't sign the package: the Store signs it after certification. It only writes inside the output folder (`artifacts\store` by default), and with `-Register` it installs the app for your Windows account.

**Store identity**, first match wins:

| Source | When it's used |
|---|---|
| Environment variables `STORE_IDENTITY_NAME`, `STORE_PUBLISHER`, `STORE_PUBLISHER_DISPLAY_NAME`, `STORE_DISPLAY_NAME` | A build server, with the values kept as secrets |
| `packaging\store-identity.json` (or `-IdentityFile`) | Your own PC |
| A local-test identity | Neither of the above. The package works with `-Register`, but the Store rejects it, so its file name ends in `_LOCALTEST` |

If the identity file is missing but a file with nearly the same name is there (like `store-identity.json.json`, which happens when Windows hides an extra extension), the script stops and tells you to rename it.

## Requirements

- Windows 10 or 11, Windows PowerShell 5.1 (built in) or PowerShell 7
- The **Windows SDK**, for `makeappx.exe` and `makepri.exe`: Visual Studio Installer > Modify > Individual components > Windows 11 SDK
- The **.NET SDK**, to publish a .NET project (not needed with `-PublishDir`)
- No admin rights. `-Register` needs **Developer Mode** on (Settings > System > For developers).

## Files

| File | What it is |
|---|---|
| [`Build-MsixStorePackage.ps1`](Build-MsixStorePackage.ps1) | The script |
| [`Build-MsixStorePackage_Runner.cmd`](Build-MsixStorePackage_Runner.cmd) | Double-click launcher. You can also drag your project folder onto it. |
| [`AppxManifest.template.example.xml`](AppxManifest.template.example.xml) | Manifest template for a desktop app, with an optional start-at-sign-in task. Copy it into your project. |
| [`store-identity.example.json`](store-identity.example.json) | The shape of the identity file. Copy it into your project and fill it in. |
| [`msix-package.example.json`](msix-package.example.json) | Optional settings file, so a plain run builds your app without parameters |

## Setup (once per app)

In your app's repository:

1. **Manifest template:** copy `AppxManifest.template.example.xml` to `packaging\AppxManifest.template.xml`. Set the `Executable` to your app's `.exe` and write the description. Keep the `{{...}}` tokens; the script fills them in.
2. **Logos:** put them in `packaging\Assets`, with the names the template uses (`StoreLogo`, `Square150x150Logo`, `Square44x44Logo`, `Wide310x150Logo`). Add scale and size variants such as `Square44x44Logo.scale-200.png` or `Square44x44Logo.targetsize-48.png` as you like; `makepri` indexes them.
3. **Store identity:** in Partner Center, open your app > **Product identity**. Copy `store-identity.example.json` to `packaging\store-identity.json` and fill in `IdentityName` (Package/Identity/Name), `Publisher` (Package/Identity/Publisher), `PublisherDisplayName` and `DisplayName` (the name you reserved).
4. **Keep the identity out of git** by adding these lines to your `.gitignore`. The pattern also catches misnamed copies:

   ```gitignore
   packaging/store-identity*.json
   !packaging/store-identity.example.json
   artifacts/
   ```

5. **Optional settings:** copy `msix-package.example.json` to `packaging\msix-package.json` and set your project path. Then a run with only the project folder builds the app.

## How to run it

### Option A: double-click the runner (easiest)

Drag your project folder onto **`Build-MsixStorePackage_Runner.cmd`**, or double-click it and paste the folder when it asks. That uses the settings in `packaging\msix-package.json`. To pass parameters, run it from a command prompt:

```bat
Build-MsixStorePackage_Runner.cmd "C:\Code\MyApp" -DryRun
Build-MsixStorePackage_Runner.cmd "C:\Code\MyApp" -Project src\MyApp\MyApp.csproj
```

Don't use the runner on a build server or in a scheduled task: it waits for a key press at the end. Run the `.ps1` there.

### Option B: run it from PowerShell

```powershell
Unblock-File .\Build-MsixStorePackage.ps1
# Safe: checks the settings, identity, manifest and SDK tools, and shows the package name. Builds nothing.
powershell -ExecutionPolicy Bypass -File .\Build-MsixStorePackage.ps1 -Root 'C:\Code\MyApp' -Project 'src\MyApp\MyApp.csproj' -DryRun
# Builds the .msix to upload
powershell -ExecutionPolicy Bypass -File .\Build-MsixStorePackage.ps1 -Root 'C:\Code\MyApp' -Project 'src\MyApp\MyApp.csproj'
# Builds and installs it on this PC to try (Developer Mode)
powershell -ExecutionPolicy Bypass -File .\Build-MsixStorePackage.ps1 -Root 'C:\Code\MyApp' -Project 'src\MyApp\MyApp.csproj' -Register
```

### Parameters

All paths can be relative to `-Root`. Every parameter except `-Root`, `-Register`, `-SkipPublish` and `-DryRun` can also be set in `packaging\msix-package.json`; the command line wins.

| Parameter | What it does |
|---|---|
| `-Root <folder>` | Your project's folder (the first argument, so it can be given without the name). Default: the current folder. |
| `-Project <.csproj>` | The project to publish |
| `-PublishDir <folder>` | A folder with your built app, used instead of `-Project` |
| `-ManifestTemplate <file>` | Default `packaging\AppxManifest.template.xml` |
| `-AssetsDir <folder>` | Default `packaging\Assets` |
| `-IdentityFile <file>` | Default `packaging\store-identity.json` |
| `-OutDir <folder>` | Default `artifacts\store` |
| `-Name <text>` | Start of the `.msix` file name. Default: the project's name, or the root folder's name |
| `-Version <1.2.3>` | Default: `<Version>` from `Directory.Build.props` in the root, or from the project. The package gets `1.2.3.0`. |
| `-Architecture x64\|x86\|arm64` | Default `x64` |
| `-Language <tag>` | Default resource language for `makepri`. Default `en-US` |
| `-PublishArgs <args>` | Extra `dotnet publish` arguments, e.g. `'--self-contained','true'` |
| `-Register` | Install the unpacked package on this PC after building |
| `-SkipPublish` | Reuse `artifacts\store\layout` from the last run (quicker when only the manifest or logos changed) |
| `-DryRun` | Check everything and show what would be built. Nothing is written or deleted. |

## Reading the results

Before building, the script prints the app name, the package version, where the identity came from and the package path. Check the **Identity** line before you upload: if it says `a local-test identity`, the Store will reject the package.

| Output | Where |
|---|---|
| The package to upload | `artifacts\store\<Name>_<version>_<arch>.msix` |
| The unpacked app, manifest and `resources.pri` | `artifacts\store\layout` |
| Working files for the resource index | `artifacts\store\pri`, `artifacts\store\priconfig.xml` |

| Exit code | Meaning |
|---|---|
| `0` | Package built, or `-DryRun` found nothing wrong |
| `1` | Something was wrong. The red `ERROR:` line says what, e.g. a missing file, a field missing from the identity, an unfilled token, or a failed `dotnet`/`makeappx` step. |

Common Partner Center rejections, and what to change:

| Partner Center says | Fix |
|---|---|
| The display name isn't reserved | `DisplayName` in the identity must match the reserved app name exactly |
| The package "specifies a headless app" | An `Application` has `AppListEntry="none"`. Remove it: every entry must show in Start. |
| Version must be higher | Raise `<Version>` (or `-Version`) above the last uploaded package |
| `runFullTrust` needs approval | Expected for desktop apps: explain why in Submission options > Restricted capabilities |

## How to modify it

- **Default paths:** the `# --- Defaults` block near the top of the script.
- **New `{{tokens}}`:** add a field to the identity JSON (or to the `$values` table in the `# --- Fill in the manifest` block); every field becomes a token of the same name.
- **Publishing:** the `dotnet publish` arguments are in the `# --- 1. The app files` block. Use `-PublishArgs` rather than editing them for one app.
- **SDK lookup:** `Find-SdkTool` takes the newest `Windows Kits\10\bin\10.*\x64` folder that has the tool.
- Keep the script **ASCII-only** and Windows PowerShell 5.1 compatible (see [CLAUDE.md](../../CLAUDE.md)).

Based on `tools/Build-StorePackage.ps1` in [Deo's Framework 16 LED Matrix Manager](https://github.com/Deovandski/Deo-s-Framework16-LED-Matrix-Manager), which builds that app's Store package. It runs in Windows PowerShell 5.1 in [the repository's checks](../../.github/checks/) at every change, on made-up app files with `-PublishDir`. Publishing a .NET project (`-Project`), `-Register` and an upload to the Store aren't part of that, but Deovandski has done all three for real. Try `-DryRun` first.
