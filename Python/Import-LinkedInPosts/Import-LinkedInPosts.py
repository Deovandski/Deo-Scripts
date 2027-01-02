#!/usr/bin/env python3
"""Picks posts out of a LinkedIn data export and writes the ones you tick to a file your website can read.

Usage:
    python3 Import-LinkedInPosts.py review export.zip                 # list every post, nothing ticked
    python3 Import-LinkedInPosts.py publish --dry-run                 # say what it would write
    python3 Import-LinkedInPosts.py publish --out posts.json          # write only the posts you ticked
    python3 Import-LinkedInPosts.py publish --html posts.html         # the same posts as a piece of a web page too

`review` reads one file of the export, Shares.csv, and nothing else: messages,
contacts and the rest are never opened. It writes review.md into a private
folder (.linkedin-posts), where you put an x in the box of each post to show.
`publish` writes only those. Nothing is sent anywhere.

Run `review` again with a newer export: your ticks are kept.

Ported from the Wizard Deo Solutions site (Deovandski/Wizard-Deo-Solutions:
tools/linkedin.ts), which shows recommendations only and no longer needs it.
"""
import argparse
import csv
import datetime
import hashlib
import html
import io
import json
import os
import re
import sys
import zipfile
from urllib.parse import urlsplit

WORK = ".linkedin-posts"    # the private folder; --work changes it
# GUESS: some exports add an id to the name (Shares_123.csv), and a browser adds " (1)" to a second download.
SHARES = re.compile(r"shares([ _].*)?\.csv", re.I)
NEEDED = {"date", "sharecommentary"}
TICK = re.compile(r"^- \[([ xX])\] Show `(post-[0-9a-f]{10})`", re.M)


def is_shares(name):
    return bool(SHARES.fullmatch(re.split(r"[\\/]", name)[-1]))


def sources(given):
    """(name, text) of each Shares.csv in the zip, the unzipped folder, or the CSV file itself under any name."""
    if os.path.isdir(given):
        found = sorted(os.path.join(d, f) for d, _, files in os.walk(given) for f in files if is_shares(f))
        return [(f, decode(read_bytes(f), f)) for f in found]
    if zipfile.is_zipfile(given):
        with zipfile.ZipFile(given) as z:
            wanted = [i for i in z.infolist() if is_shares(i.filename)]
            if any(i.flag_bits & 1 for i in wanted):
                sys.exit("This zip has a password. Unzip it first and pass the folder.")
            return [(i.filename, decode(z.read(i), i.filename)) for i in wanted]
    data = read_bytes(given)
    if data[:2] == b"PK":
        sys.exit(f"{given} is damaged or incomplete. Download it again.")
    return [(given, decode(data, given))]


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def decode(data, name):
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        sys.exit(f"{name} isn't UTF-8 text. Did another program save it again? Use the file as LinkedIn gave it.")


def table(text, name):
    """Rows as dictionaries, keyed by simplified header: SharedUrl and "Shared URL" are both sharedurl. Lines above the
    header are skipped, because LinkedIn puts notes there in some of its files."""
    try:
        rows = [r for r in csv.reader(io.StringIO(text, newline=""), strict=True) if any(c.strip() for c in r)]
    except csv.Error as e:
        sys.exit(f"{name} can't be read as a CSV file ({e}). Is the download complete?")
    for at, row in enumerate(rows):
        head = [re.sub(r"[^a-z0-9]", "", c.lower()) for c in row]
        if NEEDED <= set(head):
            return [dict(zip(head, [c.strip() for c in r] + [""] * len(head))) for r in rows[at + 1:]]
    sys.exit(f"{name} doesn't have the columns of posts (Date, ShareCommentary). "
             f"Its first line has: {', '.join(rows[0]) if rows else 'nothing'}.")


def clean(text):
    """The post as it reads on LinkedIn. The words are never changed, only the export's own marks:
    - every line of a post is wrapped in its own quotes, so a line break arrives as quote, break, quote;
    - GUESS: a hashtag can arrive as {hashtag|\\#|Dynamics365}, and a mention in the same shape."""
    s = re.sub(r"\r\n?", "\n", text)
    breaks = s.count("\n")
    if breaks and s.count('"\n"') == breaks:
        s = s.replace('"\n"', "\n")
    s = re.sub(r"\{(\w+)\|[^|{}]*\|([^{}]*)\}", lambda m: ("#" if m[1] == "hashtag" else "") + m[2], s)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+$", "", s, flags=re.M)).strip()


def day(raw):
    """'2025-03-14 10:12:00' or '03/14/25, 10:12 AM' -> '2025-03-14'. Slashes mean month first."""
    us = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})\b", raw)
    iso = re.match(r"(\d{4})-(\d{2})-(\d{2})", raw)
    if us:
        y, m, d = int(us[3]) + (2000 if len(us[3]) == 2 else 0), int(us[1]), int(us[2])
    elif iso:
        y, m, d = map(int, iso.groups())
    else:
        return None
    try:
        return datetime.date(y, m, d).isoformat()
    except ValueError:
        return None


def linkedin_url(raw):
    """The link when it's https and on LinkedIn, or None: it ends up on your website."""
    try:
        u = urlsplit(raw)
        host = u.hostname or ""
    except ValueError:
        return None
    if re.search(r"[\s()]", raw):    # would break the line in review.md
        return None
    return raw if u.scheme == "https" and (host == "linkedin.com" or host.endswith(".linkedin.com")) else None


def read_posts(inputs):
    posts, empty, found = {}, 0, False
    for given in inputs:
        for name, text in sources(given):
            found = True
            for r in table(text, name):
                words, link = clean(r["sharecommentary"]), linkedin_url(r.get("sharelink", ""))
                if not words:
                    empty += 1
                    continue
                key = link or f"{r['date']}\n{words}"
                number = "post-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:10]
                posts[number] = {"id": number, "date": day(r["date"]), "link": link, "text": words,
                                 "audience": " ".join(r.get("visibility", "").split()) or None}
    if not found:
        sys.exit("No Shares.csv in there. Ask LinkedIn for the larger data archive, not the quick one.")
    return sorted(posts.values(), key=lambda p: p["date"] or "", reverse=True), empty


def read_ticks(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return {m[2]: m[1] != " " for m in TICK.finditer(f.read())}


def write(path, text):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def review(args):
    posts, empty = read_posts(args.export)
    page = os.path.join(args.work, "review.md")
    ticks = read_ticks(page)
    out = ["# Pick the posts to show",
           "Put an x in the box, like [x], for each post to show. Leave the rest. Then run the `publish` step.",
           "This file is private. What you tick goes into the file that `publish` writes."]
    if empty:
        out.append(f"Note: {empty} row(s) left out, because they have no text, such as a repost without a comment.")
    for p in posts:
        about = ", ".join(filter(None, [p["date"] or "date not understood", p["audience"] and f"audience: {p['audience']}",
                                        f"[open]({p['link']})" if p["link"] else "no link"]))
        words = "\n".join(f"  > {line}".rstrip() for line in p["text"].split("\n"))
        out.append(f"- [{'x' if ticks.get(p['id']) else ' '}] Show `{p['id']}` {about}\n\n{words}")
    write(os.path.join(args.work, ".gitignore"), "*\n")    # git leaves the whole folder out, this file too
    write(os.path.join(args.work, "posts.json"), json.dumps(posts, ensure_ascii=False, indent=2) + "\n")
    write(page, "\n\n".join(out) + "\n")
    print(f"Found {len(posts)} posts. Tick the ones to show in {page}, then run the publish step.")


def shorten(text, most):
    """At most this many characters, cut between words."""
    if not most or len(text) <= most:
        return text
    return re.sub(r"\s+\S*$", "", text[:most + 1])[:most] + "…"


def as_html(posts, most):
    """One <article> for each post, without any style. dir="auto" runs each in the direction of its own language."""
    out = []
    for p in posts:
        words = html.escape(shorten(p["text"], most if p["link"] else 0))
        body = "".join("  <p>" + part.replace("\n", "<br>") + "</p>\n" for part in words.split("\n\n"))
        date = f'  <time datetime="{p["date"]}">{p["date"]}</time>\n' if p["date"] else ""
        link = f'  <a href="{html.escape(p["link"])}">Read it on LinkedIn</a>\n' if p["link"] else ""
        out.append(f'<article class="linkedin-post" dir="auto">\n{body}{date}{link}</article>\n')
    return "".join(out)


def publish(args):
    saved, page = os.path.join(args.work, "posts.json"), os.path.join(args.work, "review.md")
    if not os.path.exists(saved):
        sys.exit("Nothing to publish yet. Run the review step first.")
    with open(saved, encoding="utf-8") as f:
        posts = json.load(f)
    ticks = read_ticks(page)
    # A line that no longer reads as a tick box would silently count as "don't show".
    lost = [p["id"] for p in posts if p["id"] not in ticks]
    if lost:
        sys.exit(f"These lines in {page} can't be read any more: {', '.join(lost)}. "
                 "Run the review step again; it keeps your other ticks.")
    # Only what the page shows leaves the private folder, so not the audience.
    picked = [{k: p[k] for k in ("id", "date", "link", "text")} for p in posts if ticks[p["id"]]]
    files = [(args.out, json.dumps(picked, ensure_ascii=False, indent=2) + "\n")]
    if args.html:
        files.append((args.html, as_html(picked, args.max)))
    for path, text in files:
        if not args.dry_run:
            write(path, text)
        print(f"{'would write' if args.dry_run else 'wrote'}: {path} ({len(picked)} of {len(posts)} posts)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    steps = ap.add_subparsers(dest="step", required=True)
    r = steps.add_parser("review", help="list every post in a private file, for you to tick")
    r.add_argument("export", nargs="+", help="the export's zip, its unzipped folder, or Shares.csv")
    p = steps.add_parser("publish", help="write the posts you ticked")
    p.add_argument("--out", default="posts.json", help="the file to write (default: posts.json)")
    p.add_argument("--html", help="also write the posts as HTML to this file")
    p.add_argument("--max", type=int, default=320, help="cut longer posts after this many characters in the HTML, "
                   "when they have a link; 0 never cuts (default: 320)")
    p.add_argument("--dry-run", action="store_true", help="only say what it would write")
    for s in (r, p):
        s.add_argument("--work", default=WORK, help=f"the private folder (default: {WORK})")
    args = ap.parse_args()
    for given in getattr(args, "export", []):
        if not os.path.exists(given):
            sys.exit(f"{given}: no such file or folder")
    review(args) if args.step == "review" else publish(args)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):   # Windows prints in an old encoding unless told otherwise
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    main()
