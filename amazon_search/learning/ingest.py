"""Streaming local import for JSONL, CSV and Parquet without editing source files."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Iterator

from .store import LearningStore


def file_sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def iter_records(path: str | Path, *, batch_size: int = 2048) -> Iterator[dict]:
    path = Path(path)
    suffix = path.suffix.casefold()
    if suffix in {".jsonl", ".ndjson"}:
        with path.open(encoding="utf-8-sig") as f:
            for line in f:
                if line.strip():
                    value = json.loads(line)
                    if isinstance(value, dict): yield value
    elif suffix == ".json":
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(value, list): yield from (x for x in value if isinstance(x, dict))
        elif isinstance(value, dict): yield value
        else: raise ValueError("JSON deve contenere oggetto o lista")
    elif suffix == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as f:
            yield from csv.DictReader(f)
    elif suffix in {".parquet", ".pq"}:
        try:
            import pyarrow.parquet as pq
        except ImportError as exc:
            raise RuntimeError("Leggere Parquet richiede pyarrow; disponibile nei kernel Kaggle") from exc
        parquet = pq.ParquetFile(path)
        for batch in parquet.iter_batches(batch_size=batch_size):
            yield from batch.to_pylist()
    else:
        raise ValueError(f"Formato non supportato: {suffix}")


def ingest_file(path: str | Path, store: LearningStore, *, dataset_id: str,
                source_name: str, source_version: str, evidence_period: str,
                category: str, record_kind: str, sampling_design: str,
                snapshot_date: str | None = None, source_uri: str | None = None,
                license_note: str | None = None, max_rows: int | None = None,
                sample_weight: float = 1.0, batch_size: int = 500) -> dict:
    path = Path(path)
    digest = file_sha256(path)
    store.register_dataset(dataset_id, source_name=source_name, source_version=source_version,
        evidence_period=evidence_period, category=category, sampling_design=sampling_design,
        snapshot_date=snapshot_date, source_uri=source_uri or str(path), source_sha256=digest,
        license_note=license_note)
    if record_kind not in {"product", "review"}:
        raise ValueError("record_kind deve essere product o review; offers vanno aggiunte con observed_at")
    if batch_size < 1:
        raise ValueError("batch_size deve essere positivo")
    n = 0
    batch = []
    def flush():
        if not batch: return
        if record_kind == "product":
            store.add_products_batch(dataset_id, [(row,source_id) for row,source_id in batch])
        else:
            store.add_reviews_batch(dataset_id, [(row,source_id,sample_weight) for row,source_id in batch])
        batch.clear()
    for i, row in enumerate(iter_records(path)):
        if max_rows is not None and n >= max_rows: break
        row = dict(row); row.setdefault("category", category)
        source_row_id = f"{path.name}:{digest[:16]}:{i}"
        batch.append((row,source_row_id))
        n += 1
        if len(batch) >= batch_size: flush()
    flush()
    return {"dataset_id":dataset_id,"source_path":str(path),"source_sha256":digest,
            "record_kind":record_kind,"rows_seen":n,"max_rows":max_rows,
            "source_modified_utc":__import__("datetime").datetime.fromtimestamp(
                path.stat().st_mtime,__import__("datetime").timezone.utc).isoformat()}
