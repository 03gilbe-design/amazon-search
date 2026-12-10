"""Compare independent JSONL video labels with reviewed reference topics."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path

TOPICS = dict(bianca="luce_bianca", rossa="luce_rossa_NIR", altro="altro")
VALID = frozenset((*TOPICS.values(), "misto", "sveglia_luminosa", "indeterminato"))


def compare(reference, predictions):
    seen = set()
    matrix = Counter()
    disagreements = []
    for row in predictions:
        video_id, topic = row["id"], row["tema"]
        if video_id not in reference or video_id in seen or topic not in VALID:
            raise ValueError(f"ID estraneo/duplicato o tema non valido: {video_id!r}")
        seen.add(video_id)
        expected = reference[video_id]
        matrix[expected, topic] += 1
        if topic != expected:
            disagreements.append({"id": video_id, "riferimento": expected, "gpt": topic})
    return {
        "valutati": len(seen),
        "mancanti": sorted(reference.keys() - seen),
        "accordi": sum(n for (expected, actual), n in matrix.items() if expected == actual),
        "matrice": [{"riferimento": a, "gpt": b, "n": n} for (a, b), n in sorted(matrix.items())],
        "disaccordi": disagreements,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("predictions", type=Path)
    args = parser.parse_args()
    with args.reference.open(encoding="utf-8-sig", newline="") as source:
        reference = {row["id"]: TOPICS[row["etichetta"]] for row in csv.DictReader(source)}
    with args.predictions.open(encoding="utf-8-sig") as source:
        result = compare(reference, (json.loads(line) for line in source if line.strip()))
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
