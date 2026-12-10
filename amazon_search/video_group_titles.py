"""Group unresolved YouTube videos by shared title phrases for batch review."""
import argparse
import csv
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

GENERIC = frozenset("the of for this that how with from what best new review video you your and is short shorts".split())


def phrases(title):
    words = re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", title).casefold())
    for width in (2, 3):
        for start in range(len(words) - width + 1):
            chunk = words[start:start + width]
            if all(word not in GENERIC and len(word) > 2 for word in chunk):
                yield " ".join(chunk)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    with (folder / "coda_video.csv").open(encoding="utf-8-sig", newline="") as source:
        rows = {r["id"]: r for r in csv.DictReader(source) if r["passo"] == "campione_metadati"}
    groups = defaultdict(set)
    for video_id, row in rows.items():
        for phrase in phrases(row["titolo"]):
            groups[phrase].add(video_id)
    remaining = set(rows)
    with (folder / "gruppi_ambigui_titoli.csv").open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(["gruppo", "dimensione", "id", "titolo", "url"])
        while groups:
            phrase = min(groups, key=lambda x: (-len(groups[x] & remaining), -len(x.split()), x))
            ids = groups.pop(phrase) & remaining
            if len(ids) < 3:
                break
            for i in sorted(ids):
                writer.writerow([phrase, len(ids), i, rows[i]["titolo"], rows[i]["url"]])
            remaining.difference_update(ids)
    print(f"Raggruppati: {len(rows)-len(remaining)} / {len(rows)}")


if __name__ == "__main__":
    main()
