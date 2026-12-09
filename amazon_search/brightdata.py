"""Read-only Bright Data catalog and account checks with a zero-spend policy."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / ".brightdata_runtime/node_modules/@brightdata/mcp/server.js"
CATALOG = ROOT / "provider_brightdata_catalog.json"
ALLOWED = frozenset({"search_scrapers", "get_scraper_details"})
SEARCH = ("amazon", "youtube", "instagram", "tiktok", "reddit", "google maps",
          "google shopping", "ebay", "github", "google search")


class Credential(ctypes.Structure):
    _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
                ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
                ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
                ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
                ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
                ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
                ("UserName", wintypes.LPWSTR)]


def token() -> str:
    advapi = ctypes.WinDLL("Advapi32.dll", use_last_error=True)
    ptr = ctypes.POINTER(Credential)()
    advapi.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                ctypes.POINTER(ctypes.POINTER(Credential))]
    advapi.CredReadW.restype = wintypes.BOOL
    advapi.CredFree.argtypes = [ctypes.c_void_p]
    if not advapi.CredReadW("BRIGHTDATA_API_TOKEN", 1, 0, ctypes.byref(ptr)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(ptr.contents.CredentialBlob,
                                ptr.contents.CredentialBlobSize).decode("utf-8")
    finally:
        advapi.CredFree(ptr)


def balance(secret: str) -> dict:
    req = urllib.request.Request("https://api.brightdata.com/customer/balance",
                                 headers={"Authorization": "Bearer " + secret,
                                          "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=12) as res:
            data = json.load(res)
        return {"http": 200, "balance": data.get("balance"),
                "pending_balance": data.get("pending_balance"),
                "note": "Saldo non identifica crediti gratuiti, fondi depositati o limite di spesa."}
    except urllib.error.HTTPError as exc:
        return {"http": exc.code, "note": "Accesso saldo non disponibile con questa credenziale."}
    except (OSError, ValueError):
        return {"http": None, "note": "Controllo saldo non disponibile."}


class CatalogClient:
    """Expose only the two non-billable discovery tools of the official MCP."""
    def __init__(self, secret: str):
        env = os.environ.copy()
        env.update(API_TOKEN=secret, TOOLS="search_scrapers,get_scraper_details")
        env.pop("GROUPS", None)
        self.proc = subprocess.Popen(["node", str(SERVER)], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     env=env, text=True, encoding="utf-8", bufsize=1)
        self.lines = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        self.counter = 0
        self._request("initialize", {"protocolVersion": "2025-03-26",
                                     "capabilities": {}, "clientInfo":
                                     {"name": "local-provider-registry", "version": "1"}})
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _read(self):
        for line in self.proc.stdout:
            self.lines.put(line)

    def _send(self, obj):
        self.proc.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    def _request(self, method, params):
        self.counter += 1
        ident = self.counter
        self._send({"jsonrpc": "2.0", "id": ident, "method": method, "params": params})
        while True:
            try:
                msg = json.loads(self.lines.get(timeout=45))
            except queue.Empty as exc:
                raise TimeoutError("MCP non risponde") from exc
            if msg.get("id") == ident:
                if "error" in msg:
                    raise RuntimeError("Errore protocollo MCP")
                return msg["result"]

    def call(self, name, arguments):
        if name not in ALLOWED:
            raise PermissionError("Budget monetario zero: strumento fatturabile bloccato")
        result = self._request("tools/call", {"name": name, "arguments": arguments})
        if result.get("isError"):
            raise RuntimeError("Errore nel catalogo MCP")
        content = result.get("content", [])
        return json.loads(next(item["text"] for item in content if item.get("type") == "text"))

    def close(self):
        self.proc.terminate()
        self.proc.wait(timeout=5)


def run_collection(*args, **kwargs):
    raise PermissionError("Budget autorizzato USD 0: raccolta disabilitata. "
                          "Copertura, costo massimo e limite account non verificati.")


def build_catalog(client):
    searches, details, errors = {}, {}, {}
    for query in SEARCH:
        try:
            searches[query] = client.call("search_scrapers", {"query": query, "limit": 10})
        except (RuntimeError, ValueError, TimeoutError) as exc:
            errors[query] = type(exc).__name__
    for entries in searches.values():
        if not isinstance(entries, list):
            continue
        for item in entries[:3]:
            ident = item.get("dataset_id")
            for method in item.get("collection_methods", []):
                name = method if isinstance(method, str) else method.get("name")
                if not ident or not name or (ident + ":" + name) in details:
                    continue
                try:
                    detail = client.call(
                        "get_scraper_details", {"dataset_id": ident, "method": name})
                    detail["collection_endpoint"] = "POST https://api.brightdata.com/datasets/v3/trigger"
                    detail["query_parameters"] = (["dataset_id", "type=discover_new",
                                                    "discover_by", "limit_per_input"]
                                                   if name.startswith("discover_by_")
                                                   else ["dataset_id"])
                    detail["consumption_unit"] = "successful record"
                    detail["unit_cost"] = "provider/account-specific; verify before use"
                    detail["free_plan_eligibility"] = "not verified for this account and method"
                    detail["geographic_coverage"] = "see input_fields and source; not verified"
                    details[ident + ":" + name] = detail
                except (RuntimeError, ValueError, TimeoutError) as exc:
                    errors[ident + ":" + name] = type(exc).__name__
    return {"source": "official @brightdata/mcp search_scrapers + get_scraper_details",
            "queries": searches, "methods": details, "errors": errors,
            "billing": {"authorized_usd": 0, "collection_enabled": False,
                        "unit": "successful records, variable by method",
                        "coverage": "account-specific; not verified",
                        "geography": "check method input fields and target; not assumed",
                        "endpoint": "POST https://api.brightdata.com/datasets/v3/trigger"},
            "preference": "Use other free providers first where suitable."}
