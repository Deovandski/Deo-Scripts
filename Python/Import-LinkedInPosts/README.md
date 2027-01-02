# Import-LinkedInPosts

Takes your posts out of a LinkedIn data export and writes the ones you pick to a file your website can read. It lists every post in a private file with a tick box each, nothing ticked. You put an x by the ones to show, and the second step writes only those: as JSON, and as a piece of HTML if you want one.

It comes from the [Wizard Deo Solutions site](https://github.com/Deovandski/Wizard-Deo-Solutions), which ended up showing recommendations only. That one was TypeScript and wrote files for Astro; this is the same logic in Python, for any website.

> [!IMPORTANT]
> Nothing to change in the script. **Ask LinkedIn for the larger data archive first:** the quick one has no posts. The archive is private (messages, contacts, phone numbers), so keep it out of your repository.

> [!NOTE]
> **Not tried on a whole export with posts yet.** LinkedIn doesn't publish the layout of `Shares.csv`. What's here comes from other people's open source importers and one real `Shares.csv`. The parts still to be confirmed are marked `GUESS` in the script. Read the list it makes before you publish.

## What it does / what it touches

- **Reads** only `Shares.csv`, from the zip, the unzipped folder or the file itself. Nothing else in the export is opened, and nothing is sent anywhere.
- **Cleans** only the export's own marks: the quotes around every line of a post, and hashtags written as `{hashtag|\#|AI}`. Your words stay as they are.
- **Leaves out** reposts without a comment, because they have no text. Pictures aren't imported.
- **Keeps a link** only when it starts with `https` and goes to LinkedIn.
- **`review` writes** a private folder, `.linkedin-posts`: `review.md` (the list), `posts.json` (what it read) and a `.gitignore` that keeps git out of the whole folder.
- **`publish` writes** `posts.json` in the current folder, and the HTML file if you ask for it. Each run writes the whole file again, so a post you untick is gone from it.

## Requirements

- Python 3.8 or newer. Nothing to install.
- Runs on Windows, macOS and Linux in [the repository's checks](../../.github/checks/), with a made-up export.

## Setup

1. On LinkedIn: **Settings & Privacy > Data privacy > Get a copy of your data**, and choose the **larger data archive**.
2. Download it when LinkedIn emails you. There's no need to unzip it.

## How to run it

**Step 1: list the posts (private, publishes nothing)**

```bash
python3 Import-LinkedInPosts.py review ~/Downloads/linkedin-export.zip
```

**Step 2: pick.** Open `.linkedin-posts/review.md` and put an x in the box of each post to show:

```
- [x] Show `post-3f1c0a9b2e` 2026-03-02, audience: MEMBER_NETWORK, [open](https://www.linkedin.com/feed/update/...)
```

Check the audience: a post you shared only with your connections becomes public on your website.

**Step 3, option A: see what it would write (safe, writes nothing)**

```bash
python3 Import-LinkedInPosts.py publish --dry-run
```

**Step 3, option B: write the JSON file**

```bash
python3 Import-LinkedInPosts.py publish --out src/data/linkedin-posts.json
```

**Step 3, option C: write a piece of HTML too**

```bash
python3 Import-LinkedInPosts.py publish --out posts.json --html posts.html
```

**Later, with a newer export:** run all the steps again. Your ticks are kept.

## Parameters / options

| Option | Step | Default | What it does |
|---|---|---|---|
| `export` | `review` | (required) | The zip, the unzipped folder, or `Shares.csv` under any name. More than one is fine |
| `--work` | both | `.linkedin-posts` | The private folder |
| `--out` | `publish` | `posts.json` | The JSON file to write |
| `--html` | `publish` | none | Also write the posts as HTML to this file |
| `--max` | `publish` | `320` | In the HTML, cut a longer post after this many characters, between words. Only when it has a link, so the rest is one press away. `0` never cuts |
| `--dry-run` | `publish` | off | Only say what it would write |

## Reading the results

The JSON is a list, newest first:

```json
[
  {
    "id": "post-3f1c0a9b2e",
    "date": "2026-03-02",
    "link": "https://www.linkedin.com/feed/update/...",
    "text": "First line\n\nSecond paragraph"
  }
]
```

- `date` and `link` are `null` when the export had none that could be read.
- The HTML has one `<article class="linkedin-post">` for each post, without any style. Each runs in the direction of its own language.
- Exit code 1, with the reason, when the export has no posts file, its columns don't match, the download is cut off, or a line in `review.md` no longer reads as a tick box. Nothing is published then.

## How to modify it

- **What gets published:** the list of fields in `publish()`. The audience is left out on purpose.
- **The HTML:** `as_html()`. Keep the `html.escape()` calls: a post can hold `<` and `&`.
- **The marks it cleans:** `clean()`.
- **If LinkedIn renames a column:** `NEEDED` at the top, and `read_posts()`. Names are compared in lower case without spaces.

## Recommendations instead of posts

They are in another file of the same export. [Show LinkedIn recommendations on your website](https://www.wizarddeosolutions.com/blog/show-linkedin-recommendations-on-your-website/) has a script for those.
