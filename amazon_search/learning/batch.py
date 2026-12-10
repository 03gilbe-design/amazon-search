"""Checkpointed local extraction; errors never destroy or skip source records silently."""
from __future__ import annotations

from .store import LearningStore


def classify_pending_products(store: LearningStore, dataset_id: str, extractor,
                              *, model_id: str, limit: int = 0) -> dict:
    rows = store.pending_products(dataset_id,model_id=model_id,limit=limit)
    counts = {"attempted":0,"classified":0,"failed":0}
    failures = []
    for row in rows:
        counts["attempted"] += 1
        try:
            result = extractor.classify_product(row["title"],row["description"])
            store.add_role_prediction(row["record_id"],result,model_id=model_id)
            counts["classified"] += 1
        except Exception as exc:
            counts["failed"] += 1
            failures.append({"record_id":row["record_id"],"error_type":type(exc).__name__})
    counts["failures"] = failures
    counts["model_id"] = model_id
    return counts


def extract_pending_reviews(store: LearningStore, dataset_id: str, extractor,
                            *, model_id: str, extractor_version: str,
                            limit: int = 0, retry_failed: bool = False) -> dict:
    rows = store.pending_reviews(dataset_id,model_id=model_id,
                                 extractor_version=extractor_version,limit=limit,
                                 retry_failed=retry_failed)
    counts = {"attempted":0,"claims":0,"relations":0,"empty":0,"failed":0}
    failures = []
    for row in rows:
        counts["attempted"] += 1
        try:
            extracted = extractor.extract(row["text"],row["category"])
            if not extracted["claims"]:
                counts["empty"] += 1
            c, r = store.add_extraction(row["record_id"],dataset_id,extracted,
                model_id=model_id,extractor_version=extractor_version,
                source_quality={"kind":"customer_review", "historical":True,
                                "gold_verified":False})
            counts["claims"] += c; counts["relations"] += r
        except Exception as exc:
            counts["failed"] += 1
            store.mark_extraction_failed(row["record_id"],dataset_id,model_id=model_id,
                extractor_version=extractor_version,error_type=type(exc).__name__)
            failures.append({"record_id":row["record_id"],"error_type":type(exc).__name__})
    counts["failures"] = failures
    counts["model_id"] = model_id
    counts["extractor_version"] = extractor_version
    return counts
