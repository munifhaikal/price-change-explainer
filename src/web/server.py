"""Local web server for the price change explainer (standard library only).

Listens on 127.0.0.1 only. Protections:
  * the Host header must be 127.0.0.1/localhost on our port (blocks DNS-rebinding pages)
  * every POST needs the per-launch token embedded in the page (blocks other websites
    posting to this server) and is limited in size
  * the AI key is never sent back to the browser; only a masked form (last 4 characters)
  * security headers: content security policy, no sniffing, no framing
  * the legacy files are only read; the only file this server writes is settings.json
"""
from __future__ import annotations

import json
import secrets
import threading
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import config
from ..ai.client import AIError, OpenAIClient
from ..ai.explain import explain, fallback
from ..compare import compare_product
from ..ingest import sap
from ..link import load
from . import serialize

STATIC = config.resource_root() / "src" / "web" / "static"
MAX_BODY = 64 * 1024
TOKEN = secrets.token_urlsafe(24)

_cache_lock = threading.Lock()
_cache: dict = {"key": None, "dataset": None}


def dataset(settings: config.Settings):
    """Load the files once per folder pair; reload when the folders change."""
    key = (settings.exports_dir, settings.company_dir)
    with _cache_lock:
        if _cache["key"] != key:
            _cache["dataset"] = load(settings.exports_dir, settings.company_dir)
            _cache["key"] = key
        return _cache["dataset"]


def describe_folder(path: str, kind: str) -> dict:
    """Plain-words check of a folder the user picked."""
    p = Path(path or "")
    if not path or not p.is_dir():
        return {"ok": False, "message": "This folder does not exist."}
    if kind == "exports":
        found = sap.find_exports(p)
        needed = ["bom", "costed_bom", "price_conditions", "se16:MARA", "se16:LFA1", "se16:TCURR"]
        missing = [k for k in needed if k not in found]
        if len(found) == 0:
            return {"ok": False, "message": "No SAP export files found here (expected SAP_EXPORT_*.csv and SE16_*.txt)."}
        msg = f"Found {len(found)} of 6 SAP export files."
        if missing:
            msg += " Missing: " + ", ".join(missing) + "."
        return {"ok": not missing, "message": msg}
    xlsx = [f for f in p.rglob("*.xlsx") if not f.name.startswith("~$")]
    if not xlsx:
        return {"ok": False, "message": "No Excel files found here (expected price lists and Old Product Bom sheets)."}
    folders = sorted({f.parent.name for f in xlsx})
    return {"ok": True, "message": f"Found {len(xlsx)} Excel files in: {', '.join(folders)}."}


def _client(settings: config.Settings, key: str | None = None, model: str | None = None):
    return OpenAIClient(key or settings.llm_api_key, model or settings.llm_model or config.DEFAULT_MODEL)


class Handler(BaseHTTPRequestHandler):
    server_version = "PriceChangeExplainer"
    sys_version = ""

    # ---- helpers -------------------------------------------------------------------------
    def log_message(self, fmt, *args):  # keep the console quiet; never log request bodies
        pass

    def _headers(self, status: int, ctype: str, length: int):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
                         "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()

    def _json(self, data, status: int = 200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._headers(status, "application/json; charset=utf-8", len(body))
        self.wfile.write(body)

    def _error(self, message: str, status: int = 400, **extra):
        self._json({"error": message, **extra}, status)

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        port = self.server.server_address[1]
        return host in {f"127.0.0.1:{port}", f"localhost:{port}"} and self.client_address[0] == "127.0.0.1"

    def _body(self) -> dict | None:
        if self.headers.get("X-Token") != TOKEN:
            self._error("This request did not come from the app's own page.", 403)
            return None
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            # Read and drop a moderately large body so the browser receives the answer cleanly;
            # anything bigger is cut off by closing the connection.
            if length <= 16 * MAX_BODY:
                self.rfile.read(length)
            self.close_connection = True
            self._error("Request too large.", 413)
            return None
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            self._error("Request was not valid JSON.")
            return None

    # ---- routes --------------------------------------------------------------------------
    def do_GET(self):
        if not self._host_ok():
            return self._error("Forbidden", 403)
        url = urlparse(self.path)
        try:
            if url.path in ("/", "/index.html"):
                html = (STATIC / "index.html").read_text(encoding="utf-8").replace("{{TOKEN}}", TOKEN)
                body = html.encode("utf-8")
                self._headers(200, "text/html; charset=utf-8", len(body))
                return self.wfile.write(body)
            if url.path in ("/app.js", "/theme.js", "/style.css"):
                body = (STATIC / url.path.lstrip("/")).read_bytes()
                ctype = "text/javascript; charset=utf-8" if url.path.endswith(".js") else "text/css; charset=utf-8"
                self._headers(200, ctype, len(body))
                return self.wfile.write(body)
            if url.path == "/api/status":
                s = config.load()
                sample_e, _ = config.sample_dirs()
                return self._json({
                    "configured": config.is_configured(s), "masked_key": s.masked_key(),
                    "model": s.llm_model or config.DEFAULT_MODEL, "exports_dir": s.exports_dir,
                    "company_dir": s.company_dir, "using_sample": s.exports_dir == sample_e,
                    "sample_available": Path(sample_e).is_dir(),
                })
            if url.path == "/api/products":
                s = config.load()
                if not config.is_configured(s):
                    return self._error("Setup is not finished.", 409)
                ds = dataset(s)
                return self._json({"products": [{"code": p, "name": ds.product_name(p)} for p in ds.products()],
                                   "flags": len(ds.flags)})
            if url.path == "/api/compare":
                s = config.load()
                product = (parse_qs(url.query).get("product") or [""])[0]
                ds = dataset(s)
                if product not in ds.sap.costed:
                    return self._error("Unknown product.", 404)
                return self._json(serialize.comparison(compare_product(ds, product)))
            return self._error("Not found", 404)
        except Exception as exc:  # never show a stack trace to the browser
            traceback.print_exc()
            return self._error(f"Something went wrong reading the files: {exc.__class__.__name__}", 500)

    def do_POST(self):
        if not self._host_ok():
            return self._error("Forbidden", 403)
        body = self._body()
        if body is None:
            return
        path = urlparse(self.path).path
        try:
            if path == "/api/test-key":
                s = config.load()
                key = (body.get("key") or "").strip() or s.llm_api_key
                try:
                    _client(s, key, body.get("model")).test_key()
                except AIError as exc:
                    return self._json({"ok": False, "message": str(exc)})
                return self._json({"ok": True, "message": "Key works."})
            if path == "/api/check-folder":
                return self._json(describe_folder(body.get("path", ""), body.get("kind", "")))
            if path == "/api/pick-folder":
                return self._json({"path": pick_folder(body.get("title", "Choose a folder"))})
            if path == "/api/setup":
                s = config.load()
                key = (body.get("key") or "").strip() or s.llm_api_key
                model = (body.get("model") or "").strip() or config.DEFAULT_MODEL
                if body.get("use_sample"):
                    exports, company = config.sample_dirs()
                else:
                    exports, company = body.get("exports_dir", ""), body.get("company_dir", "")
                for path_, kind in ((exports, "exports"), (company, "company")):
                    check = describe_folder(path_, kind)
                    if not check["ok"]:
                        return self._error(f"{kind} folder: {check['message']}")
                try:
                    _client(s, key, model).test_key()
                except AIError as exc:
                    return self._error(f"Key test failed: {exc}")
                config.save({"LLM_API_KEY": key, "LLM_MODEL": model, "EXPORTS_DIR": exports, "COMPANY_DIR": company})
                return self._json({"ok": True, "masked_key": config.load().masked_key()})
            if path == "/api/explain":
                s = config.load()
                product = str(body.get("product", ""))
                ds = dataset(s)
                if product not in ds.sap.costed:
                    return self._error("Unknown product.", 404)
                comparison = compare_product(ds, product)
                try:
                    result = explain(comparison, _client(s))
                except AIError as exc:
                    result = fallback(comparison, str(exc), exc.kind)
                return self._json(serialize.explanation(result))
            return self._error("Not found", 404)
        except Exception as exc:
            traceback.print_exc()
            return self._error(f"Something went wrong: {exc.__class__.__name__}", 500)


def pick_folder(title: str) -> str:
    """Open the Windows folder picker on the local machine (the server runs on the user's PC)."""
    try:
        import tkinter
        from tkinter import filedialog
    except ImportError:
        return ""
    root = tkinter.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        return filedialog.askdirectory(title=title, mustexist=True) or ""
    finally:
        root.destroy()


def make_server(port: int) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
