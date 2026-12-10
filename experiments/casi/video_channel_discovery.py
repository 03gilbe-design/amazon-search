"""Resume discovery from public upload playlists."""
import argparse
import csv
import json
import re
from pathlib import Path

from amazon_search.video.youtube_data import YouTubeClient

CANDIDATE = re.compile(
    r"\b(?:SAD lamps?|tageslichtlamp\w*|happylight\w*|light therapy lamps?|BOXelite"
    r"|luminoth[e\u00e9]rapie|bright light therapy)\b", re.I
)


def write_json(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--pages", type=int, default=2)
    parser.add_argument("--seed-video", action="append", default=[])
    args = parser.parse_args()
    folder = args.folder
    with (folder / "esplorazione_caricamenti_canali.csv").open(encoding="utf-8-sig", newline="") as source:
        playlists = {r["playlist"]: r["canale"] for r in csv.DictReader(source)}
    checkpoint = folder / "checkpoint_canali.json"
    runs = json.loads(checkpoint.read_text(encoding="utf-8")) if checkpoint.exists() else {}
    playlists.update({playlist: run["canale"] for playlist, run in runs.items()})
    client = YouTubeClient()
    if args.seed_video:
        indexed = {}
        for filename in ("metadata.json", "metadata_video_web.json", "metadata_video_canali.json"):
            path = folder / filename
            if path.exists():
                indexed.update(json.loads(path.read_text(encoding="utf-8")))
        channel_ids = sorted({indexed[i]["snippet"]["channelId"] for i in args.seed_video})
        for start in range(0, len(channel_ids), 50):
            batch = client.request("channels", {
                "part": "snippet,contentDetails", "id": ",".join(channel_ids[start:start + 50])
            })
            for item in batch.get("items", []):
                playlist = item["contentDetails"]["relatedPlaylists"]["uploads"]
                playlists[playlist] = item["snippet"]["title"]
    for playlist, channel in playlists.items():
        run = runs.setdefault(playlist, {"canale": channel, "pages": [], "next": None, "done": False})
        while not run["done"] and len(run["pages"]) < args.pages:
            params = {"part": "snippet,contentDetails", "maxResults": 50, "playlistId": playlist}
            if run["next"]:
                params["pageToken"] = run["next"]
            result = client.request("playlistItems", params)
            run["pages"].append([
                {"id": item["contentDetails"]["videoId"], "titolo": item["snippet"]["title"]}
                for item in result.get("items", []) if item.get("contentDetails", {}).get("videoId")
            ])
            run["next"] = result.get("nextPageToken")
            run["done"] = not run["next"]
            write_json(checkpoint, runs)
    catalog = json.loads((folder / "checkpoint.json").read_text(encoding="utf-8"))
    archive = folder / "metadata_video_canali.json"
    metadata = json.loads(archive.read_text(encoding="utf-8")) if archive.exists() else {}
    known = set(catalog["ids"]) | metadata.keys()
    rows = [(run["canale"], playlist, n, row["id"], row["titolo"])
            for playlist, run in runs.items()
            for n, items in enumerate(run["pages"], 1) for row in items]
    new = sorted({i for _, _, _, i, title in rows if i not in known and CANDIDATE.search(title)})
    for start in range(0, len(new), 50):
        metadata.update({row["id"]: row for row in client.videos(new[start:start + 50])})
        write_json(archive, metadata)
    with (folder / "caricamenti_canali_paginati.csv").open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(["canale", "playlist", "pagina", "id", "titolo", "segnale", "in_catalogo_o_importati"])
        for ch, pl, n, i, title in rows:
            writer.writerow([ch, pl, n, i, title, bool(CANDIDATE.search(title)), i in known or i in metadata])
    print("Titoli:", len(rows), "Pagine:", sum(len(x["pages"]) for x in runs.values()),
          "Nuovi disponibili:", len(set(new) & metadata.keys()))


if __name__ == "__main__":
    main()
