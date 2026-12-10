"""Read-only YouTube Data API client with local cache and conservative quotas."""
from __future__ import annotations

import ctypes
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from amazon_search.brightdata import Credential

BASE = "https://www.googleapis.com/youtube/v3/"
DB = Path.home() / ".amazon_search_youtube.sqlite3"
SEARCH_LIMIT = 90
OTHER_LIMIT = 9000
CACHE_SECONDS = 24 * 3600


class YouTubeError(Exception):
    """A provider error with no credentials or URLs in its message."""


def credential() -> str:
    if os.environ.get("YOUTUBE_API_KEY"):
        return os.environ["YOUTUBE_API_KEY"]
    api = ctypes.WinDLL("Advapi32.dll", use_last_error=True)
    ptr = ctypes.POINTER(Credential)()
    from ctypes import wintypes
    api.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                              ctypes.POINTER(ctypes.POINTER(Credential))]
    api.CredReadW.restype = wintypes.BOOL
    api.CredFree.argtypes = [ctypes.c_void_p]
    if not api.CredReadW("YOUTUBE_API_KEY", 1, 0, ctypes.byref(ptr)):
        raise YouTubeError("Credenziale YouTube non disponibile")
    try:
        return ctypes.string_at(ptr.contents.CredentialBlob,
                                ptr.contents.CredentialBlobSize).decode("utf-8")
    finally:
        api.CredFree(ptr)


class YouTubeClient:
    def __init__(self, key=None, db=DB, transport=None):
        self.key = key if key is not None else credential()
        self.db = Path(db)
        self.transport = transport
        self.db.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute("CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, expires REAL, body TEXT)")
            con.execute("CREATE TABLE IF NOT EXISTS quota (day TEXT, bucket TEXT, used INTEGER, PRIMARY KEY(day,bucket))")

    def request(self, endpoint, params):
        if endpoint not in {"search", "videos", "channels", "playlistItems", "commentThreads", "comments"}:
            raise ValueError("Endpoint non autorizzato")
        key = hashlib.sha256(json.dumps([endpoint, params], sort_keys=True).encode()).hexdigest()
        day = datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
        bucket = "search" if endpoint == "search" else "other"
        limit = SEARCH_LIMIT if bucket == "search" else OTHER_LIMIT
        with closing(sqlite3.connect(self.db, timeout=20)) as con, con:
            con.execute("BEGIN IMMEDIATE")
            hit = con.execute("SELECT body FROM cache WHERE key=? AND expires>?", (key, time.time())).fetchone()
            if hit:
                return json.loads(hit[0])
            row = con.execute("SELECT used FROM quota WHERE day=? AND bucket=?", (day, bucket)).fetchone()
            used = row[0] if row else 0
            if used >= limit:
                raise YouTubeError("Budget locale YouTube esaurito")
            con.execute("INSERT INTO quota VALUES (?,?,1) ON CONFLICT(day,bucket) DO UPDATE SET used=used+1",
                        (day, bucket))
        try:
            with httpx.Client(timeout=12, transport=self.transport) as client:
                response = client.get(BASE + endpoint, params=params,
                                      headers={"x-goog-api-key": self.key})
            if response.status_code != 200:
                try:
                    reasons = response.json().get("error", {}).get("errors", [])
                    reason = reasons[0].get("reason", "apiError") if reasons else "apiError"
                except (ValueError, AttributeError):
                    reason = "apiError"
                raise YouTubeError(f"YouTube HTTP {response.status_code}: {reason}")
            data = response.json()
        except httpx.HTTPError as exc:
            raise YouTubeError("YouTube non raggiungibile") from exc
        with closing(sqlite3.connect(self.db, timeout=20)) as con, con:
            con.execute("INSERT OR REPLACE INTO cache VALUES (?,?,?)",
                        (key, time.time() + CACHE_SECONDS, json.dumps(data)))
        return data

    def search(self, query, max_results=25, pages=1):
        found = {}
        next_page = None
        for _ in range(pages):
            params = {"part": "snippet", "type": "video", "q": query,
                      "maxResults": min(50, max(1, max_results))}
            if next_page:
                params["pageToken"] = next_page
            result = self.request("search", params)
            for item in result.get("items", []):
                video_id = item.get("id", {}).get("videoId")
                if video_id:
                    found[video_id] = item
            next_page = result.get("nextPageToken")
            if not next_page:
                break
        return found

    def videos(self, ids):
        unique = list(dict.fromkeys(ids))
        results = []
        for start in range(0, len(unique), 50):
            data = self.request("videos", {"part": "snippet,statistics,contentDetails,paidProductPlacementDetails",
                                           "id": ",".join(unique[start:start + 50])})
            results.extend(data.get("items", []))
        return results

    def channels(self, ids):
        unique = list(dict.fromkeys(ids))
        results = []
        for start in range(0, len(unique), 50):
            data = self.request("channels", {"part": "snippet,statistics",
                                             "id": ",".join(unique[start:start + 50])})
            results.extend(data.get("items", []))
        return results

    def pages(self, endpoint, params, count=1):
        params = dict(params)
        result = []
        for _ in range(count):
            data = self.request(endpoint, params)
            result.extend(data.get("items", []))
            if not data.get("nextPageToken"):
                break
            params["pageToken"] = data["nextPageToken"]
        return result

    def comments(self, video_id, pages=1):
        return self.pages("commentThreads", {"part": "snippet", "videoId": video_id,
                                             "maxResults": 100, "textFormat": "plainText"}, pages)

    def replies(self, parent_id, pages=1):
        return self.pages("comments", {"part": "snippet", "parentId": parent_id,
                                       "maxResults": 100, "textFormat": "plainText"}, pages)
