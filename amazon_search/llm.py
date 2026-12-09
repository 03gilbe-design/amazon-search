"""LLM layer for Amazon search analysis.

Uses persistent HTTP keep-alive and rotates across 10+ Groq keys (openai/gpt-oss-20b, ~0.2-0.4s)
with auto-discovery fallback if a provider retires a model ID.
"""
from __future__ import annotations

import json
import os
import re

import httpx

import amazon_search.config  # noqa: F401 — ensure all keys loaded

TIMEOUT = 6.0
_DEAD_KEYS: set[str] = set()
_CLIENT = httpx.Client(timeout=TIMEOUT)

# Provider configs: (env_key_name, base_url, model, max_tokens_param, extra_body)
_GROQ_EXTRA = {"reasoning_effort": "low"}
_PROVIDERS = [
    ("GROQ_KEY",       "https://api.groq.com/openai/v1", "openai/gpt-oss-20b", "max_completion_tokens", _GROQ_EXTRA),
    ("GROQ_KEY2",      "https://api.groq.com/openai/v1", "openai/gpt-oss-20b", "max_completion_tokens", _GROQ_EXTRA),
    ("GROQ_KEY3",      "https://api.groq.com/openai/v1", "openai/gpt-oss-20b", "max_completion_tokens", _GROQ_EXTRA),
    ("GROQ_KEY4",      "https://api.groq.com/openai/v1", "openai/gpt-oss-20b", "max_completion_tokens", _GROQ_EXTRA),
    ("GROQ_API_KEY2",  "https://api.groq.com/openai/v1", "openai/gpt-oss-20b", "max_completion_tokens", _GROQ_EXTRA),
    ("GROQ_API_KEY3",  "https://api.groq.com/openai/v1", "openai/gpt-oss-20b", "max_completion_tokens", _GROQ_EXTRA),
    ("GROQ_API_KEY4",  "https://api.groq.com/openai/v1", "openai/gpt-oss-20b", "max_completion_tokens", _GROQ_EXTRA),
    ("GROQ_API_KEY5",  "https://api.groq.com/openai/v1", "openai/gpt-oss-20b", "max_completion_tokens", _GROQ_EXTRA),
    ("GROQ_API_KEY6",  "https://api.groq.com/openai/v1", "openai/gpt-oss-20b", "max_completion_tokens", _GROQ_EXTRA),
    ("GROQ_API_KEY7",  "https://api.groq.com/openai/v1", "openai/gpt-oss-20b", "max_completion_tokens", _GROQ_EXTRA),
    ("CEREBRAS_KEY2",  "https://api.cerebras.ai/v1", "gpt-oss-120b", "max_completion_tokens", _GROQ_EXTRA),
    ("CEREBRAS_KEY3",  "https://api.cerebras.ai/v1", "gpt-oss-120b", "max_completion_tokens", _GROQ_EXTRA),
    ("OPENROUTER_KEY",  "https://openrouter.ai/api/v1", "openai/gpt-oss-20b:free", "max_tokens", {}),
    ("OPENROUTER_KEY2", "https://openrouter.ai/api/v1", "openai/gpt-oss-20b:free", "max_tokens", {}),
    ("OPENROUTER_KEY3", "https://openrouter.ai/api/v1", "openai/gpt-oss-20b:free", "max_tokens", {}),
]

_DISCOVERED_MODEL: dict[str, str] = {}


def _load_key(key_name: str) -> str:
    return os.environ.get(key_name, "")


def _clean_reply(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL).strip()


def _discover_chat_model(base_url: str, key: str) -> str:
    if base_url in _DISCOVERED_MODEL:
        return _DISCOVERED_MODEL[base_url]
    r = _CLIENT.get(f"{base_url}/models", headers={"Authorization": f"Bearer {key}"})
    r.raise_for_status()
    skip = ("whisper", "guard", "orpheus", "embed", "tts", "safeguard")
    for m in r.json().get("data") or []:
        mid = m.get("id", "")
        if mid and not any(s in mid.lower() for s in skip):
            _DISCOVERED_MODEL[base_url] = mid
            return mid
    return ""


def _call_provider(key_name: str, base_url: str, model: str, max_tok_param: str,
                   extra_body: dict, prompt: str) -> str:
    key = _load_key(key_name)
    if not key:
        raise ValueError(f"Key {key_name} not available")

    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    if "openrouter" in base_url:
        headers["HTTP-Referer"] = "https://termux.local"

    use_model = _DISCOVERED_MODEL.get(base_url, model)
    payload = {
        "model": use_model,
        "messages": [{"role": "user", "content": prompt}],
        max_tok_param: 350,
        "temperature": 0.2,
        **extra_body,
    }
    resp = _CLIENT.post(f"{base_url}/chat/completions", headers=headers, json=payload)
    if resp.status_code == 404:
        alt = _discover_chat_model(base_url, key)
        if alt and alt != use_model:
            payload["model"] = alt
            payload.pop("reasoning_effort", None)
            resp = _CLIENT.post(f"{base_url}/chat/completions", headers=headers, json=payload)
    resp.raise_for_status()
    content = resp.json()["choices"][0]["message"].get("content") or ""
    return _clean_reply(content)


def _llm(prompt: str) -> str:
    """Try providers in order, skip and remember rate-limited/dead keys in-process."""
    for key_name, base_url, model, max_tok_param, extra_body in _PROVIDERS:
        if key_name in _DEAD_KEYS or not _load_key(key_name):
            continue
        try:
            out = _call_provider(key_name, base_url, model, max_tok_param, extra_body, prompt)
            if out:
                return out
        except Exception:
            _DEAD_KEYS.add(key_name)
            continue
    return ""


def compare_products(products: list, query: str) -> str:
    """1-3 sentence Italian recommendation. Returns '' on failure."""
    if not products:
        return ""

    items = []
    for p in products[:8]:
        entry = {
            "titolo": p.title[:70],
            "prezzo": p.price_str or "N/D",
            "stelle": p.stars,
            "recensioni": p.reviews,
            "prime": p.prime,
        }
        if p.specs:
            entry["specs"] = dict(list(p.specs.items())[:6])
        if p.bullets:
            entry["features"] = p.bullets[:3]
        items.append(entry)

    prompt = (
        f"Sei un esperto acquisti Amazon.it. Cerca: '{query}'.\n"
        f"Analizza questi prodotti e in 1-2 frasi italiane consiglia il migliore "
        f"(nomina il prodotto esatto). Considera prezzo/qualità, stelle, specifiche.\n\n"
        f"Prodotti:\n{json.dumps(items, ensure_ascii=False)}"
    )
    return _llm(prompt)


def ai_rank(products: list, query: str, budget: float | None = None) -> list:
    """Ask LLM to rank products. Returns reordered list (best first).
    Falls back to original order if LLM unavailable.
    """
    if len(products) <= 1:
        return products

    items_summary = []
    for i, p in enumerate(products):
        items_summary.append({
            "idx": i,
            "titolo": p.title[:60],
            "prezzo_eur": p.price,
            "stelle": p.stars,
            "recensioni": p.reviews,
        })

    budget_str = f" Budget max: €{budget}." if budget else ""
    prompt = (
        f"Cerca: '{query}'.{budget_str}\n"
        f"Ordina questi prodotti dal migliore al peggiore per rapporto qualità/prezzo.\n"
        f"Rispondi SOLO con una lista di numeri idx separati da virgola, es: 3,0,5,1,2\n\n"
        f"Prodotti:\n{json.dumps(items_summary, ensure_ascii=False)}"
    )

    result = _llm(prompt)
    if not result:
        return products

    try:
        order = [int(x) for x in re.findall(r"\d+", result)]
        seen = set()
        reordered = []
        for idx in order:
            if 0 <= idx < len(products) and idx not in seen:
                reordered.append(products[idx])
                seen.add(idx)
        for i, p in enumerate(products):
            if i not in seen:
                reordered.append(p)
        return reordered if seen else products
    except Exception:
        return products
