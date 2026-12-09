"""Load API keys automatically from ~/.tiktok_keys and ~/.env (zero-click)."""
import os
from pathlib import Path

_KEY_FILES = [Path.home() / ".tiktok_keys", Path.home() / ".env"]


def _iter_kv() -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for fp in _KEY_FILES:
        if not fp.exists():
            continue
        try:
            for raw in fp.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and v:
                    pairs.append((k, v))
        except Exception:
            continue
    return pairs


def load_api_key(key_name: str) -> str:
    for k, v in _iter_kv():
        if k == key_name:
            return v
    raise ValueError(f"{key_name} not found in {_KEY_FILES}")


def setup_env() -> None:
    for k, v in _iter_kv():
        os.environ.setdefault(k, v)
    # Normalize common aliases across .tiktok_keys and .env
    aliases = [
        ("GROQ_API_KEY", "GROQ_KEY"),
        ("GROQ_KEY", "GROQ_API_KEY"),
        ("GEMINI_API_KEY", "GEMINI_KEY"),
        ("GEMINI_KEY", "GEMINI_API_KEY"),
        ("RAINFOREST_KEY", "RAINFORESTAPI_KEY"),
    ]
    for dst, src in aliases:
        if src in os.environ and dst not in os.environ:
            os.environ[dst] = os.environ[src]


setup_env()
