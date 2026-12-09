# -*- coding: utf-8 -*-
"""Product claims mined from real YouTube reviews, not marketing copy.

Upgraded for high-speed parallel execution:
  - Parallel video discovery (`yt-dlp` multi-thread)
  - Instant parallel transcripts via `SUPADATA_KEY` (~0.4s/video) + YouTube watch-page
    affiliate-link detector, with seamless `yt-dlp` fallback
  - Parallel multi-key Groq claim extraction (`openai/gpt-oss-120b` / `openai/gpt-oss-20b`)
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import glob
import itertools
import json
import os
import re
import subprocess
import threading

import httpx

import amazon_search.config  # noqa: F401 — loads SUPADATA_KEY and all GROQ keys

GROQ_MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]
_SAVE_LOCK = threading.Lock()


def _load(path: str, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save(path: str, obj) -> None:
    with _SAVE_LOCK:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)


def search_videos(queries: list[str], out_dir: str, *, target: int = 45,
                  per_query: int = 8) -> dict:
    """Search YouTube Data API first; use yt-dlp if the API is unavailable."""
    os.makedirs(out_dir, exist_ok=True)
    videos_path = os.path.join(out_dir, "videos.json")
    videos = _load(videos_path, {})
    if len(videos) >= target:
        return videos

    try:
        from amazon_search.youtube_data import YouTubeClient, YouTubeError
        client = YouTubeClient()
        for query in queries:
            found = client.search(query, max_results=per_query)
            for vid, item in found.items():
                snippet = item.get("snippet", {})
                if vid not in videos:
                    videos[vid] = {"query": query, "title": snippet.get("title", ""),
                                   "channel": snippet.get("channelTitle", ""),
                                   "channel_id": snippet.get("channelId", ""),
                                   "source": "youtube_data_api"}
                if len(videos) >= target:
                    break
            _save(videos_path, videos)
            if len(videos) >= target:
                break
        if videos:
            ids = [vid for vid, item in videos.items()
                   if item.get("source") == "youtube_data_api"]
            for item in client.videos(ids):
                entry = videos[item["id"]]
                snippet = item.get("snippet", {})
                entry["description"] = snippet.get("description", "")
                entry["statistics"] = item.get("statistics", {})
                entry["published_at"] = snippet.get("publishedAt")
                placement = item.get("paidProductPlacementDetails", {}).get("hasPaidProductPlacement")
                entry["paid_product_placement"] = placement if isinstance(placement, bool) else None
                entry["paid_product_placement_status"] = "declared" if isinstance(placement, bool) else "unknown"
            _save(videos_path, videos)
        return videos
    except YouTubeError as exc:
        print(f"[youtube] API non disponibile ({exc}); uso yt-dlp", flush=True)

    def _run_q(q: str) -> list[tuple[str, str, str, str]]:
        found = []
        try:
            out = subprocess.run(
                ["yt-dlp", f"ytsearch{per_query}:{q}", "--flat-playlist",
                 "--print", "%(id)s\t%(channel)s\t%(title)s", "--no-warnings"],
                capture_output=True, text=True, timeout=45,
                encoding="utf-8", errors="replace",
            ).stdout
            for line in out.splitlines():
                parts = line.split("\t", 2)
                if len(parts) == 3 and parts[0]:
                    found.append((parts[0].strip(), q, parts[1].strip(), parts[2].strip()))
        except Exception:
            pass
        return found

    with ThreadPoolExecutor(max_workers=min(6, max(1, len(queries)))) as ex:
        for batch in ex.map(_run_q, queries):
            for vid, q, channel, title in batch:
                if vid not in videos:
                    videos[vid] = {"query": q, "title": title, "channel": channel}
                if len(videos) >= target:
                    break
            if len(videos) >= target:
                break

    _save(videos_path, videos)
    return videos


def _vtt_to_text(path: str) -> str:
    seen, out = set(), []
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    for line in lines:
        line = line.strip()
        if not line or "-->" in line or line.startswith(("WEBVTT", "Kind:", "Language:")):
            continue
        line = re.sub(r"<[^>]+>", "", line)
        line = re.sub(r"\[[^\]]+\]", "", line).strip()
        if line and line not in seen:
            seen.add(line)
            out.append(line)
    return " ".join(out)


_AFFILIATE_RX = re.compile(
    r"(amzn\.to/|amazon\.[a-z.]{2,6}/[^\s\"']*[?&]tag=|bit\.ly/|geni\.us/|howl\.me/|shop-links\.co/)",
    re.I,
)


def _detect_affiliate_fast(client: httpx.Client, vid: str) -> bool | None:
    """Fast HTTP check of YouTube watch page shortDescription for affiliate links (~0.3s)."""
    try:
        r = client.get(
            f"https://www.youtube.com/watch?v={vid}",
            headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.9"},
        )
        if r.status_code == 200:
            m = re.search(r'"shortDescription":"((?:[^"\\]|\\.)*)"', r.text)
            if m:
                desc = m.group(1).replace("\\n", "\n").replace('\\"', '"').replace("\\/", "/")
                return bool(_AFFILIATE_RX.search(desc))
    except Exception:
        pass
    return None


def _supadata_transcript(client: httpx.Client, vid: str, supa_key: str) -> str:
    if not supa_key:
        return ""
    try:
        r = client.get(
            "https://api.supadata.ai/v1/youtube/transcript",
            params={"videoId": vid, "text": "true"},
            headers={"x-api-key": supa_key},
        )
        if r.status_code == 200:
            data = r.json()
            txt = data.get("content") or ""
            if isinstance(txt, list):
                txt = " ".join(seg.get("text", "") for seg in txt if isinstance(seg, dict))
            return str(txt).strip()
    except Exception:
        pass
    return ""


def _supadata_timestamped(client: httpx.Client, vid: str, supa_key: str) -> list[dict]:
    if not supa_key:
        return []
    try:
        response = client.get("https://api.supadata.ai/v1/youtube/transcript",
                              params={"videoId": vid}, headers={"x-api-key": supa_key})
        if response.status_code != 200:
            return []
        content = response.json().get("content")
        if not isinstance(content, list):
            return []
        return [{"t": row["offset"] / 1000, "text": row["text"]}
                for row in content if isinstance(row, dict)
                and isinstance(row.get("offset"), (float, int))
                and isinstance(row.get("text"), str)]
    except (httpx.HTTPError, ValueError):
        return []


def _ytdlp_transcript_fallback(vid: str, tdir: str, sub_langs: str) -> tuple[str, bool | None]:
    aff = None
    try:
        subprocess.run(
            ["yt-dlp", "--skip-download", "--write-auto-subs", "--write-subs",
             "--sub-langs", sub_langs, "--sub-format", "vtt", "--write-description",
             "-o", os.path.join(tdir, f"{vid}.%(ext)s"),
             f"https://www.youtube.com/watch?v={vid}", "--no-warnings"],
            capture_output=True, text=True, timeout=60,
        )
    except Exception:
        return "", None
    desc_fp = os.path.join(tdir, f"{vid}.description")
    if os.path.exists(desc_fp):
        try:
            desc = open(desc_fp, encoding="utf-8", errors="replace").read()
            aff = bool(_AFFILIATE_RX.search(desc))
        except Exception:
            pass
    cands = sorted(glob.glob(os.path.join(tdir, f"{vid}.*.vtt")))
    if not cands:
        return "", aff
    pick = (next((c for c in cands if ".it." in c), None)
            or next((c for c in cands if ".en." in c), None) or cands[0])
    text = _vtt_to_text(pick)
    for c in cands:
        try:
            os.remove(c)
        except OSError:
            pass
    return text, aff


def fetch_transcripts(out_dir: str, *, sub_langs: str = "en.*,it.*") -> int:
    """Download transcripts + affiliate flag in parallel via Supadata (fast) + yt-dlp fallback."""
    videos_path = os.path.join(out_dir, "videos.json")
    videos = _load(videos_path, {})
    tdir = os.path.join(out_dir, "transcripts")
    os.makedirs(tdir, exist_ok=True)
    supa_key = os.environ.get("SUPADATA_KEY", "")

    todo = [vid for vid in videos if not os.path.exists(os.path.join(tdir, f"{vid}.txt"))]
    if not todo:
        return 0

    done = 0
    with httpx.Client(timeout=12.0, follow_redirects=True) as client:
        def _worker(vid: str) -> tuple[str, str, bool | None]:
            aff = _detect_affiliate_fast(client, vid)
            segments = _supadata_timestamped(client, vid, supa_key)
            text = " ".join(segment["text"] for segment in segments)
            if not text:
                text, aff_fb = _ytdlp_transcript_fallback(vid, tdir, sub_langs)
                if aff is None:
                    aff = aff_fb
            return vid, text, aff, segments

        with ThreadPoolExecutor(max_workers=min(8, len(todo))) as ex:
            futs = [ex.submit(_worker, v) for v in todo]
            for fut in as_completed(futs):
                vid, text, aff, segments = fut.result()
                txt_fp = os.path.join(tdir, f"{vid}.txt")
                if text:
                    with open(txt_fp, "w", encoding="utf-8") as f:
                        f.write(text)
                if segments:
                    segments_path = os.path.join(out_dir, "trascrizioni_timestamp.json")
                    archive = _load(segments_path, {})
                    archive[vid] = segments
                    _save(segments_path, archive)
                if aff is not None:
                    videos[vid]["affiliate"] = aff
                if text:
                    done += 1

    _save(videos_path, videos)
    return done


def _chunks(s: str, n: int = 7500):
    for i in range(0, len(s), n):
        yield s[i:i + n]


def _all_groq_keys(explicit_key: str = "") -> list[str]:
    names = [
        "GROQ_KEY", "GROQ_KEY2", "GROQ_KEY3", "GROQ_KEY4",
        "GROQ_API_KEY", "GROQ_API_KEY2", "GROQ_API_KEY3",
        "GROQ_API_KEY4", "GROQ_API_KEY5", "GROQ_API_KEY6", "GROQ_API_KEY7",
    ]
    keys = [explicit_key] if explicit_key else []
    for n in names:
        val = os.environ.get(n, "")
        if val and val not in keys:
            keys.append(val)
    return keys


def _groq_json(client: httpx.Client, prompt: str, keys_cycle, n_keys: int) -> str | None:
    for _ in range(max(1, min(4, n_keys))):
        key = next(keys_cycle)
        for model in GROQ_MODELS:
            try:
                r = client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                    json={
                        "model": model,
                        "temperature": 0.1,
                        "max_completion_tokens": 900,
                        "reasoning_effort": "low",
                        "response_format": {"type": "json_object"},
                        "messages": [{"role": "user", "content": prompt}],
                    },
                )
                if r.status_code == 200:
                    return r.json()["choices"][0]["message"].get("content") or ""
            except Exception:
                continue
    return None


_CLAIM_PROMPT = """Extract concrete, factual real-world test claims & owner flaws from this YouTube review transcript.
Target products (match exact name if discussed, else ignore): {products}.
Attributes to classify into: {attributes}.
Rules:
- Focus on MEASURED / TESTED facts: night license plate reading, glare/HDR, heat/summer reliability, bitrate/video sharpness, rear camera quality, app/Wi-Fi speed, mounting/glare issues, real defects/cons.
- Ignore generic marketing sponsor reads.
- Reply in Italian for the `claim` field (max 18 words, sharp & specific).
- Reply strictly as JSON: {{"claims": [{{"product": "...", "attribute": "...", "sentiment": "pos"|"neg"|"neutral", "claim": "..."}}]}}.
If no target product has concrete claims here, return {{"claims": []}}.

TRANSCRIPT:
{text}"""


def extract_claims(out_dir: str, *, products: list[str], attributes: list[str],
                   groq_key: str = "") -> int:
    """Parallel LLM extraction of factual claims across all 10 Groq keys."""
    videos = _load(os.path.join(out_dir, "videos.json"), {})
    processed_path = os.path.join(out_dir, "processed.json")
    processed = set(_load(processed_path, []))
    tdir = os.path.join(out_dir, "transcripts")
    claims_path = os.path.join(out_dir, "claims.jsonl")

    keys = _all_groq_keys(groq_key)
    if not keys:
        return 0
    key_lock = threading.Lock()
    cycle_it = itertools.cycle(keys)

    def _next_key():
        with key_lock:
            return next(cycle_it)

    class _SafeCycle:
        def __next__(self):
            return _next_key()

    safe_cycle = _SafeCycle()

    jobs: list[tuple[str, str]] = []
    for vid in videos:
        if vid in processed:
            continue
        txt_fp = os.path.join(tdir, f"{vid}.txt")
        if not os.path.exists(txt_fp):
            continue
        body = open(txt_fp, encoding="utf-8", errors="replace").read().strip()
        if len(body) < 120:
            processed.add(vid)
            continue
        # Cap at first 2 chunks (~15,000 chars = ~20 mins of speech, covers full review & verdict)
        for chunk in list(_chunks(body, 7500))[:2]:
            jobs.append((vid, chunk))

    if not jobs:
        _save(processed_path, sorted(processed))
        return 0

    new_claims: list[dict] = []
    with httpx.Client(timeout=20.0) as client:
        def _proc(job: tuple[str, str]) -> tuple[str, list[dict]]:
            vid, chunk = job
            prompt = _CLAIM_PROMPT.format(
                products=", ".join(products),
                attributes=", ".join(attributes),
                text=chunk,
            )
            res = _groq_json(client, prompt, safe_cycle, len(keys))
            if not res:
                return vid, []
            try:
                items = json.loads(res).get("claims") or []
            except Exception:
                return vid, []
            valid = []
            for c in items:
                if isinstance(c, dict) and c.get("product") and c.get("claim"):
                    c["video"] = vid
                    c["title"] = videos.get(vid, {}).get("title", "")
                    c["channel"] = videos.get(vid, {}).get("channel", "")
                    c["affiliate"] = videos.get(vid, {}).get("affiliate", False)
                    valid.append(c)
            return vid, valid

        with ThreadPoolExecutor(max_workers=min(8, len(jobs))) as ex:
            for vid, items in ex.map(_proc, jobs):
                new_claims.extend(items)
                processed.add(vid)

    if new_claims:
        with open(claims_path, "a", encoding="utf-8") as out:
            for c in new_claims:
                out.write(json.dumps(c, ensure_ascii=False) + "\n")
    _save(processed_path, sorted(processed))
    return len(new_claims)


def load_claims(out_dir: str) -> list[dict]:
    """Read every claim written by extract_claims() so far."""
    path = os.path.join(out_dir, "claims.jsonl")
    if not os.path.exists(path):
        return []
    claims = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    claims.append(json.loads(line))
                except Exception:
                    continue
    return claims


def coverage(claims: list[dict]) -> dict[str, dict]:
    """Per product: distinct videos, channels, dedicated reviews, and affiliate ratio."""
    _LISTICLE_RX = re.compile(r"\b(top\s*\d+|best|migliori?|classifica|ranking|vs\.?)\b", re.I)
    by_product: dict[str, dict] = {}
    for c in claims:
        product = c.get("product")
        if not product or product == "generic" or not c.get("video"):
            continue
        entry = by_product.setdefault(product, {"videos": set(), "titles": {},
                                                "channels": set(), "dedicated": 0,
                                                "affiliate_videos": set()})
        if c.get("affiliate"):
            entry["affiliate_videos"].add(c["video"])
        if c["video"] not in entry["videos"] and not _LISTICLE_RX.search(c.get("title", "")):
            entry["dedicated"] += 1
        entry["videos"].add(c["video"])
        entry["titles"][c["video"]] = c.get("title", "")
        if c.get("channel"):
            entry["channels"].add(c["channel"])
    out = {}
    for product, info in by_product.items():
        n_vid, n_ch = len(info["videos"]), len(info["channels"])
        single_source = n_vid >= 2 and n_ch == 1
        n_aff = len(info["affiliate_videos"])
        out[product] = {
            "video_count": n_vid,
            "channel_count": n_ch,
            "dedicated_count": info["dedicated"],
            "single_source": single_source,
            "affiliate_count": n_aff,
            "all_affiliate": n_vid >= 2 and n_aff == n_vid,
            "videos": [{"id": v, "title": info["titles"][v]} for v in info["videos"]],
        }
    return out
