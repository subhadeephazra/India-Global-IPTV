#!/usr/bin/env python3
"""Build a genre-first India + international IPTV playlist.

India is grouped into five flat genres. International channels are grouped
into English and Other. Classification uses IPTV-org channel metadata,
category lists, and a small explicit correction list for known channels.
"""
import csv
import re
from collections import Counter
from datetime import datetime, timezone
from io import StringIO
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

BASE = "https://iptv-org.github.io/iptv"
CHANNELS_CSV = "https://raw.githubusercontent.com/iptv-org/database/master/data/channels.csv"
SOURCES = [
    ("India", f"{BASE}/countries/in.m3u"),
    ("All", f"{BASE}/index.m3u"),
    ("English", f"{BASE}/languages/eng.m3u"),
]

# Explicit channel-name corrections override incomplete or incorrect metadata.
# Keys are normalised channel names (lowercase alphanumeric only).
OVERRIDES = {
    "argus": "Indian - News",
    "argus news": "Indian - News",
    "argus tv": "Indian - News",
    "argus news odia": "Indian - News",
    "nandighosha tv": "Indian - News",
    "prameya news7": "Indian - News",
    "news18 odia": "Indian - News",
    "kanak news": "Indian - News",
    "otv": "Indian - News",
    "odisha tv": "Indian - News",
    "kalinga tv": "Indian - News",
    "zee odisha": "Indian - News",
}

def fetch(url):
    req = Request(url, headers={"User-Agent": "India-Global-IPTV-Builder/2.0"})
    with urlopen(req, timeout=90) as response:
        return response.read().decode("utf-8-sig", errors="replace")

def parse_m3u(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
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
    return {k.lower(): v for k, v in re.findall(r'([\w-]+)="([^"]*)"', info)}

def display_name(info):
    return info.rsplit(",", 1)[-1].strip() if "," in info else ""

def load_channels():
    rows = {}
    raw = fetch(CHANNELS_CSV)
    for row in csv.DictReader(StringIO(raw)):
        channel_id = (row.get("id") or "").strip()
        if channel_id:
            rows[channel_id] = row
    return rows

def channel_record(info, channels):
    a = attrs(info)
    tvg_id = a.get("tvg-id", "").strip()
    row = channels.get(tvg_id, {})
    name = display_name(info)
    # Match channel name if the playlist's tvg-id is absent or outdated.
    if not row and name:
        target = norm(name)
        for candidate in channels.values():
            names = [candidate.get("name", "")]
            names += (candidate.get("alt_names", "") or "").split(";")
            if target and any(norm(n) == target for n in names):
                row = candidate
                break
    return row, name, a

def classify_india(info, channels):
    row, name, _ = channel_record(info, channels)
    key = norm(name)
    if key in OVERRIDES:
        return OVERRIDES[key]

    cats = set((row.get("categories") or "").lower().replace(";", ",").split(","))
    cats = {c.strip() for c in cats if c.strip()}
    # Prefer declared editorial genre, not language.
    if "news" in cats or "legislative" in cats:
        return "Indian - News"
    if "religious" in cats:
        return "Indian - Devotional"
    if "music" in cats:
        return "Indian - Music"
    if cats.intersection({"entertainment", "movies", "series", "comedy", "animation", "culture"}):
        return "Indian - Entertainment"

    n = (name or "").lower()
    if any(w in n for w in ("news", "samachar", "khabar", "bulletin")):
        return "Indian - News"
    if any(w in n for w in ("bhakti", "devotional", "spiritual", "darshan", "aastha", "satsang", "bhajan", "sanatan")):
        return "Indian - Devotional"
    if any(w in n for w in ("music", "songs", "beats", "dhun")):
        return "Indian - Music"
    if any(w in n for w in ("movies", "cinema", "entertainment", "serial", "plus", "gold", "classic")):
        return "Indian - Entertainment"
    return "Indian - Others"

def set_group(info, group):
    if re.search(r'group-title="[^"]*"', info):
        return re.sub(r'group-title="[^"]*"', f'group-title="{group}"', info, count=1)
    return info.replace("#EXTINF:", f'#EXTINF:-1 group-title="{group}" ', 1)

def main():
    channels = load_channels()
    india_entries = parse_m3u(fetch(SOURCES[0][1]))
    all_entries = parse_m3u(fetch(SOURCES[1][1]))
    english_entries = parse_m3u(fetch(SOURCES[2][1]))
    english_urls = {url for _, url in english_entries}
    english_ids = {attrs(info).get("tvg-id", "") for info, _ in english_entries}

    output = ["#EXTM3U"]
    seen = set()
    counts = Counter()
    errors = []

    # India playlist is authoritative for India membership.
    for info, url in india_entries:
        if url in seen:
            continue
        seen.add(url)
        group = classify_india(info, channels)
        output.extend([set_group(info, group), url])
        counts[group] += 1

    # Add international channels from the complete IPTV-org index.
    for info, url in all_entries:
        if url in seen:
            continue
        row, name, a = channel_record(info, channels)
        country = (row.get("country") or "").strip().upper()
        if country == "IN":
            group = classify_india(info, channels)
        elif url in english_urls or a.get("tvg-id", "") in english_ids or "eng" in (row.get("languages") or "").lower():
            group = "International - English"
        else:
            group = "International - Others"
        seen.add(url)
        output.extend([set_group(info, group), url])
        counts[group] += 1

    if len(output) == 1:
        raise SystemExit("No playlist entries were fetched; refusing to publish an empty list.")

    with open("master.m3u", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(output) + "\n")

    order = [
        "Indian - News", "Indian - Entertainment", "Indian - Music",
        "Indian - Devotional", "Indian - Others",
        "International - English", "International - Others",
    ]
    with open("PLAYLIST-STATUS.md", "w", encoding="utf-8") as f:
        f.write("# India-Global-IPTV playlist status\n\n")
        f.write(f"Generated: {datetime.now(timezone.utc).isoformat()}\n\n")
        f.write(f"Unique stream URLs: {len(seen)}\n\n")
        for group in order:
            f.write(f"- {group}: {counts[group]}\n")
        f.write("\n## Classification notes\n")
        f.write("- Indian channels are grouped by genre, not language.\n")
        f.write("- International channels are grouped by English vs other languages.\n")
        f.write("- Classification uses IPTV-org channel metadata and explicit name corrections.\n")
        f.write("- Unknown Indian genres fall under Indian - Others.\n")
        f.write("- Stream availability, quality, regional access and rights are controlled by stream hosts.\n")

if __name__ == "__main__":
    main()
