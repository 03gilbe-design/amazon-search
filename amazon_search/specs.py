"""Fetch detailed product specs with persistent disk cache, multithreading, and Rainforest fallback."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path

import httpx

import amazon_search.config  # noqa: F401 — loads keys into env
from amazon_search import quota

CANOPY_BASE = "https://rest.canopyapi.co"
RAINFOREST_BASE = "https://api.rainforestapi.com/request"
TIMEOUT = 15.0
_SPECS_CACHE_DIR = Path.home() / ".amazon_search_cache" / "specs"

_AMAZON_DOMAINS = {
    "IT": "amazon.it", "DE": "amazon.de", "UK": "amazon.co.uk",
    "FR": "amazon.fr", "ES": "amazon.es", "US": "amazon.com",
}


def _cache_file(asin: str, domain: str) -> Path:
    safe_asin = "".join(c for c in asin if c.isalnum())
    return _SPECS_CACHE_DIR / f"{domain.upper()}_{safe_asin}.json"


def _read_cached(asin: str, domain: str) -> dict | None:
    fp = _cache_file(asin, domain)
    if not fp.exists() or fp.stat().st_size < 10:
        return None
    try:
        data = json.loads(fp.read_text(encoding="utf-8"))
        if data.get("specs") or data.get("bullets") or data.get("title"):
            return data
    except Exception:
        pass
    return None


def _write_cached(asin: str, domain: str, entry: dict) -> None:
    if not (entry.get("specs") or entry.get("bullets") or entry.get("title")):
        return  # backstop: never cache empty/failed responses
    try:
        _SPECS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        _cache_file(asin, domain).write_text(
            json.dumps(entry, ensure_ascii=False), encoding="utf-8"
        )
    except Exception:
        pass


def _fetch_canopy(client: httpx.Client, asin: str, domain: str, key: str) -> dict | None:
    if not key or not quota.check_and_increment("canopy"):
        return None
    try:
        resp = client.get(
            f"{CANOPY_BASE}/api/amazon/product",
            params={"asin": asin, "domain": domain},
            headers={"API-KEY": key},
        )
        resp.raise_for_status()
        data = resp.json()
        product = data.get("data", {}).get("amazonProduct") or data.get("amazonProduct") or {}
        raw_specs = product.get("technicalSpecifications") or []
        specs = {
            s["name"]: s["value"]
            for s in raw_specs
            if isinstance(s, dict) and s.get("name") and s.get("value")
        }
        entry = {
            "title": product.get("title") or "",
            "bullets": product.get("featureBullets") or [],
            "specs": specs,
            "in_stock": bool(product.get("isInStock", True)),
            "brand": product.get("brand"),
        }
        if entry["specs"] or entry["bullets"] or entry["title"]:
            return entry
        quota.decrement("canopy")
        return None
    except Exception:
        quota.decrement("canopy")
        return None


def _fetch_rainforest(client: httpx.Client, asin: str, domain: str, key: str) -> dict | None:
    if not key or not quota.check_and_increment("rainforest"):
        return None
    amz_domain = _AMAZON_DOMAINS.get(domain.upper(), f"amazon.{domain.lower()}")
    try:
        resp = client.get(
            RAINFOREST_BASE,
            params={"api_key": key, "type": "product", "amazon_domain": amz_domain, "asin": asin},
        )
        resp.raise_for_status()
        product = resp.json().get("product") or {}
        raw_specs = product.get("specifications") or []
        specs = {
            s["name"]: s["value"]
            for s in raw_specs
            if isinstance(s, dict) and s.get("name") and s.get("value")
        }
        entry = {
            "title": product.get("title") or "",
            "bullets": product.get("feature_bullets") or [],
            "specs": specs,
            "in_stock": bool(product.get("buybox_winner", {}).get("availability", {}).get("raw", True)),
            "brand": product.get("brand"),
        }
        if entry["specs"] or entry["bullets"] or entry["title"]:
            return entry
        quota.decrement("rainforest")
        return None
    except Exception:
        quota.decrement("rainforest")
        return None


def fetch_specs(asins: list[str], domain: str = "IT") -> dict[str, dict]:
    """Returns dict: asin -> {title, bullets, specs, in_stock, brand}.

    1. Instant disk cache lookup (0 credits, <1ms).
    2. Parallel HTTP fetch across uncached ASINs (Canopy -> Rainforest fallback).
    """
    unique_asins = list(dict.fromkeys(a for a in asins if a))
    if not unique_asins:
        return {}

    results: dict[str, dict] = {}
    missing: list[str] = []
    for asin in unique_asins:
        cached = _read_cached(asin, domain)
        if cached is not None:
            results[asin] = cached
        else:
            missing.append(asin)

    if not missing:
        return results

    canopy_key = os.environ.get("CANOPY_KEY", "")
    rainforest_key = os.environ.get("RAINFORESTAPI_KEY", "")
    if not canopy_key and not rainforest_key:
        print("⚠ Né CANOPY_KEY né RAINFORESTAPI_KEY disponibili — specs saltate")
        return results

    def _worker(client: httpx.Client, asin: str) -> tuple[str, dict]:
        entry = _fetch_canopy(client, asin, domain, canopy_key)
        if entry is None:
            entry = _fetch_rainforest(client, asin, domain, rainforest_key)
        if entry is not None:
            _write_cached(asin, domain, entry)
            return asin, entry
        return asin, {"title": "", "bullets": [], "specs": {}, "in_stock": True, "brand": None}

    workers = min(6, len(missing))
    with httpx.Client(timeout=TIMEOUT) as client:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futures = [ex.submit(_worker, client, a) for a in missing]
            for fut in as_completed(futures):
                asin, entry = fut.result()
                results[asin] = entry

    return results
