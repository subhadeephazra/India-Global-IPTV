#!/usr/bin/env python3
"""Build a genre-first India + international IPTV playlist with language subgroups."""
import csv
import re
from collections import Counter
from datetime import datetime, timezone
from io import StringIO
from urllib.request import Request, urlopen

BASE = "https://iptv-org.github.io/iptv"
CHANNELS_CSV = "https://raw.githubusercontent.com/iptv-org/database/master/data/channels.csv"
SOURCES = [
    ("India", f"{BASE}/countries/in.m3u"),
    ("All", f"{BASE}/index.m3u"),
    ("English", f"{BASE}/languages/eng.m3u"),
]
LANGUAGE_SOURCES = {
    "Bengali": f"{BASE}/languages/ben.m3u",
    "Odia": f"{BASE}/languages/ori.m3u",
    "Hindi": f"{BASE}/languages/hin.m3u",
}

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

LANGUAGE_ALIASES = {
    "Bengali": {"ben", "bn", "bengali", "bangla"},
    "Odia": {"ori", "ory", "or", "odia", "oriya"},
    "Hindi": {"hin", "hi", "hindi"},
}
LANGUAGE_ORDER = {"Bengali": 0, "Odia": 1, "Hindi": 2, "Other": 3}
GROUP_ORDER = [
    "Indian - News", "Indian - Entertainment", "Indian - Music",
    "Indian - Devotional", "Indian - Others",
    "International - English", "International - Others",
]

def fetch(url):
    req = Request(url, headers={"User-Agent": "India-Global-IPTV-Builder/3.0"})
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
    if not row and name:
        target = norm(name)
        for candidate in channels.values():
            names = [candidate.get("name", "")]
            names += (candidate.get("alt_names", "") or "").split(";")
            if target and any(norm(n) == target for n in names):
                row = candidate
                break
    return row, name, a

def language_group(info, row, language_urls, language_ids):
    a = attrs(info)
    tvg_id = a.get("tvg-id", "")
    for label in ("Bengali", "Odia", "Hindi"):
        if a.get("url", "") in language_urls[label] or (tvg_id and tvg_id in language_ids[label]):
            return label
    raw = (row.get("languages") or "").lower()
    tokens = {norm(t) for t in re.split(r"[,;|/ ]+", raw) if t.strip()}
    compact = norm(raw)
    if "bengali" in compact or "bangla" in compact or tokens.intersection({"ben", "bn"}):
        return "Bengali"
    if "odia" in compact or "oriya" in compact or tokens.intersection({"ori", "ory", "or"}):
        return "Odia"
    if "hindi" in compact or tokens.intersection({"hin", "hi"}):
        return "Hindi"
    return "Other"

def classify_india(info, channels, language_urls, language_ids):
    row, name, info_attrs = channel_record(info, channels)
    key = norm(name)
    base = OVERRIDES.get(key)
    if not base:
        cats = {c.strip() for c in (row.get("categories") or "").lower().replace(";", ",").split(",") if c.strip()}
        if "news" in cats or "legislative" in cats:
            base = "Indian - News"
        elif "religious" in cats:
            base = "Indian - Devotional"
        elif "music" in cats:
            base = "Indian - Music"
        elif cats.intersection({"entertainment", "movies", "series", "comedy", "animation", "culture"}):
            base = "Indian - Entertainment"
        else:
            n = (name or "").lower()
            if any(w in n for w in ("news", "samachar", "khabar", "bulletin")):
                base = "Indian - News"
            elif any(w in n for w in ("bhakti", "devotional", "spiritual", "darshan", "aastha", "satsang", "bhajan", "sanatan")):
                base = "Indian - Devotional"
            elif any(w in n for w in ("music", "songs", "beats", "dhun")):
                base = "Indian - Music"
            elif any(w in n for w in ("movies", "cinema", "entertainment", "serial", "plus", "gold", "classic")):
                base = "Indian - Entertainment"
            else:
                base = "Indian - Others"

    if base in {"Indian - News", "Indian - Entertainment"}:
        return f"{base} / {language_group(info, row, language_urls, language_ids)}"
    return base

def set_group(info, group):
    if re.search(r'group-title="[^"]*"', info):
        return re.sub(r'group-title="[^"]*"', f'group-title="{group}"', info, count=1)
    return info.replace("#EXTINF:", f'#EXTINF:-1 group-title="{group}" ', 1)

def group_sort_key(group):
    if group.startswith("Indian - News / "):
        return (0, LANGUAGE_ORDER.get(group.rsplit(" / ", 1)[-1], 9))
    if group.startswith("Indian - Entertainment / "):
        return (1, LANGUAGE_ORDER.get(group.rsplit(" / ", 1)[-1], 9))
    try:
        return (GROUP_ORDER.index(group), 0)
    except ValueError:
        return (99, 0)

def main():
    channels = load_channels()
    india_entries = parse_m3u(fetch(SOURCES[0][1]))
    all_entries = parse_m3u(fetch(SOURCES[1][1]))
    english_entries = parse_m3u(fetch(SOURCES[2][1]))
    english_urls = {url for _, url in english_entries}
    english_ids = {attrs(info).get("tvg-id", "") for info, _ in english_entries}
    language_urls = {}
    language_ids = {}
    for label, source_url in LANGUAGE_SOURCES.items():
        lang_entries = parse_m3u(fetch(source_url))
        language_urls[label] = {url for _, url in lang_entries}
        language_ids[label] = {attrs(info).get("tvg-id", "") for info, _ in lang_entries if attrs(info).get("tvg-id", "")}

    entries = []
    seen = set()
    counts = Counter()

    for info, url in india_entries:
        if url in seen:
            continue
        seen.add(url)
        group = classify_india(info, channels, language_urls, language_ids)
        entries.append((group, display_name(info), info, url))
        counts[group] += 1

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
        entries.append((group, name, info, url))
        counts[group] += 1

    if not entries:
        raise SystemExit("No playlist entries were fetched; refusing to publish an empty list.")

    # Sort channels A-Z within each category; keep the requested language subgroup order.
    entries.sort(key=lambda item: (group_sort_key(item[0]), (item[1] or "").casefold(), item[3]))

    output = ["#EXTM3U"]
    for group, name, info, url in entries:
        output.extend([set_group(info, group), url])

    with open("master.m3u", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(output) + "\n")

    with open("PLAYLIST-STATUS.md", "w", encoding="utf-8") as f:
        f.write("# India-Global-IPTV playlist status\n\n")
        f.write(f"Generated: {datetime.now(timezone.utc).isoformat()}\n\n")
        f.write(f"Unique stream URLs: {len(seen)}\n\n")
        for group in sorted(counts, key=group_sort_key):
            f.write(f"- {group}: {counts[group]}\n")
        f.write("\n## Classification notes\n")
        f.write("- Indian News and Entertainment channels are split into Bengali, Odia, Hindi and Other language groups.\n")
        f.write("- Channel names are sorted alphabetically (A-Z) within each group.\n")
        f.write("- Other Indian genres remain in their own categories.\n")
        f.write("- International channels are grouped by English vs other languages.\n")
        f.write("- Classification uses IPTV-org metadata and explicit channel-name corrections.\n")
        f.write("- Stream availability, quality, regional access and rights are controlled by stream hosts.\n")

if __name__ == "__main__":
    main()
