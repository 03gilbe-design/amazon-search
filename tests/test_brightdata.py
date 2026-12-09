import unittest
from unittest.mock import Mock

from amazon_search.brightdata import CatalogClient, run_collection


class BrightDataSafetyTest(unittest.TestCase):
    def test_collection_and_billable_mcp_tool_are_blocked(self):
        with self.assertRaises(PermissionError):
            run_collection("gd_example", [{"url": "https://example.com"}])
        client = CatalogClient.__new__(CatalogClient)
        client._request = Mock()
        for name in ("run_scraper", "web_fetch", "search_engine", "browser_navigate"):
            with self.assertRaises(PermissionError):
                client.call(name, {})
        client._request.assert_not_called()
