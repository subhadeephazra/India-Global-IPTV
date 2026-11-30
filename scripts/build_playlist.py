#!/usr/bin/env python3
"""Build a compact, grouped public IPTV playlist from IPTV-org language/country lists.

This only indexes streams already published by IPTV-org. It does not unlock
paid subscriptions or guarantee that a stream is licensed, available, or HD.
"""
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError
from datetime import datetime, timezone

BASE = "https://iptv-org.github.io/iptv"
SOURCES = [
    # Language lists first so shared streams are filed under the requested language.
    ("Bengali", f"{BASE}/languages/ben.m3u"),
    ("Odia", f"{BASE}/languages/ory.m3u"),
    ("Odia", f"{BASE}/languages/ori.m3u"),
    ("Hindi", f"{BASE}/languages/hin.m3u"),
    ("India • Other", f"{BASE}/countries/in.m3u"),
    ("International • English", f"{BASE}/languages/eng.m3u"),
]

def fetch(url):
    req = Request(url, headers={"User-Agent": "Personal-M3U-Builder/1.0"})
    with urlopen(req, timeout=45) as response:
        return response.read().decode("utf-8-sig", errors="replace")

def parse(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    entries = []
    i = 0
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

def main():
    output = ["#EXTM3U"]
    seen = set()
    totals = {}
    failures = []
    for group, url in SOURCES:
        try:
            entries = parse(fetch(url))
        except (URLError, HTTPError, TimeoutError, OSError) as exc:
            failures.append(f"{group}: {exc}")
            continue
        added = 0
        for info, stream in entries:
            if stream in seen:
                continue
            seen.add(stream)
            # Replace/add group-title so the TV app shows clear language folders.
            import re
            if re.search(r'group-title="[^"]*"', info):
                info = re.sub(r'group-title="[^"]*"', f'group-title="{group}"', info, count=1)
            else:
                info = info.replace("#EXTINF:", f'#EXTINF:-1 group-title="{group}" ', 1)
            output.extend([info, stream])
            added += 1
        totals[group] = totals.get(group, 0) + added

    if len(output) == 1:
        raise SystemExit("No source playlists could be fetched; refusing to publish an empty list.")

    with open("master.m3u", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(output) + "\n")

    with open("PLAYLIST-STATUS.md", "w", encoding="utf-8") as f:
        f.write("# Master IPTV playlist status\n\n")
        f.write(f"Generated: {datetime.now(timezone.utc).isoformat()}\n\n")
        f.write(f"Unique stream URLs: {len(seen)}\n\n")
        for group, count in totals.items():
            f.write(f"- {group}: {count}\n")
        if failures:
            f.write("\n## Sources that could not be fetched\n")
            for failure in failures:
                f.write(f"- {failure}\n")
        f.write("\nSources: IPTV-org public country/language playlists. Stream availability, ")
        f.write("quality, regional access and rights are controlled by the individual broadcasters/stream hosts.\n")

if __name__ == "__main__":
    main()
