"""Validate returned blind-review batches and save them as external opinions."""
import argparse
import json
from pathlib import Path
from zipfile import ZipFile

from amazon_search.video.video_compare_labels import VALID

FIELDS = {"id", "tema", "tipo", "rilevanza", "fase_evidenza", "motivazione", "verifica_successiva"}


def ingest(allowed, previous, incoming):
    result = previous.copy()
    seen = set()
    for row in incoming:
        if not isinstance(row, dict) or not FIELDS <= row.keys():
            raise ValueError("La risposta deve avere tutti i campi richiesti")
        if any(not isinstance(row[field], str) for field in FIELDS):
            raise ValueError("I campi della risposta devono essere testuali")
        item = {field: row[field].strip() for field in sorted(FIELDS)}
        video_id = item["id"]
        if video_id not in allowed or video_id in seen:
            raise ValueError(f"ID estraneo o duplicato nel lotto: {video_id!r}")
        if item["tema"] not in VALID or not item["motivazione"]:
            raise ValueError(f"Tema o motivazione non validi: {video_id!r}")
        if video_id in result and result[video_id] != item:
            raise ValueError(f"Risposta precedente diversa: {video_id!r}")
        seen.add(video_id)
        result[video_id] = item
    return result, sorted(allowed - seen)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("batch")
    parser.add_argument("response", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with ZipFile(args.archive) as archive:
        allowed = {json.loads(line)["id"] for line in archive.read(args.batch).splitlines() if line.strip()}
    if not allowed:
        raise ValueError("Lotto vuoto")
    existing = json.loads(args.output.read_text(encoding="utf-8")) if args.output.exists() else {}
    with args.response.open(encoding="utf-8-sig") as source:
        result, missing = ingest(allowed, existing, (json.loads(line) for line in source if line.strip()))
    temp = args.output.with_name(args.output.name + ".tmp")
    temp.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(args.output)
    print(json.dumps({"nel_lotto": len(allowed), "ricevuti": len(allowed) - len(missing),
                      "mancanti": missing, "opinioni_esterne_totali": len(result)}))


if __name__ == "__main__":
    main()
