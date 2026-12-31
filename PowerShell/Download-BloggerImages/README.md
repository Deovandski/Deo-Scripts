# Download-BloggerImages

Downloads every image used in a Blogger (blogspot) blog's posts and pages, at full size, into one folder per post, with a `manifest.csv` mapping each file to its post. It reads the blog's public feed, so no sign-in is needed, and turns each image link into the link to the original size. Images you uploaded but never used in a post can be added from Blogger's Media Manager with a one-line browser snippet. Handy when moving a blog to GitHub Pages or anywhere else.

> [!IMPORTANT]
> **Change the blog address before you run it.** The default `-BlogUrl` is `https://deovandski.blogspot.com`, which is my blog (and it has moved, so it finds nothing). Either edit the default in the `param()` block at the top of [`Download-BloggerImages.ps1`](Download-BloggerImages.ps1) (the line marked `CHANGE THIS`), or pass `-BlogUrl https://yourblog.blogspot.com` every time.

## What it does

- Reads the blog's JSON feed, posts then pages, 150 at a time (`<BlogUrl>/feeds/posts/default?alt=json`). With `-BlogId`, it also tries `blogger.com/feeds/<id>/...`.
- Finds every image hosted by Google: `blogger.googleusercontent.com`, `*.bp.blogspot.com` and `lh*.googleusercontent.com`. Images hosted elsewhere aren't downloaded.
- Turns each link into the original size: `/s1600/`, `/w640-h480/` and the like become `/s0/`, and `=s1600`, `=w640-h480-rw` become `=s0`.
- Saves each post's images in `yyyy-MM-dd_post-title\`, and pages in `pages\<title>\` (`-Flat` puts everything in one folder). Images with no real file name get `img_<hash>` plus the right extension.
- Downloads each image once, even when several posts use it (into the first post's folder). Retries once, then tries the link exactly as the post had it.
- Writes `manifest.csv`: status, file, post title, post link, image link.

It only reads and downloads: nothing on the blog changes.

## Requirements

- Windows PowerShell 5.1 (comes with Windows 10 and 11) or PowerShell 7
- Internet access to the blog and to Google's image servers
- No admin rights, no modules

## Files

| File | What it is |
|---|---|
| [`Download-BloggerImages.ps1`](Download-BloggerImages.ps1) | The script (the Media Manager snippet is at the bottom) |
| [`Download-BloggerImages_Runner.cmd`](Download-BloggerImages_Runner.cmd) | Double-click launcher: saves the images in a `BloggerImages` folder **next to the runner** |

## Setup (once)

1. Put both files in the folder where you want the images to go.
2. Set your blog's address (see the warning above).

## How to run it

### Option A: double-click the runner (easiest)

Double-click **`Download-BloggerImages_Runner.cmd`**. The images go into `BloggerImages\` next to the runner. To pass options, run it from a command prompt:

```bat
Download-BloggerImages_Runner.cmd -BlogUrl https://yourblog.blogspot.com
Download-BloggerImages_Runner.cmd -BlogUrl https://yourblog.blogspot.com -Flat
```

### Option B: run it from PowerShell

The images go into `BloggerImages\` in the **current folder** (or `-OutDir`):

```powershell
Unblock-File .\Download-BloggerImages.ps1
powershell -ExecutionPolicy Bypass -File .\Download-BloggerImages.ps1 -BlogUrl https://yourblog.blogspot.com
powershell -ExecutionPolicy Bypass -File .\Download-BloggerImages.ps1 -BlogUrl https://yourblog.blogspot.com -OutDir D:\BlogBackup\images
```

There's no dry run, but the script only downloads: the worst case is a folder of images to delete.

### Images that aren't in any post (Media Manager)

The feed only lists images used in posts and pages. Blogger's Media Manager shows every upload, but only to you when signed in, so the script can't read it. To get those too:

1. Sign in to Blogger and open your Media Manager album (`blogger.com/mediamanager/album/<number>`).
2. Scroll to the very bottom so every thumbnail loads.
3. Press F12, open **Console**, paste this line and press Enter (Chrome or Edge). It copies every image link on the page:

   ```js
   copy([...new Set([...document.querySelectorAll('img')].map(i=>i.currentSrc||i.src).filter(s=>/googleusercontent|bp\.blogspot/.test(s)))].join('\n'))
   ```

4. Paste the clipboard into `mediamanager-urls.txt` and run:

   ```powershell
   .\Download-BloggerImages.ps1 -UrlFile .\mediamanager-urls.txt -OutDir .\BloggerImages-MediaManager
   ```

The thumbnails are small copies; the script downloads the full-size ones.

### Parameters

| Parameter | What it does |
|---|---|
| `-BlogUrl <address>` | The blog's address. Default is the author's blog, so change it. |
| `-BlogId <number>` | Optional: the blog's numeric id, from the dashboard address `blogger.com/blog/posts/<id>`. Use it when the address doesn't work. Not the number in a Media Manager album address. |
| `-OutDir <folder>` | Where to save. Default `BloggerImages` in the current folder (the runner's folder with the runner). |
| `-UrlFile <file>` | Download the image links in this text file (one per line) instead of reading the feed. |
| `-Flat` | One folder for everything instead of one per post. |

## Reading the results

Each image gets a line with its path, and the last line gives the totals. `manifest.csv` in the output folder lists every image with its post; rows with `failed` couldn't be downloaded (run again to retry, or open the link to see why).

| Exit code | Meaning |
|---|---|
| `0` | Every image downloaded |
| `1` | Some failed (see `manifest.csv`) |
| `2` | No images found: the blog has no posts with Google-hosted images (for example it has moved). Try the Media Manager steps above. |

## How to modify it

- **Default blog:** `$BlogUrl` in the `param()` block (marked `CHANGE THIS`).
- **Which image hosts:** `$ImgRegex` near the top.
- **Full-size rule:** `Get-FullSizeUrl`. Google sometimes adds new size options; add them there.
- **Folder names:** the `$folder =` lines in the feed loop, and `Get-SafeName` for the cleanup (60 characters for folders, 120 for files).
- **Page size:** `$page = 150` in `Get-FeedEntries` (Blogger's maximum).

Written for moving [deovandski.blogspot.com](https://deovandski.blogspot.com) to GitHub Pages ([Deovandski/Deovandski](https://github.com/Deovandski/Deovandski)). Compared with the first version, the blog address is now the main input (the old default blog id was really a Media Manager album number), and an empty feed says so plainly. On Windows it was run once (2026-12-31) against that blog, which has moved, so it found nothing: downloading pictures hasn't been tried there yet.
