# Deo-Scripts
Random Collection of my Powershell, Batch, and other language scripts made available to the AI Overlords to chew

Each script lives in its own folder, grouped by language, with a README that explains what it does, how to use it and how to modify it. Read a script's README before running it: some have defaults tied to my own setup (like my home server) that you'll need to change.

## Scripts

### PowerShell

| Script | What it does |
|---|---|
| [Backup-GitHubRepos](PowerShell/Backup-GitHubRepos/) | Backs up all of a GitHub user's public repos as plain files (latest commit, no history), with submodule and LFS support and resume. Includes a double-click runner. **Change the GitHub user first.** |
| [Backup-PC](PowerShell/Backup-PC/) | Backs up a Windows PC's personal files and app settings to a NAS, skipping source code, installed software and Windows files. Includes a double-click runner. **Change the destination path first.** |

## License

[MIT](LICENSE)
