"""Export discovery provenance and rank the unresolved queue offline."""
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    state = json.loads((folder / "checkpoint.json").read_text(encoding="utf-8"))
    origins = defaultdict(dict)
    for query, run in state["query"].items():
        for number, page in enumerate(run["pages"], 1):
            for video_id in page["ids"]:
                origins[video_id].setdefault(query, number)
    with (folder / "coda_video.csv").open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    catalog_ids = {row["id"] for row in rows}
    if catalog_ids != set(state["ids"]) or len(rows) != len(catalog_ids) or not origins.keys() <= catalog_ids:
        raise ValueError("Catalogo e checkpoint non allineati")
    web_ids = set(state.get("web_ids", []))
    channel_ids = set(state.get("channel_ids", []))
    rows.sort(key=lambda row: (row["passo"] != "campione_metadati",
                               -len(origins[row["id"]]), row["id"]))
    output = folder / "provenienza_video.csv"
    temporary = output.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=[*rows[0], "numero_query", "query_e_prima_pagina", "fonte_web", "fonte_canale"])
        writer.writeheader()
        for row in rows:
            queries = origins[row["id"]]
            writer.writerow({**row, "numero_query": len(queries), "fonte_web": row["id"] in web_ids,
                             "fonte_canale": row["id"] in channel_ids,
                             "query_e_prima_pagina": json.dumps(queries, ensure_ascii=False)})
    temporary.replace(output)


if __name__ == "__main__":
    main()
