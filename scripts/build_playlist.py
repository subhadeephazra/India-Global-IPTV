#!/usr/bin/env python3
"""Build a clean Bengali/Odia/Hindi-only IPTV playlist with four genre groups."""
import csv
import re
from collections import Counter
from datetime import datetime, timezone
from io import StringIO
from urllib.request import Request, urlopen

BASE = "https://iptv-org.github.io/iptv"
CHANNELS_CSV = "https://raw.githubusercontent.com/iptv-org/database/master/data/channels.csv"
PLAYLIST_SOURCES = [f"{BASE}/countries/in.m3u", f"{BASE}/index.m3u"]
LANGUAGE_SOURCES = {
    "Bengali": f"{BASE}/languages/ben.m3u",
    "Odia": f"{BASE}/languages/ori.m3u",
    "Hindi": f"{BASE}/languages/hin.m3u",
}
GROUPS = ["News", "Entertainment", "Devotional", "Music"]

NEWS_OVERRIDES = {
    "argus", "argus news", "argus tv", "argus news odia",
    "nandighosha tv", "prameya news7", "news18 odia", "kanak news",
    "otv", "odisha tv", "kalinga tv", "zee odisha",
}

def fetch(url):
    req = Request(url, headers={"User-Agent": "India-Global-IPTV-Builder/4.0"})
    with urlopen(req, timeout=90) as response:
        return response.read().decode("utf-8-sig", errors="replace")

def parse_m3u(data):
    lines = [line.strip() for line in data.splitlines() if line.strip()]
    entries, i = [], 0
    while i < len(lines):
        if lines[i].startswith("#EXTINF"):
            info = lines[i]
            j = i + 1
            while j < len(lines) and lines[j].startswith("#"):
                j += 1
            if j < len(lines) and lines[j].startswith(("http://", "https://")):
                entries.append((info, lines[j]))
                i = j
        i += 1
    return entries

def norm(value):
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())

def attrs(info):
    return {k.lower(): v for k, v in re.findall(r'([\\w-]+)="([^"]*)"', info)}

def display_name(info):
    return info.rsplit(",", 1)[-1].strip() if "," in info else ""

def load_channels():
    result = {}
    for row in csv.DictReader(StringIO(fetch(CHANNELS_CSV))):
        channel_id = (row.get("id") or "").strip()
        if channel_id:
            result[channel_id] = row
    return result

def load_language_indexes():
    indexes = {}
    for language, url in LANGUAGE_SOURCES.items():
        entries = parse_m3u(fetch(url))
        ids, urls, names = set(), set(), set()
        for info, stream_url in entries:
            a = attrs(info)
            if a.get("tvg-id"):
                ids.add(a["tvg-id"].strip().lower())
            urls.add(stream_url)
            name = display_name(info)
            if name:
                names.add(norm(name))
        indexes[language] = {"ids": ids, "urls": urls, "names": names}
    return indexes

def language_for(info, stream_url, row, indexes):
    a = attrs(info)
    channel_id = a.get("tvg-id", "").strip().lower()
    name = norm(display_name(info))
    for language in ("Bengali", "Odia", "Hindi"):
        index = indexes[language]
        if stream_url in index["urls"] or (channel_id and channel_id in index["ids"]) or (name and name in index["names"]):
            return language

    raw = (row.get("languages") or "").lower()
    tokens = {norm(t) for t in re.split(r"[,;|/ ]+", raw) if t.strip()}
    compact = norm(raw)
    if "bengali" in compact or "bangla" in compact or tokens.intersection({"ben", "bn"}):
        return "Bengali"
    if "odia" in compact or "oriya" in compact or tokens.intersection({"ori", "ory", "or"}):
        return "Odia"
    if "hindi" in compact or tokens.intersection({"hin", "hi"}):
        return "Hindi"
    return None

def channel_row(info, channels):
    a = attrs(info)
    channel_id = a.get("tvg-id", "").strip()
    row = channels.get(channel_id, {})
    name = display_name(info)
    if not row and name:
        target = norm(name)
        for candidate in channels.values():
            candidates = [candidate.get("name", "")]
            candidates += (candidate.get("alt_names", "") or "").split(";")
            if target and any(norm(n) == target for n in candidates):
                row = candidate
                break
    return row, name

def genre_for(info, row, name):
    key = norm(name)
    lowered = (name or "").lower()
    categories = {
        part.strip().lower()
        for part in re.split(r"[,;|]+", row.get("categories") or "")
        if part.strip()
    }

    # News always has priority, including known regional news brands.
    if key in {norm(x) for x in NEWS_OVERRIDES}:
        return "News"
    if "news" in categories or "legislative" in categories:
        return "News"
    if any(word in lowered for word in ("news", "samachar", "khabar", "bulletin")):
        return "News"

    if "religious" in categories or any(word in lowered for word in (
        "bhakti", "devotional", "spiritual", "darshan", "aastha",
        "satsang", "bhajan", "sanatan", "temple"
    )):
        return "Devotional"
    if "music" in categories or any(word in lowered for word in (
        "music", "songs", "beats", "dhun"
    )):
        return "Music"
    if categories.intersection({
        "entertainment", "movies", "series", "comedy", "animation", "culture"
    }) or any(word in lowered for word in (
        "entertainment", "movies", "cinema", "serial", "soap"
    )):
        return "Entertainment"
    return None

def set_group(info, group):
    if re.search(r'group-title="[^"]*"', info):
        return re.sub(r'group-title="[^"]*"', f'group-title="{group}"', info, count=1)
    return info.replace("#EXTINF:", f'#EXTINF:-1 group-title="{group}" ', 1)

def main():
    channels = load_channels()
    language_indexes = load_language_indexes()

    candidates = []
    for source in PLAYLIST_SOURCES:
        candidates.extend(parse_m3u(fetch(source)))

    # A single current output is built from scratch; deduplicate by stream URL.
    by_url = {}
    for info, stream_url in candidates:
        if stream_url not in by_url:
            by_url[stream_url] = info

    selected = []
    excluded_language = 0
    excluded_genre = 0
    for stream_url, info in by_url.items():
        row, name = channel_row(info, channels)
        language = language_for(info, stream_url, row, language_indexes)
        if not language:
            excluded_language += 1
            continue
        genre = genre_for(info, row, name)
        if genre not in GROUPS:
            excluded_genre += 1
            continue
        selected.append((genre, name, info, stream_url, language))

    if not selected:
        raise SystemExit("No matching Bengali/Odia/Hindi channels found; refusing to overwrite the playlist.")

    selected.sort(key=lambda item: (GROUPS.index(item[0]), (item[1] or "").casefold(), item[3]))

    with open("master.m3u", "w", encoding="utf-8", newline="\\n") as output:
        output.write("#EXTM3U\\n")
        for genre, name, info, stream_url, language in selected:
            output.write(set_group(info, genre) + "\\n" + stream_url + "\\n")

    genre_counts = Counter(item[0] for item in selected)
    language_counts = Counter(item[4] for item in selected)
    with open("PLAYLIST-STATUS.md", "w", encoding="utf-8") as status:
        status.write("# Bengali, Odia and Hindi playlist status\\n\\n")
        status.write(f"Generated: {datetime.now(timezone.utc).isoformat()}\\n\\n")
        status.write(f"Selected unique streams: {len(selected)}\\n\\n")
        status.write("| Main category | Channels |\\n|---|---:|\\n")
        for genre in GROUPS:
            status.write(f"| {genre} | {genre_counts[genre]} |\\n")
        status.write("\\n## Language coverage (for verification)\\n\\n")
        for language in ("Bengali", "Odia", "Hindi"):
            status.write(f"- {language}: {language_counts[language]}\\n")
        status.write(f"\\nExcluded: {excluded_language} streams outside the three target languages; ")
        status.write(f"{excluded_genre} target-language streams without one of the four requested genres.\\n")
        status.write("\\nChannel names are sorted A-Z inside each main category. ")
        status.write("News classification has priority over all other genres.\\n")

if __name__ == "__main__":
    main()
