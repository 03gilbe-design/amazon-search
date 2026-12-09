"""Refresh the read-only local Bright Data provider registry."""
import json
from pathlib import Path
import sys
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from amazon_search.brightdata import CATALOG, CatalogClient, balance, build_catalog, token

secret = token()
account = balance(secret)
client = CatalogClient(secret)
try:
    report = build_catalog(client)
finally:
    client.close()
report["account"] = account
report["updated_utc"] = datetime.now(timezone.utc).isoformat()
CATALOG.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print("Catalogo:", CATALOG)
print("Query:", len(report["queries"]), "metodi:", len(report["methods"]),
      "errori:", len(report["errors"]), "saldo HTTP:", account["http"])
