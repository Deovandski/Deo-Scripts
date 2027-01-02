# Deo-Scripts

[![Group](https://raw.githubusercontent.com/Deovandski/Deo-Scripts/badges/group.svg)](https://github.com/Deovandski/Repo-Badges#who-uses-it) [![Tests](https://raw.githubusercontent.com/Deovandski/Deo-Scripts/badges/tests.svg)](https://github.com/Deovandski/Deo-Scripts/actions/workflows/checks.yml) [![Python coverage](https://raw.githubusercontent.com/Deovandski/Deo-Scripts/badges/coverage.svg)](https://github.com/Deovandski/Deo-Scripts/actions/workflows/checks.yml)

![Pixel-art emperor on a throne in a palace hall, surrounded by glowing PowerShell code scrolls](assets/deo-scripts-banner.jpg)

Random Collection of my Powershell, Batch, and other language scripts made available to the AI Overlords to chew

Each script lives in its own folder, grouped by language, with a README that explains what it does, how to use it and how to modify it. Read a script's README before running it: some have defaults tied to my own setup (like my home server) that you'll need to change.

**Want the full template instead of single scripts?** The [Deovandski repo template](https://github.com/Deovandski/Deovandski-repo-template) is the starting point for my websites: an Astro site in 15 languages with the website scripts here (New-LlmsTxt, Add-WebAppInstall, Remove-UnusedBuildImages, Measure-PageWeight) already built in, plus a Settings menu, an installable app that works offline, a photo viewer, and CI that builds and deploys to GitHub Pages. Press **Use this template** there to start a new repo with all of it.

## Scripts

### PowerShell

| Script | What it does |
|---|---|
| [Backup-GitHubRepos](PowerShell/Backup-GitHubRepos/) | Backs up all of a GitHub user's public repos as plain files (latest commit, no history), with submodule and LFS support and resume. Includes a double-click runner. **Change the GitHub user first.** |
| [Backup-PC](PowerShell/Backup-PC/) | Backs up a Windows PC's personal files and app settings to a NAS, skipping source code, installed software and Windows files. Includes a double-click runner. **Change the destination path first.** |
| [Build-MsixStorePackage](PowerShell/Build-MsixStorePackage/) | Builds the `.msix` to upload to the Microsoft Store for a Windows desktop app: publishes the .NET project, fills the manifest from a template, adds the logos and packs it, with the Store identity kept out of git. Includes a double-click runner and a `-DryRun` check. **Set up the manifest template, logos and identity file in your project first.** |
| [Download-BloggerImages](PowerShell/Download-BloggerImages/) | Downloads every image from a Blogger (blogspot) blog's posts and pages at full size, one folder per post, with a manifest. Includes a double-click runner. **Change the blog address first.** |
| [Remove-GitHistoryFiles](PowerShell/Remove-GitHistoryFiles/) | Removes old picture versions, pictures with GPS and other files you name from a git repo's history, then force-pushes it, step by step with a report first. Includes a double-click runner. **Rewrites history: read the README and start with `-ReportOnly`.** |
| [Remove-PhotoGps](PowerShell/Remove-PhotoGps/) | Removes the location (GPS) from JPEG photos in place, without re-encoding them, with a check-only mode. Includes a double-click runner. |
| [Resize-Photos](PowerShell/Resize-Photos/) | Shrinks JPEG and PNG pictures to 2400 px (or any size) on the long side, upright, date taken kept, GPS dropped, in place or into another folder. Includes a double-click runner. **Replaces pictures in place unless you use `-OutDir`.** |

**Photos in a git repo or website:** run Resize-Photos, then Remove-PhotoGps, in your working copy; commit and push; then Remove-GitHistoryFiles takes the full-size and GPS versions out of the history too. For PNG, HEIC, WebP and other formats, use the [Python Remove-PhotoGps](Python/Remove-PhotoGps/), which can also check every pull request.

### Python

| Script | What it does |
|---|---|
| [Add-WebAppInstall](Python/Add-WebAppInstall/) | Makes a built static site an installable web app: manifest, icons from one logo, home-screen shortcuts and a service worker that keeps opened pages readable offline while always showing the latest deploy. `--inject` adds the `<head>` lines to every page. Needs Pillow for the icons. **Change the example config first.** |
| [Build-SiteTranslations](Python/Build-SiteTranslations/) | Publishes a built static site in more languages from translation files kept in the repo: hands out only new or changed text to translate, keeps links in the language, handles right-to-left languages, and tells search engines which languages are ready. It doesn't translate by itself. **Change the example config first.** |
| [Capture-GodotScreens](Python/Capture-GodotScreens/) | Screenshots of a Godot 4 game from your working copy or from any old commit (checked out in a temporary worktree), with an optional banner like PRE-PRODUCTION. Comes with a capture-script template. **Write your capture script first (copy `capture_template.gd`).** |
| [Convert-HeicPhotos](Python/Convert-HeicPhotos/) | Finds iPhone HEIC photos in a folder by their bytes (even ones named `.jpg`) and converts them to real JPEGs, keeping the date taken, with a dry run. Needs Pillow and pillow-heif. **Keeps GPS: run Remove-PhotoGps after it for public photos.** |
| [Find-OutboundContacts](Python/Find-OutboundContacts/) | Lists every place a website (and a Godot game) loads from, sends requests to or links to another site, by reading the source. With a rule file and `--check`, CI fails when a new outside contact isn't agreed and named in the privacy policy. **Change the example rule file first.** |
| [Get-BuildVersion](Python/Get-BuildVersion/) | Version numbers without bump commits: MAJOR.MINOR by hand in a file (Godot, .csproj, pyproject or a VERSION file), PATCH counted from the merges since it last changed, plus a store version code and a stamp for the build. **Needs the full git history in CI (`fetch-depth: 0`).** |
| [Get-DateWeather](Python/Get-DateWeather/) | The weather of any place on any day, worked out from the date alone, so every game and website agrees and nothing is saved. In Python, JavaScript and Godot, with 400 worked examples to test a copy in any language. **Write your own rules file first (copy the example island).** |
| [Get-GitHistoryStats](Python/Get-GitHistoryStats/) | Numbers for each version of a repo between two commits: dates, commits, merged PRs, issues opened and closed, lines of code, file counts, and list sizes in JSON data files. Prints them or saves them into a versions file. **Change the example versions file first.** |
| [Get-GodotVerified](Python/Get-GodotVerified/) | Downloads the Godot editor and export templates and installs them only when their SHA-512 matches a checksum file kept in your repo, on a build server or your own machine. `--pin` writes the file for another version. **Pinned to Godot 4.7.2: pin your version first.** |
| [Import-LinkedInPosts](Python/Import-LinkedInPosts/) | Takes the posts out of a LinkedIn data export, lets you tick the ones to show in a private list, and writes only those to a JSON file (and a piece of HTML) for your website. Reads nothing else in the export and sends nothing. **Ask LinkedIn for the larger data archive first.** |
| [Import-RepoData](Python/Import-RepoData/) | Gathers data from other repositories into one folder at build time, only the files and fields the build reads, never committed, with an index of the commits it came from. **Change the example config first.** |
| [Measure-PageWeight](Python/Measure-PageWeight/) | What each page of a built website costs at load (HTML, blocking CSS, JavaScript, eager images, gzipped), checked against a budget file, with a Markdown table for a CI run's summary. **Change the example budget first.** |
| [New-DataverseSolution](Python/New-DataverseSolution/) | Builds an unmanaged Dataverse solution zip of tables, columns, choices, environment variables, views, forms, a model-driven app, security roles, plug-in assemblies, custom APIs, cloud flows and connection references from one JSON file, laid out as Dataverse exports it, plus starting rows as a data package or CSV files. `--dry-run` checks the file first. **Copy the example JSON and set your publisher first.** |
| [New-GodotPot](Python/New-GodotPot/) | Writes a gettext `.pot` of every `tr()` string in a Godot 4 game's scripts and the JSON fields you name, sorted so branches rarely conflict, with a CI check. **Name your JSON fields with `--json` rules.** |
| [New-LlmsTxt](Python/New-LlmsTxt/) | Writes `llms.txt`, a Markdown copy of every page, `llms-full.txt`, `sitemap.xml` and (at a domain root) `robots.txt` into a built static site, so AI tools and search engines can read it. **Pass your site's address with `--url`.** |
| [New-MsixLogos](Python/New-MsixLogos/) | Makes every MSIX logo at every scale and size, plus the Store listing tile, from one square picture, with the names Build-MsixStorePackage expects. Needs Pillow. |
| [Pin-GitHubActions](Python/Pin-GitHubActions/) | Pins the GitHub Actions in a repo's workflows to exact commits, with the release in a comment, finds newer releases later, and has a no-network check for CI. Reports only unless you pass `--write`. |
| [Remove-PhotoGps](Python/Remove-PhotoGps/) | Removes the location (GPS) from JPEG, PNG, WebP, HEIC, AVIF, TIFF and more, in EXIF and XMP, in place, without re-encoding. `--git --check` keeps photos with a location out of a repository. **Changes pictures in place: start with `--check`.** |
| [Remove-UnusedBuildImages](Python/Remove-UnusedBuildImages/) | Deletes pictures from a built site's assets folder (Astro's `_astro` by default) that no page, script or stylesheet uses, such as the full-size originals that push a site past GitHub Pages' 1 GB limit. **Run it on the build output only; start with `--dry-run`.** |
| [Sync-RepoData](Python/Sync-RepoData/) | Copies chosen files from one repository into another, checks that they are whole, and keeps one pull request open for each set that changed. `--check` notices a copy edited by hand. Comes with a daily GitHub Actions workflow. **Change the example config first.** |
| [Test-FactSheet](Python/Test-FactSheet/) | Checks what a game made against a written list of facts and limits, so a place that changes stays the same place in every game and engine. Eleven kinds of limits, with a good example and a broken one for each. **Write your own fact sheet first (copy the example).** |
| [Test-GodotProject](Python/Test-GodotProject/) | Runs a Godot 4 project's own headless tests side by side, each with its own saves, on a clock that doesn't wait, and splits them over several build machines. Fails a test that logs a script error even when Godot exits with 0. **For plain Godot test scripts and scenes, not GUT or gdUnit4.** |
| [Test-GodotWebDeploy](Python/Test-GodotWebDeploy/) | Rehearses a deploy of a Godot web game in headless Chrome on your own computer: after a fake new export, the next visit must run the new game, the saved copies must update and the game must still open offline. Needs Playwright and Chrome. **Run Update-GodotWebExport on the export first.** |
| [Test-IdeasLog](Python/Test-IdeasLog/) | An ideas log kept as one small file per topic, so pull requests don't collide: prints it as one log, and in CI checks every file and the links between your documents. **Pass `--columns` and `--statuses` if yours differ.** |
| [Test-PowerAppsYaml](Python/Test-PowerAppsYaml/) | Checks Power Apps canvas screens written as `.pa.yaml` before you paste them into Studio: unique control names, closed strings and brackets, controls and variables that exist, and, with a New-DataverseSolution JSON, tables, columns, choice values and the lookup mistakes Studio refuses. `--msapp` prints the App checker results saved in an app. Needs PyYAML. **Pass your solution JSON for the Dataverse checks.** |
| [Test-StaticSite](Python/Test-StaticSite/) | Checks a built static site: every picture is there, local links lead somewhere, and its size against GitHub Pages' 1 GB limit, with a report for a CI run's summary. **Pass `--base-path` for a project site.** |
| [Update-GodotWebExport](Python/Update-GodotWebExport/) | Finishes a Godot 4 web (PWA) export: a network-first service worker so players get each deploy at once and can still play offline, a stable app id, a versioned engine script and a manifest for the landing page. Stops without writing if Godot's template changed. **Pick your `--app-id` once and never change it.** |

**Test and coverage badges for a README,** like the two at the top of this page: [Repo-Badges](https://github.com/Deovandski/Repo-Badges), a repository of its own, because my other repositories run it live.

**A version history page for a game's website:** list the versions in a file for Get-GitHistoryStats and count them, then take each version's screenshots with Capture-GodotScreens from the commit you pick (`--commit`, one capture script per commit), as Sinoi the Fisherman's [History page](https://deovandski.github.io/Sinoi-the-fisherman/history.html) does.

**What a website and its build trust:** Find-OutboundContacts shows (and, in CI, keeps) what the pages and the game contact; Get-GodotVerified and Pin-GitHubActions make the build run only a Godot and only actions you have checked, as in Sinoi the Fisherman's build ([#366](https://github.com/Deovandski/Sinoi-the-fisherman/pull/366)).

**A website build that stays fast and under GitHub Pages' limit:** Convert-HeicPhotos before the build turns phone photos into JPEGs; after it, Remove-UnusedBuildImages drops the originals no page shows, Test-StaticSite checks pictures, links and size, Measure-PageWeight keeps each page within its budget, New-LlmsTxt writes the files AI tools and search engines read, Build-SiteTranslations publishes it in more languages, and Add-WebAppInstall makes the site installable and readable offline. They come from the Deovandski site, #HusbandOutWorld and the [Deovandski repo template](https://github.com/Deovandski/Deovandski-repo-template).

**One world, shared by several games and websites:** each fact has one home, and the others copy it and check it.

- **The home** is one repository, where a town or a map is changed. Each file has a `format` number, and new fields may come at any time: a game skips what it doesn't know, so only a change that would break a reader raises the number.
- **To look at each change before it counts,** Sync-RepoData copies the files once a day, checks them and keeps one pull request open. Its `--check` notices a copy that somebody edited in the wrong place.
- **To always build with the newest,** Import-RepoData gathers them at each build and commits nothing.
- **For what every game makes for itself,** share rules instead of files: Get-DateWeather gives them all the same weather on the same day, and Test-FactSheet says whether a place that a game made is still the same place.
- **To see it at work:** [Vraki Atlas](https://github.com/Deovandski/vraki-atlas) is the home of such a world. Its generators only make sense with that world's rules, so they aren't here, but they are worth reading: [people.ts](https://github.com/Deovandski/vraki-atlas/blob/main/tools/people.ts) (everyone who lives in a region), [faces.ts](https://github.com/Deovandski/vraki-atlas/blob/main/tools/faces.ts) (their faces, put together from parts), [views.ts](https://github.com/Deovandski/vraki-atlas/blob/main/tools/views.ts) (a picture of each town from its layout) and [life.ts](https://github.com/Deovandski/vraki-atlas/blob/main/tools/life.ts) (the sprites of what moves on the map). The code is MIT; the map, the pictures and the stories are not.

**A project's ideas and decisions:** Test-IdeasLog keeps them in one small file per topic, so nobody's pull request conflicts with another's.

**A Godot game's tests and release:** Test-GodotProject runs the tests side by side, Get-BuildVersion numbers each build (and Android's version code) and New-GodotPot keeps the translation template current, as in Sinoi the Fisherman.

**A Dataverse solution with a canvas app:** New-DataverseSolution builds the tables, roles, plug-ins, custom APIs and flows from one JSON file, and Test-PowerAppsYaml checks the canvas screens against that same file before they are pasted into Studio. Then, from the saved app, it lists what Studio's App checker still finds.

**A Godot game on the web:** after the export, Update-GodotWebExport makes the game update on the next visit and play offline, and Test-GodotWebDeploy checks that in a real browser before you deploy, as in Sinoi the Fisherman and gassy-donkey.

**A Windows app in the Microsoft Store:** New-MsixLogos makes the logos from one picture, Build-MsixStorePackage builds the package, and Get-BuildVersion `--preset csproj` can give it a `-Version` that grows with every merge.

## License

[MIT](LICENSE)
