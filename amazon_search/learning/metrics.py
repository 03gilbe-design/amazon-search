"""Separate document frequency, scenario importance, review sentiment and evidence quality."""
from __future__ import annotations

from collections import defaultdict


def aggregate_claims(claims: list[dict], *, eligible_documents: int,
                     document_weights: dict[str, float] | None = None) -> list[dict]:
    """Aggregate without converting mention frequency into importance or quality.

    Importance exists only when extraction supplies severity and scenario relevance.
    Evidence quality is reported as coverage of provenance metadata, not a product score.
    """
    if eligible_documents < 0:
        raise ValueError("eligible_documents must be non-negative")
    weights = document_weights or {}
    grouped = defaultdict(list)
    for c in claims:
        criterion = str(c.get("atom") or "").strip()
        doc = str(c.get("review_record_id") or c.get("source_id") or "").strip()
        if criterion and doc:
            grouped[criterion.casefold()].append(c)
    output = []
    for key, rows in sorted(grouped.items()):
        by_doc = {}
        for row in rows:
            by_doc.setdefault(str(row.get("review_record_id") or row.get("source_id")), row)
        docs = list(by_doc)
        mention_count = len(docs)
        weighted_mentions = sum(max(0.0, float(weights.get(doc, 1.0))) for doc in docs)
        weight_total = sum(max(0.0, float(w)) for w in weights.values()) if weights else float(eligible_documents)
        importance_values = []
        for row in by_doc.values():
            sev, rel = row.get("severity_1_to_5"), row.get("scenario_relevance_0_to_1")
            if type(sev) is int and 1 <= sev <= 5 and type(rel) in (int, float) and 0 <= rel <= 1:
                importance_values.append((sev / 5.0) * rel)
        sentiments = {s: sum(1 for r in by_doc.values() if r.get("polarity") == s)
                      for s in ("positive", "negative", "mixed", "neutral", "unknown")}
        provenance_n = sum(1 for r in by_doc.values() if r.get("source_type") or r.get("source_id"))
        output.append({
            "criterion": key,
            "mention_count_distinct_documents": mention_count,
            "mention_frequency_unweighted": mention_count / eligible_documents if eligible_documents else None,
            "mention_frequency_sampling_weighted": weighted_mentions / weight_total if weight_total else None,
            "importance_scenario_mean": sum(importance_values) / len(importance_values) if importance_values else None,
            "importance_observed_n": len(importance_values),
            "product_claim_sentiment_counts": sentiments,
            "evidence_provenance_coverage": provenance_n / mention_count if mention_count else None,
            "mention_frequency_is_importance": False,
        })
    return output


def rating_summary(rows: list[dict]) -> dict:
    """Expose customer star ratings separately; never label them technical quality."""
    values = []
    for row in rows:
        try:
            v = float(row.get("rating"))
            if 1 <= v <= 5:
                values.append(v)
        except (TypeError, ValueError):
            continue
    return {"customer_rating_mean": sum(values) / len(values) if values else None,
            "customer_rating_n": len(values), "interpretation": "customer opinions; not technical performance"}


def ratings_by_product(rows: list[dict]) -> list[dict]:
    grouped = defaultdict(list)
    for row in rows:
        asin = str(row.get("asin") or "unresolved")
        try:
            value = float(row.get("rating"))
            if 1 <= value <= 5: grouped[asin].append(value)
        except (TypeError, ValueError):
            pass
    return [{"asin": asin, "customer_rating_mean": sum(v)/len(v), "n": len(v),
             "interpretation": "customer opinions; not technical performance"}
            for asin,v in sorted(grouped.items())]


def categorical_metrics(gold: list[str], predicted: list[str]) -> dict:
    if len(gold) != len(predicted):
        raise ValueError("gold e predicted devono avere la stessa lunghezza")
    if not gold:
        return {"n":0,"accuracy":None,"macro_f1":None,"confusion":{}}
    labels=sorted(set(gold)|set(predicted)); confusion={g:{p:0 for p in labels} for g in labels}
    for g,p in zip(gold,predicted): confusion[g][p]+=1
    f1=[]
    for label in labels:
        tp=confusion[label][label]
        fp=sum(confusion[g][label] for g in labels if g!=label)
        fn=sum(confusion[label][p] for p in labels if p!=label)
        denom=2*tp+fp+fn
        f1.append((2*tp/denom) if denom else 0.0)
    return {"n":len(gold),"accuracy":sum(g==p for g,p in zip(gold,predicted))/len(gold),
            "macro_f1":sum(f1)/len(f1),"confusion":confusion}
