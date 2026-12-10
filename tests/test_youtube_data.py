import json
import tempfile
import unittest
from pathlib import Path

import httpx

from amazon_search.video.youtube_data import YouTubeClient, YouTubeError


class YouTubeDataTest(unittest.TestCase):
    def test_pagination_dedup_cache_and_secret_header(self):
        requests = []
        def handler(req):
            requests.append(req)
            self.assertEqual(req.headers["x-goog-api-key"], "test-key")
            self.assertNotIn("key", req.url.params)
            if req.url.params.get("pageToken"):
                return httpx.Response(200, json={"items": [
                    {"id": {"videoId": "a"}}, {"id": {"videoId": "b"}}]})
            return httpx.Response(200, json={"items": [
                {"id": {"videoId": "a"}}], "nextPageToken": "next"})

        with tempfile.TemporaryDirectory() as tmp:
            c = YouTubeClient(key="test-key", db=Path(tmp) / "quota.db",
                              transport=httpx.MockTransport(handler))
            self.assertEqual(set(c.search("test", pages=2)), {"a", "b"})
            self.assertEqual(len(requests), 2)
            self.assertEqual(set(c.search("test", pages=2)), {"a", "b"})
            self.assertEqual(len(requests), 2)

    def test_error_hides_secret_and_reserves_quota(self):
        def handler(req):
            return httpx.Response(403, json={"error": {"errors": [{"reason": "quotaExceeded"}]}})
        with tempfile.TemporaryDirectory() as tmp:
            c = YouTubeClient(key="test-secret", db=Path(tmp) / "quota.db",
                              transport=httpx.MockTransport(handler))
            with self.assertRaises(YouTubeError) as error:
                c.search("test")
            self.assertNotIn("test-secret", str(error.exception))
            import sqlite3
            from contextlib import closing
            with closing(sqlite3.connect(c.db)) as con:
                self.assertEqual(con.execute("select used from quota").fetchone()[0], 1)
