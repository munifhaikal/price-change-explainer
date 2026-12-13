"""The built-in sample stays correct and unseen-safe; the local server refuses foreign requests."""
import http.client
import json
import threading
from pathlib import Path

import pytest

from src import config
from src.app import free_port
from src.compare import compare_product
from src.link import load
from src.web import server

EVALUATION_PRODUCTS = {"200010", "200011", "200012"}
SAMPLE_EXPORTS, SAMPLE_COMPANY = config.sample_dirs()


@pytest.mark.skipif(not Path(SAMPLE_EXPORTS).is_dir(), reason="sample not generated")
def test_sample_matches_sap_and_holds_no_evaluation_product():
    ds = load(SAMPLE_EXPORTS, SAMPLE_COMPANY)
    assert 1 <= len(ds.products()) <= 3
    assert not EVALUATION_PRODUCTS & set(ds.products())
    for p in ds.products():
        c = compare_product(ds, p)
        assert all(check.endswith("match") for check in c.checks), c.checks
    text = " ".join(f.read_text("utf-8", errors="ignore") for f in Path(SAMPLE_EXPORTS).iterdir())
    assert not any(code in text for code in EVALUATION_PRODUCTS)


@pytest.fixture(scope="module")
def port():
    p = free_port(8900)
    srv = server.make_server(p)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield p
    srv.shutdown()
    srv.server_close()


def _request(port, method, path, headers=None, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request(method, path, body=body, headers=headers or {})
    r = conn.getresponse()
    data = r.read()
    conn.close()
    return r.status, dict(r.getheaders()), data


def test_page_has_security_headers_and_token(port):
    status, headers, body = _request(port, "GET", "/")
    assert status == 200
    assert "default-src 'self'" in headers["Content-Security-Policy"]
    assert headers["X-Frame-Options"] == "DENY"
    assert server.TOKEN.encode() in body


def test_foreign_host_is_refused(port):
    status, _, _ = _request(port, "GET", "/api/status", {"Host": f"evil.example:{port}"})
    assert status == 403


def test_post_without_token_is_refused(port):
    status, _, _ = _request(port, "POST", "/api/check-folder", {"Content-Type": "application/json"}, "{}")
    assert status == 403


def test_status_never_returns_the_key(port):
    status, _, body = _request(port, "GET", "/api/status")
    data = json.loads(body)
    assert status == 200 and "llm_api_key" not in data
    key = config.load().llm_api_key
    if key:
        assert key not in body.decode()


def test_oversized_post_is_refused(port):
    big = json.dumps({"path": "x" * (server.MAX_BODY + 10)})
    status, _, _ = _request(port, "POST", "/api/check-folder",
                            {"Content-Type": "application/json", "X-Token": server.TOKEN}, big)
    assert status == 413
