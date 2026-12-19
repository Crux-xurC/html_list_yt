#!/usr/bin/env -S python3 -I
"""html_list_yt.py -- the videos listed on a YouTube page, as JSONL (one video a line) for `gophertube --list FILE`.

    html_list_yt.py page.html > list.jsonl                                    a saved page
    html_list_yt.py 'https://www.youtube.com/playlist?list=...' -o list.jsonl  a page read from YouTube
    curl ... | html_list_yt.py - > list.jsonl

Reads playlists, watch pages with a playlist (...&list=...), channels and search results. A line:
    {"url", "title", "author", "duration", "views", "published", "thumbnail"}

YouTube puts at most the first 100 videos of a playlist into the page it sends. For a longer one, open it in a browser,
scroll to its end and save the page ("complete"): the rows the browser added are read too. What is missing is said on stderr.
"""
import argparse
import html
import json
import re
import sys
import urllib.parse
import urllib.request

ID = re.compile(r"[\w-]{11}", re.ASCII)
DATA = re.compile(r"""(?:\bytInitialData|\[["']ytInitialData["']\])\s*=\s*(?=\{)""")
TAG = re.compile(r"<[^>]*>")


def find(node, *keys):
    """Every value under one of keys, in the page's order; not looked into further."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k in keys:
                yield k, v
            else:
                yield from find(v, *keys)
    elif isinstance(node, list):
        for v in node:
            yield from find(v, *keys)


def text(node):
    """The words of any of YouTube's text shapes."""
    if not isinstance(node, dict):
        return ""
    if "runs" in node:
        return "".join(r.get("text", "") for r in node["runs"])
    return node.get("simpleText") or node.get("content") or ""


def video(vid, title, author="", duration="", views="", published=""):
    clean = lambda s: re.sub(r"[\x00-\x20\x7f-\x9f]+", " ", s or "").strip()
    return {
        "url": f"https://www.youtube.com/watch?v={vid}",
        "title": clean(title),
        "author": clean(author),
        "duration": clean(duration),
        "views": clean(views),
        "published": clean(published),
        "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
    }


def from_renderer(r):
    """playlistVideoRenderer, playlistPanelVideoRenderer, videoRenderer, ..."""
    return video(r.get("videoId"), text(r.get("title")), text(r.get("shortBylineText") or r.get("longBylineText")),
                 text(r.get("lengthText")), text(r.get("viewCountText")), text(r.get("publishedTimeText")))


def from_lockup(l):
    """lockupViewModel: the title, a row of names (left out where they are the page's own), a row of views and age."""
    meta = l.get("metadata", {}).get("lockupMetadataViewModel", {})
    author = views = published = ""
    for _, rows in find(meta.get("metadata"), "metadataRows"):
        for row in rows:
            parts = row.get("metadataParts") or []
            if any(p.get("leadingIcon") or p.get("accessibilityLabel") for p in parts):
                for p in parts:
                    said = p.get("accessibilityLabel") or text(p.get("text"))
                    if p.get("leadingIcon"):
                        views = views or said
                    else:
                        published = published or said
            elif not author:
                author = "".join(text(p.get("text")) for p in parts)
    badges = (b.get("text", "") for _, b in find(l.get("contentImage"), "thumbnailBadgeViewModel"))
    return video(l.get("contentId"), text(meta.get("title")), author,
                 next((b for b in badges if re.fullmatch(r"[\d:]+", b)), ""), views, published)


def listed(data):
    """The videos of the page's list. Beside a watched video that is its playlist, not the recommendations."""
    contents = data.get("contents", {})
    panel = [r for _, r in find(contents, "playlistPanelVideoRenderer")]
    if panel:
        return [from_renderer(r) for r in panel]
    if "twoColumnWatchNextResults" in contents:
        return []
    out = []
    for kind, r in find(contents, "playlistVideoRenderer", "videoRenderer", "gridVideoRenderer", "lockupViewModel"):
        if kind != "lockupViewModel":
            out.append(from_renderer(r))
        elif r.get("contentType") == "LOCKUP_CONTENT_TYPE_VIDEO":
            out.append(from_lockup(r))
    return out


def drawn(page, playlist):
    """The rows of a playlist that the browser had drawn when the page was saved: [(index, video)]."""
    rows = {}
    links = []
    for m in re.finditer(r'<a\s[^>]*?href="([^"]*/watch\?[^"]*)"[^>]*>(.*?)</a>', page, re.S):
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(html.unescape(m[1])).query)
        if q.get("list") == [playlist] and "index" in q and q["index"][0].isdigit() and ID.fullmatch(q.get("v", [""])[0]):
            links.append((m, q["v"][0], int(q["index"][0])))
    words = lambda s: [w for w in (html.unescape(t).strip() for t in TAG.split(s)) if w]
    for i, (m, vid, index) in enumerate(links):
        row = rows.setdefault(index, {"id": vid, "title": "", "duration": "", "meta": ("", "", "")})
        label = words(m[2])
        times = [w for w in label if re.fullmatch(r"\d+(:\d\d)+", w)]
        if times:
            row["duration"] = times[0]
        elif label and not row["title"]:
            row["title"] = "".join(label)
            end = links[i + 1][0].start() if i + 1 < len(links) else m.end() + 6000
            row["meta"] = drawn_meta(page[m.end():end], words)
    return [(n, video(r["id"], r["title"], r["meta"][0], r["duration"], *r["meta"][1:]))
            for n, r in sorted(rows.items()) if r["title"]]


def drawn_meta(part, words):
    """(author, views, published) of a drawn row."""
    author = ""
    for row in re.split(r'<div class="ytContentMetadataViewModelMetadataRow', part)[1:]:
        spans = re.split(r'<span class="[^"]*ytContentMetadataViewModelMetadataText\b', row)[1:]
        said = [(re.match(r'[^>]*aria-label="([^"]*)"', s), "".join(words(">".join(s.split(">")[1:]).split("</span>")[0]))) for s in spans]
        counts = any(m for m, _ in said)  # the row of views and age is the one with spoken labels
        said = [html.unescape(m[1]) if m else w for m, w in said]
        if counts:
            return author, said[0], said[1] if len(said) > 1 else ""
        author = author or "".join(said)
    return author, "", ""


def read_page(page):
    """(videos, notes) of a page's HTML."""
    data = None
    for m in DATA.finditer(page):
        try:
            data, _ = json.JSONDecoder().raw_decode(page, m.end())
            break
        except ValueError:
            continue
    if not isinstance(data, dict):
        raise SystemExit("html_list_yt: no ytInitialData in the page: not a YouTube page, or saved without its scripts")

    notes = []
    videos = listed(data)
    owner = next((text(o.get("title")) for _, o in find(data, "videoOwnerRenderer")), "") if "sidebar" in data else ""
    owner = owner or next((c.get("title", "") for _, c in find(data.get("metadata"), "channelMetadataRenderer")), "")

    link = re.search(r'<link rel="canonical" href="[^"]*/playlist\?list=([\w-]+)"', page)
    if link:
        have = {v["url"] for v in videos}
        videos += [v for _, v in drawn(page, link[1]) if v["url"] not in have]

    seen, out = set(), []
    for v in videos:
        if not ID.fullmatch(v["url"].rpartition("=")[2]) or v["url"] in seen:
            continue
        seen.add(v["url"])
        v["author"] = v["author"] or owner
        out.append(v)

    if link:
        # "255 本の動画", "255 videos": the first number YouTube gives for a playlist
        stats = next((s for _, s in find(data.get("sidebar"), "stats")), [])
        total = re.search(r"[\d,.]+", text(stats[0])) if stats else None
        total = int(re.sub(r"\D", "", total[0]) or 0) if total else 0
        if total > len(out):
            notes.append(f"{len(out)} of {total} videos: the others are not in this page, or not available "
                         "(a long list: scroll to its end in a browser, then save the page)")
    if not out:
        said = [text(a.get("text")) for _, a in find(data.get("alerts"), "alertRenderer", "alertWithButtonRenderer")]
        raise SystemExit("html_list_yt: no list of videos in the page" + "".join(f": {s}" for s in said[:1] if s))
    return out, notes


def fetch(url):
    """A YouTube page. A watch address with a playlist is read as the playlist's own page (a mix, RD..., has none)."""
    u = urllib.parse.urlsplit(url)
    host = (u.hostname or "").lower()
    if host != "youtu.be" and host != "youtube.com" and not host.endswith(".youtube.com"):
        raise SystemExit(f"html_list_yt: not an address of YouTube: {url}")
    playlist = urllib.parse.parse_qs(u.query).get("list", [""])[0]
    if playlist and not playlist.startswith("RD"):
        url = "https://www.youtube.com/playlist?" + urllib.parse.urlencode({"list": playlist})
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
        "Accept-Language": "ja,en;q=0.8",
        "Cookie": "SOCS=CAI",  # no consent page in between
    })
    try:
        with urllib.request.urlopen(request, timeout=30) as r:
            return r.read().decode("utf-8", "replace")
    except OSError as e:
        raise SystemExit(f"html_list_yt: {url}: {e}")


def main():
    ap = argparse.ArgumentParser(prog="html_list_yt.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("page", help="an HTML file, an address of YouTube, or - (standard input)")
    ap.add_argument("-o", "--output", metavar="FILE", help="write here in place of standard output")
    a = ap.parse_args()
    if re.match(r"https?://", a.page):
        page = fetch(a.page)
    elif a.page == "-":
        page = sys.stdin.buffer.read().decode("utf-8", "replace")
    else:
        try:
            with open(a.page, encoding="utf-8", errors="replace") as f:
                page = f.read()
        except OSError as e:
            raise SystemExit(f"html_list_yt: {a.page}: {e.strerror}")
    videos, notes = read_page(page)
    lines = "".join(json.dumps(v, ensure_ascii=False) + "\n" for v in videos)
    if a.output:
        try:
            with open(a.output, "w", encoding="utf-8") as f:
                f.write(lines)
        except OSError as e:
            raise SystemExit(f"html_list_yt: {a.output}: {e.strerror}")
    else:
        sys.stdout.buffer.write(lines.encode())
    for n in notes or [f"{len(videos)} videos"]:
        print(f"html_list_yt: {n}", file=sys.stderr)


if __name__ == "__main__":
    main()
