# -*- coding: utf-8 -*-
"""Arricchimento dati prodotto da fonti ONLINE, con i NOSTRI tool (no WebSearch/WebFetch nativi).

Pipeline (metodo albero applicato ai nostri strumenti):
  topic + intento -> Groq genera ALBERO query (temp 0, ripetibile)
                  -> Tavily cerca (web, API nostra)  [+ Firecrawl per scrape mirato]
                  -> Groq ESTRAE i campi struttura citando la frase-fonte (anti-invenzione)
                  -> merge coi dati Amazon

Key in ~/.tiktok_keys (GROQ_KEY..4, TAVILY_KEY..4) e ~/.env (FIRECRAWL_*). Rotazione su 429.
"""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
import itertools
import json
import os
import re
import threading
import time
from pathlib import Path

import httpx

# ---------- key loading ----------
def _load_keys() -> dict:
    keys = {}
    for fn in (Path.home() / ".tiktok_keys", Path.home() / ".env"):
        try:
            for line in fn.read_text(encoding="utf-8").splitlines():
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.split("=", 1)
                    keys[k.strip()] = v.strip().strip('"').strip("'")
        except Exception:
            pass
    return keys

_K = _load_keys()
_GROQ = []
for _gn in ("GROQ_KEY", "GROQ_KEY2", "GROQ_KEY3", "GROQ_KEY4",
            "GROQ_API_KEY", "GROQ_API_KEY2", "GROQ_API_KEY3",
            "GROQ_API_KEY4", "GROQ_API_KEY5", "GROQ_API_KEY6", "GROQ_API_KEY7"):
    if _K.get(_gn) and _K[_gn] not in _GROQ:
        _GROQ.append(_K[_gn])
_TAVILY = [_K[k] for k in ("TAVILY_KEY", "TAVILY_KEY2", "TAVILY_KEY3", "TAVILY_KEY4") if _K.get(k)]
_FIRECRAWL = [_K[k] for k in ("FIRECRAWL_API_KEY", "FIRECRAWL_KEY2", "FIRECRAWL_KEY3") if _K.get(k)]
_SUPADATA = _K.get("SUPADATA_KEY", "")

GROQ_MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]
_TAV_LOCK = threading.Lock()
_TAV_CYCLE = itertools.cycle(_TAVILY) if _TAVILY else None


# ---------- Groq (con rotazione su 10 key e modelli attivi 120B/20B) ----------
def groq_chat(prompt: str, *, system: str = "", json_mode: bool = False,
              temperature: float = 0.0, max_tokens: int = 1200) -> str:
    msgs = ([{"role": "system", "content": system}] if system else []) + \
           [{"role": "user", "content": prompt}]
    last = ""
    for key in _GROQ or [""]:
        for model in GROQ_MODELS:
            body = {
                "model": model,
                "messages": msgs,
                "temperature": temperature,
                "max_completion_tokens": max_tokens,
                "reasoning_effort": "low",
            }
            if json_mode:
                body["response_format"] = {"type": "json_object"}
            try:
                r = httpx.post("https://api.groq.com/openai/v1/chat/completions",
                               headers={"Authorization": f"Bearer {key}"},
                               json=body, timeout=30)
                if r.status_code == 200:
                    return r.json()["choices"][0]["message"].get("content") or ""
                last = f"{r.status_code}:{r.text[:100]}"
                if r.status_code == 404:
                    continue  # prova prossimo modello
                if r.status_code in (429, 401, 403):
                    break  # prova prossima key
            except Exception as e:
                last = str(e)
                break
    raise RuntimeError(f"groq fallito: {last}")


def _json_loads_loose(s: str):
    """Estrae il primo blocco JSON da un testo (Groq a volte aggiunge prosa)."""
    s = s.strip()
    try:
        return json.loads(s)
    except Exception:
        m = re.search(r"[\[{].*[\]}]", s, re.S)
        if m:
            return json.loads(m.group(0))
        raise


# ---------- albero query ----------
def query_tree(topic: str, intent: str, n: int = 6, *, lang: str = "en") -> list[str]:
    """Groq genera n query mirate per cercare `intent` su `topic`. Ripetibile (temp 0)."""
    sys = ("Sei un esperto di ricerca prodotti. Genera query di ricerca web mirate, "
           "specifiche e DIVERSE tra loro (angoli diversi), per trovare l'informazione richiesta. "
           "Rispondi SOLO con JSON: {\"queries\": [\"...\", ...]}.")
    p = (f"Prodotto/tema: {topic}\nInformazione da trovare: {intent}\n"
         f"Lingua query preferita: {lang}. Numero query: {n}. "
         f"Includi termini tecnici e siti utili (recensioni, schede ufficiali, youtube).")
    out = groq_chat(p, system=sys, json_mode=True, temperature=0.0)
    try:
        data = _json_loads_loose(out)
        qs = data.get("queries") or []
        return [q for q in qs if isinstance(q, str)][:n]
    except Exception:
        return []


# ---------- Tavily (ricerca web parallela con round-robin sulle 4 key) ----------
def tavily_search(query: str, *, max_results: int = 5, depth: str = "basic") -> list[dict]:
    if not _TAVILY:
        return []
    for _ in range(len(_TAVILY)):
        with _TAV_LOCK:
            key = next(_TAV_CYCLE)
        try:
            r = httpx.post("https://api.tavily.com/search",
                           json={"api_key": key, "query": query, "max_results": max_results,
                                 "search_depth": depth, "include_answer": False},
                           timeout=20)
            if r.status_code == 200:
                return r.json().get("results", [])
        except Exception:
            continue
    return []


def text_ok(text: str, *, min_len: int = 500) -> bool:
    """LESSONS #5: HTTP 200 non basta — PDF binari e garbage passano come 'testo'.
    Vero testo = abbastanza lungo E in maggioranza caratteri stampabili."""
    t = (text or "").strip()
    if len(t) < min_len:
        return False
    sample = t[:2000]
    printable = sum(1 for ch in sample if ch.isprintable() or ch in "\n\t")
    return printable / len(sample) > 0.9


# ---------- Firecrawl (scrape mirato in markdown) ----------
def firecrawl_scrape(url: str, *, timeout: float = 60.0) -> str:
    for key in _FIRECRAWL or [""]:
        try:
            r = httpx.post("https://api.firecrawl.dev/v1/scrape",
                           headers={"Authorization": f"Bearer {key}"},
                           json={"url": url, "formats": ["markdown"]}, timeout=timeout)
            if r.status_code == 200:
                md = r.json().get("data", {}).get("markdown", "") or ""
                return md if text_ok(md, min_len=200) else ""
            if r.status_code in (429, 401, 402):
                continue
        except Exception:
            continue
    return ""


# ---------- YouTube transcript (Supadata) ----------
def youtube_transcript(url_or_id: str, *, timeout: float = 45.0) -> str:
    """Trascrizione di un video YouTube (testo). Vuoto se fallisce."""
    if not _SUPADATA:
        return ""
    try:
        r = httpx.get("https://api.supadata.ai/v1/youtube/transcript",
                      params={"url": url_or_id, "text": "true"},
                      headers={"x-api-key": _SUPADATA}, timeout=timeout)
        if r.status_code == 200:
            try:
                j = r.json()
                return j.get("content") or j.get("text") or (r.text if isinstance(r.text, str) else "")
            except Exception:
                return r.text
    except Exception:
        pass
    return ""


def _yt_id(url: str) -> str | None:
    m = re.search(r"(?:v=|youtu\.be/|/watch\?v=)([A-Za-z0-9_-]{11})", url or "")
    return m.group(1) if m else None


# ---------- estrazione campi (anti-invenzione: cita la fonte) ----------
def extract_fields(text: str, fields: list[str], *, context: str = "") -> dict:
    """Groq estrae i campi richiesti dal testo. Ogni campo: {value, source_quote}.
    value=null se non trovato (NIENTE invenzioni)."""
    sys = ("Estrai SOLO dati presenti nel testo. Per ogni campo dai un oggetto "
           "{\"value\": <valore o null>, \"source_quote\": <frase esatta dal testo o null>}. "
           "Se il dato non c'e', value=null. NON inventare. Rispondi SOLO JSON.")
    p = (f"Contesto: {context}\nCampi da estrarre: {', '.join(fields)}\n\n"
         f"TESTO:\n{text[:8000]}")
    out = groq_chat(p, system=sys, json_mode=True, temperature=0.0, max_tokens=1200)
    try:
        return _json_loads_loose(out)
    except Exception:
        return {}


# ---------- pipeline completa ----------
def enrich(topic: str, fields: list[str], *, intent: str = "", n_queries: int = 5,
           per_query: int = 4, scrape_top: int = 0, lang: str = "en", verbose: bool = False) -> dict:
    """Cerca online e estrae i campi. Ritorna {fields:{...}, sources:[...], queries:[...]}."""
    intent = intent or f"specifiche tecniche: {', '.join(fields)}"
    queries = query_tree(topic, intent, n_queries, lang=lang)
    if verbose:
        print("  albero:", queries)
    corpus, sources = [], []
    seen = set()
    spec_sites = ("crutchfield", "sonicelectronix", "manufacturer", "jbl.", "pioneer",
                  "alpine", "kicker", "rockford", "hertz", "caraudio")
    # 1. Parallel Tavily web search across all generated tree queries
    if queries:
        with ThreadPoolExecutor(max_workers=min(6, len(queries))) as ex:
            batches = list(ex.map(lambda q: tavily_search(q, max_results=per_query), queries))
        for batch in batches:
            for res in batch:
                u = res.get("url")
                if u and u not in seen:
                    seen.add(u)
                    sources.append({"title": res.get("title"), "url": u})
                    corpus.append(f"[{res.get('title','')}] {res.get('content','')}")

    # 2. Parallel deep scrape (YouTube via Supadata + top spec pages via Firecrawl)
    yt_sources = [s for s in sources if "youtube.com" in s["url"] or "youtu.be" in s["url"]][:2]
    non_yt = [s for s in sources if "youtube" not in s["url"] and "youtu.be" not in s["url"]]
    non_yt.sort(key=lambda s: 0 if any(k in s["url"].lower() for k in spec_sites) else 1)
    budget = max(scrape_top, 2)
    fc_sources = non_yt[:budget]

    with ThreadPoolExecutor(max_workers=max(1, len(yt_sources) + len(fc_sources))) as ex:
        yt_futs = [(s, ex.submit(youtube_transcript, s["url"], timeout=15.0)) for s in yt_sources]
        fc_futs = [(s, ex.submit(firecrawl_scrape, s["url"], timeout=20.0)) for s in fc_sources]
        for s, fut in yt_futs:
            tr = fut.result()
            if tr:
                corpus.append(f"[VIDEO {s['title']}]\n{str(tr)[:6000]}")
                s["kind"] = "video-transcript"
        for s, fut in fc_futs:
            md = fut.result()
            if md:
                corpus.append(f"[SCHEDA {s['title']}]\n{md[:7000]}")
                s["kind"] = "scraped-specs"
    text = "\n\n".join(corpus)
    fld = extract_fields(text, fields, context=topic) if text else {}
    return {"topic": topic, "fields": fld, "sources": sources, "queries": queries}


if __name__ == "__main__":
    import sys
    topic = sys.argv[1] if len(sys.argv) > 1 else "JBL BassPro Nano underseat subwoofer"
    flds = ["RMS power W", "frequency response Hz range", "external dimensions cm",
            "impedance ohm", "bass quality from reviews"]
    res = enrich(topic, flds, verbose=True)
    print(json.dumps(res, ensure_ascii=False, indent=2))
