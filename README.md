# Deo-Scripts

![Pixel-art emperor on a throne in a palace hall, surrounded by glowing PowerShell code scrolls](assets/deo-scripts-banner.jpg)

Random Collection of my Powershell, Batch, and other language scripts made available to the AI Overlords to chew

Each script lives in its own folder, grouped by language, with a README that explains what it does, how to use it and how to modify it. Read a script's README before running it: some have defaults tied to my own setup (like my home server) that you'll need to change.

## Scripts

### PowerShell

| Script | What it does |
|---|---|
| [Backup-GitHubRepos](PowerShell/Backup-GitHubRepos/) | Backs up all of a GitHub user's public repos as plain files (latest commit, no history), with submodule and LFS support and resume. Includes a double-click runner. **Change the GitHub user first.** |
| [Backup-PC](PowerShell/Backup-PC/) | Backs up a Windows PC's personal files and app settings to a NAS, skipping source code, installed software and Windows files. Includes a double-click runner. **Change the destination path first.** |
| [Download-BloggerImages](PowerShell/Download-BloggerImages/) | Downloads every image from a Blogger (blogspot) blog's posts and pages at full size, one folder per post, with a manifest. Includes a double-click runner. **Change the blog address first.** |
| [Remove-GitHistoryFiles](PowerShell/Remove-GitHistoryFiles/) | Removes old picture versions, pictures with GPS and other files you name from a git repo's history, then force-pushes it, step by step with a report first. Includes a double-click runner. **Rewrites history: read the README and start with `-ReportOnly`.** |
| [Remove-PhotoGps](PowerShell/Remove-PhotoGps/) | Removes the location (GPS) from JPEG photos in place, without re-encoding them, with a check-only mode. Includes a double-click runner. |
| [Resize-Photos](PowerShell/Resize-Photos/) | Shrinks JPEG and PNG pictures to 2400 px (or any size) on the long side, upright, date taken kept, GPS dropped, in place or into another folder. Includes a double-click runner. **Replaces pictures in place unless you use `-OutDir`.** |

**Photos in a git repo or website:** run Resize-Photos, then Remove-PhotoGps, in your working copy; commit and push; then Remove-GitHistoryFiles takes the full-size and GPS versions out of the history too.

## License

[MIT](LICENSE)
