"""Ustawienia → AI → Modele lokalne: Ollama (lista, pobieranie, przełączanie, usuwanie) przeciw atrapie serwera."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app import ai, db as appdb
from app.config import settings
from app.models import AiProfile

URL = "/api/system/ai/local"


class FakeOllama(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.models = {"llama3.2:3b": 2_000_000_000}
        self.pulled = []
        threading.Thread(target=self.serve_forever, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, data):
        raw = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _body(self):
        return json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")

    def do_GET(self):
        if self.path == "/api/tags":
            self._json(200, {"models": [{"name": n, "size": s} for n, s in self.server.models.items()]})
        else:
            self._json(404, {})

    def do_POST(self):
        body = self._body()
        if self.path != "/api/pull":
            return self._json(404, {})
        name = body["model"]
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        if name.startswith("bad"):
            self.wfile.write(b'{"error":"pull model manifest: file does not exist"}\n')
            return
        for done in (0, 500, 1000):
            self.wfile.write((json.dumps({"status": "pulling abc", "total": 1000, "completed": done}) + "\n").encode())
            self.wfile.flush()
            time.sleep(0.05)
        self.server.models[name] = 1_000_000_000
        self.server.pulled.append(name)
        self.wfile.write(b'{"status":"success"}\n')

    def do_DELETE(self):
        name = self._body()["model"]
        if name not in self.server.models:
            return self._json(404, {"error": "not found"})
        del self.server.models[name]
        self._json(200, {})


@pytest.fixture()
def ollama(monkeypatch):
    srv = FakeOllama()
    monkeypatch.setattr(settings, "ollama_url", f"http://127.0.0.1:{srv.server_port}")
    for k in ("ai_provider", "ai_model", "ai_api_key", "ai_base_url"):
        monkeypatch.setattr(settings, k, "")
    from app import ai_local
    monkeypatch.setitem(ai_local._pull, "done", True)
    monkeypatch.setitem(ai_local._pull, "model", None)
    yield srv
    srv.shutdown()


def wait_pull(authed):
    for _ in range(100):
        p = authed.get(URL).json()["pull"]
        if p and p["done"]:
            return p
        time.sleep(0.05)
    raise AssertionError("pull did not finish")


def test_not_configured_and_unreachable(authed, monkeypatch):
    monkeypatch.setattr(settings, "ollama_url", "")
    d = authed.get(URL).json()
    assert d["configured"] is False and d["models"] == []
    monkeypatch.setattr(settings, "ollama_url", "http://127.0.0.1:9")
    d = authed.get(URL).json()
    assert d["configured"] is True and d["reachable"] is False
    assert authed.post(f"{URL}/pull", json={"model": "qwen2.5:3b"}).status_code == 503


def test_lists_installed_models_and_marks_catalog(authed, ollama):
    d = authed.get(URL).json()
    assert d["reachable"] and d["models"] == [{"name": "llama3.2:3b", "size_gb": 2.0}] and d["connection"] is None
    inst = {c["name"]: c["installed"] for c in d["catalog"]}
    assert inst["llama3.2:3b"] is True and inst["qwen2.5:3b"] is False


def test_use_creates_the_connection_once_and_switches_the_model(authed, ollama):
    assert authed.post(f"{URL}/use", json={"model": "qwen2.5:3b"}).status_code == 409  # not downloaded yet
    ollama.models["qwen2.5:3b"] = 1_900_000_000
    d = authed.post(f"{URL}/use", json={"model": "llama3.2:3b"}).json()
    assert d["connection"]["model"] == "llama3.2:3b" and d["connection"]["is_default"] is True
    d = authed.post(f"{URL}/use", json={"model": "qwen2.5:3b"}).json()
    assert d["connection"]["model"] == "qwen2.5:3b"
    with appdb.SessionLocal() as s:
        row = s.query(AiProfile).one()  # no duplicates
        assert row.locality == "local" and row.provider == "openai" and row.api_key_enc == "" and row.base_url.endswith("/v1")
        assert ai.describe("capture", s)["model"] == "qwen2.5:3b"
    audit = [a["action"] for a in authed.get("/api/hub/audit", params={"action": "system.ai.local"}).json()]
    assert "system.ai.local.use" in audit


def test_use_without_default_keeps_the_current_default(authed, ollama):
    authed.post(f"{URL}/use", json={"model": "llama3.2:3b", "as_default": False})
    assert authed.get("/api/system/ai").json()["default"]["profile"] is None


def test_pull_reports_progress_and_installs(authed, ollama):
    r = authed.post(f"{URL}/pull", json={"model": "qwen2.5:3b"})
    assert r.status_code == 202
    p = wait_pull(authed)
    assert p["error"] == "" and p["status"] == "success" and ollama.pulled == ["qwen2.5:3b"]
    assert "qwen2.5:3b" in [m["name"] for m in authed.get(URL).json()["models"]]


def test_pull_errors_are_polish_and_names_are_validated(authed, ollama):
    assert authed.post(f"{URL}/pull", json={"model": "x; rm -rf /"}).status_code == 422
    assert authed.post(f"{URL}/pull", json={"model": "../etc"}).status_code == 422
    authed.post(f"{URL}/pull", json={"model": "bad-model"})
    p = wait_pull(authed)
    assert "Nie udało się pobrać" in p["error"]


def test_delete_refuses_the_active_model(authed, ollama):
    ollama.models["qwen2.5:3b"] = 1
    authed.post(f"{URL}/use", json={"model": "llama3.2:3b"})
    assert authed.post(f"{URL}/delete", json={"model": "llama3.2:3b"}).status_code == 409
    d = authed.post(f"{URL}/delete", json={"model": "qwen2.5:3b"}).json()
    assert [m["name"] for m in d["models"]] == ["llama3.2:3b"]
    assert authed.post(f"{URL}/delete", json={"model": "nie-ma"}).status_code == 404


def test_needs_login(client, ollama):
    assert client.get(URL).status_code == 401
