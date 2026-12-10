"""Reproducible, popularity-stratified product sampling with inclusion weights."""
from __future__ import annotations

import math
import random
from collections import defaultdict


def _popularity_bucket(value: object, max_bucket: int = 4) -> int:
    try:
        n = max(0, int(value or 0))
    except (TypeError, ValueError):
        return -1
    # Log bands keep a few viral products from defining every stratum.
    return min(max_bucket, int(math.log10(n + 1)))


def stratified_product_sample(products: list[dict], sample_size: int, *, seed: int = 17) -> list[dict]:
    """Sample across category × popularity band × rating band, not top sellers.

    Allocates roughly equal slots among popularity strata within each category.
    `sample_weight` is inverse inclusion probability for population summaries.
    Original product rows are copied, not edited.
    """
    if sample_size < 0:
        raise ValueError("sample_size must be non-negative")
    if sample_size == 0 or not products:
        return []
    rng = random.Random(seed)
    strata: dict[tuple, list[dict]] = defaultdict(list)
    for p in products:
        try:
            rating = float(p.get("average_rating"))
            rating_band = "low" if rating < 3 else "mid" if rating < 4 else "high"
        except (TypeError, ValueError):
            rating_band = "unknown"
        key = (str(p.get("category") or "unknown"), _popularity_bucket(p.get("rating_number")), rating_band)
        strata[key].append(p)
    keys = sorted(strata)
    sample_size = min(sample_size, len(products))
    # Reserve one slot per stratum while budget allows, then distribute remaining
    # slots by largest residual; this prevents a single popularity band dominating.
    alloc = {k: 0 for k in keys}
    for i in range(sample_size):
        eligible = [k for k in keys if alloc[k] < len(strata[k])]
        k = min(eligible, key=lambda x: (alloc[x], len(strata[x]), x))
        alloc[k] += 1
    selected = []
    for k in keys:
        pool = list(strata[k]); rng.shuffle(pool)
        take = alloc[k]
        if not take:
            continue
        weight = len(pool) / take
        for p in pool[:take]:
            selected.append({**p, "sample_stratum": list(k),
                             "inclusion_probability": take / len(pool),
                             "sample_weight": weight, "sample_seed": seed})
    rng.shuffle(selected)
    return selected
