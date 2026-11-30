"""Ustawienia → AI → Modele lokalne: zarządzanie Ollamą (lista, pobieranie, usuwanie, przełączanie modelu).

Adres Ollamy pochodzi z konfiguracji serwera (`JARVIS_OLLAMA_URL`), nie od użytkownika, więc nie ma tu ryzyka SSRF
ani przekierowania promptów — dlatego zmiana aktywnego modelu nie wymaga kodu 2FA (jak edycja nazwy modelu w połączeniu).
Połączenie „Ollama (lokalny)” (dostawca openai, adres `<ollama>/v1`, bez klucza) tworzymy sami przy pierwszym użyciu modelu;
przełączenie modelu to zmiana pola `model` tego połączenia. Trasy HTTP, nie akcje hubu: asystent AI nie pobiera ani nie usuwa modeli."""

import json
import logging
import re
import threading

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import ai
from .ai_uses import DEFAULT
from .auth import require_user
from .config import settings
from .db import get_db
from .models import AiProfile, AiRoute, User
from .system_api import _audit

log = logging.getLogger("jarvis.ai")
router = APIRouter(prefix="/system/ai/local", tags=["ai"], dependencies=[Depends(require_user)])

CONN_NAME = "Ollama (lokalny)"
MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}$")

# Orientacyjnie, pod laptop ≤ 8 GB RAM bez GPU. Rozmiary to przybliżony rozmiar pobrania; `tools` = model umie wywoływać narzędzia
# (potrzebne asystentowi). Lista nie była sprawdzona na żywo — dowolną inną nazwę z ollama.com/library można wpisać ręcznie.
CATALOG = [
    {"name": "qwen2.5:1.5b", "size_gb": 1.0, "tools": True, "note": "Najszybszy; do „Dodaj zdaniem” i prostych streszczeń."},
    {"name": "llama3.2:3b", "size_gb": 2.0, "tools": True, "note": "Dobry kompromis szybkości i jakości, polski przeciętny."},
    {"name": "qwen2.5:3b", "size_gb": 1.9, "tools": True, "note": "Zwykle lepszy po polsku niż Llama 3.2 przy tym samym rozmiarze."},
    {"name": "gemma3:4b", "size_gb": 3.3, "tools": False, "note": "Dobry język, ale bez narzędzi (asystent nie zmieni danych)."},
    {"name": "qwen3:4b", "size_gb": 2.6, "tools": True, "note": "Nowszy, „myśli” przed odpowiedzią, więc wolniejszy."},
    {"name": "qwen2.5:7b", "size_gb": 4.7, "tools": True, "note": "Najlepsza jakość z tej listy; przy 8 GB RAM wolny i ciasny."},
]

_lock = threading.Lock()
_pull: dict = {"model": None, "status": "", "total": 0, "completed": 0, "error": "", "done": True, "cancel": False}


def _base() -> str:
    return (settings.ollama_url or "").strip().rstrip("/")


def _tags(base: str) -> list[dict] | None:
    """Installed models, or None when Ollama does not answer."""
    try:
        r = httpx.get(f"{base}/api/tags", timeout=4)
        r.raise_for_status()
        out = []
        for m in r.json().get("models") or []:
            if isinstance(m, dict) and isinstance(m.get("name"), str):
                out.append({"name": m["name"], "size_gb": round((m.get("size") or 0) / 1e9, 1)})
        return sorted(out, key=lambda m: m["name"])
    except (httpx.HTTPError, ValueError, AttributeError):
        return None


def _managed(db: Session, base: str) -> AiProfile | None:
    url = f"{base}/v1"
    return db.scalars(select(AiProfile).where(AiProfile.base_url == url).order_by(AiProfile.id)).first()


def _state(db: Session) -> dict:
    base = _base()
    if not base:
        return {"configured": False, "reachable": False, "models": [], "catalog": [], "connection": None, "pull": None}
    tags = _tags(base)
    installed = {m["name"] for m in tags or []}
    row = _managed(db, base)
    default = db.get(AiRoute, DEFAULT)
    with _lock:
        pull = None if _pull["model"] is None else {k: _pull[k] for k in ("model", "status", "total", "completed", "error", "done")}
    return {
        "configured": True, "reachable": tags is not None, "models": tags or [],
        "catalog": [{**c, "installed": c["name"] in installed or f"{c['name']}-instruct" in installed} for c in CATALOG],
        "connection": None if row is None else {"id": f"p{row.id}", "model": row.model, "enabled": row.enabled,
                                                "is_default": bool(default and default.profile_id == row.id)},
        "pull": pull,
    }


@router.get("")
def overview(db: Session = Depends(get_db)):
    return _state(db)


# --- download ------------------------------------------------------------------------------------------------
class ModelIn(BaseModel):
    model: str = Field(min_length=1, max_length=100)


def _name(model: str) -> str:
    model = model.strip()
    if not MODEL_RE.match(model):
        raise HTTPException(422, "Nazwa modelu może zawierać litery, cyfry oraz . _ : / - (np. qwen2.5:3b).")
    return model


def _pull_worker(base: str, model: str) -> None:
    def upd(**kw):
        with _lock:
            _pull.update(kw)

    try:
        with httpx.stream("POST", f"{base}/api/pull", json={"model": model, "stream": True}, timeout=httpx.Timeout(30, read=300)) as r:
            if r.status_code >= 400:
                upd(error="Ollama odrzuciła pobieranie (sprawdź nazwę modelu).", done=True)
                return
            for line in r.iter_lines():
                with _lock:
                    if _pull["cancel"]:
                        _pull.update(error="Pobieranie przerwano.", done=True)
                        return
                if not line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("error"):
                    upd(error="Nie udało się pobrać modelu (sprawdź nazwę i dostęp Ollamy do internetu).", done=True)
                    log.warning("ollama pull failed", extra={"model": model})
                    return
                if d.get("total"):  # layers come one after another; lines like "verifying" carry no size
                    upd(total=int(d["total"]), completed=int(d.get("completed") or 0))
                upd(status=str(d.get("status") or ""))
        upd(status="success", done=True)
        log.info("ollama model pulled", extra={"model": model})
    except httpx.HTTPError:
        upd(error="Połączenie z Ollamą przerwane podczas pobierania.", done=True)


@router.post("/pull", status_code=202)
def start_pull(body: ModelIn, user: User = Depends(require_user), db: Session = Depends(get_db)):
    base, model = _base(), _name(body.model)
    if not base:
        raise HTTPException(409, "Ollama nie jest skonfigurowana (JARVIS_OLLAMA_URL).")
    if _tags(base) is None:
        raise HTTPException(503, "Ollama nie odpowiada. Uruchom ją: make up-ai (produkcja) albo make dev-ai (rozwój).")
    with _lock:
        if not _pull["done"]:
            raise HTTPException(409, "Trwa już pobieranie innego modelu. Poczekaj albo je przerwij.")
        _pull.update(model=model, status="start", total=0, completed=0, error="", done=False, cancel=False)
    threading.Thread(target=_pull_worker, args=(base, model), daemon=True, name="ollama-pull").start()
    _audit(db, user, "system.ai.local.pull", {"model": model})
    return _state(db)


@router.post("/pull/cancel")
def cancel_pull(db: Session = Depends(get_db)):
    with _lock:
        _pull["cancel"] = True
    return _state(db)


# --- delete and switch ----------------------------------------------------------------------------------------
@router.post("/delete")
def delete_model(body: ModelIn, user: User = Depends(require_user), db: Session = Depends(get_db)):
    base, model = _base(), _name(body.model)
    row = _managed(db, base) if base else None
    if row is not None and row.model == model:
        raise HTTPException(409, "To aktywny model. Najpierw przełącz na inny.")
    try:
        r = httpx.request("DELETE", f"{base}/api/delete", json={"model": model}, timeout=15)
    except httpx.HTTPError:
        raise HTTPException(503, "Ollama nie odpowiada.") from None
    if r.status_code == 404:
        raise HTTPException(404, "Nie ma takiego modelu.")
    if r.status_code >= 400:
        raise HTTPException(502, "Ollama nie usunęła modelu.")
    _audit(db, user, "system.ai.local.delete", {"model": model})
    return _state(db)


class UseIn(ModelIn):
    as_default: bool = True  # also make the Ollama connection the app-wide default


@router.post("/use")
def use_model(body: UseIn, user: User = Depends(require_user), db: Session = Depends(get_db)):
    """Switch the model of the Ollama connection (created on first use) in one click."""
    base, model = _base(), _name(body.model)
    if not base:
        raise HTTPException(409, "Ollama nie jest skonfigurowana (JARVIS_OLLAMA_URL).")
    tags = _tags(base)
    if tags is None:
        raise HTTPException(503, "Ollama nie odpowiada.")
    if model not in {m["name"] for m in tags}:
        raise HTTPException(409, "Tego modelu nie ma jeszcze w Ollamie. Najpierw go pobierz.")
    row = _managed(db, base)
    if row is None:
        row = AiProfile(name=CONN_NAME, provider="openai", model=model, base_url=f"{base}/v1", api_key_enc="", locality="local", enabled=True)
        db.add(row)
        db.flush()
    row.model, row.enabled = model, True
    if body.as_default:
        route = db.get(AiRoute, DEFAULT)
        if route is None:
            db.add(AiRoute(use=DEFAULT, profile_id=row.id))
        else:
            route.profile_id = row.id
            if route.fallback_id == row.id:
                route.fallback_id = None
    db.commit()
    _audit(db, user, "system.ai.local.use", {"model": model, "default": body.as_default})
    return _state(db)
