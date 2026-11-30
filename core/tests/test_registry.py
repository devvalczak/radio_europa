"""Manifest `items` / `assistant`: the loader keeps them in line with the code, the registry reads them."""

import logging

import pytest
from pydantic import BaseModel

from app import registry
from app.contract import ManifestError, validate_manifest
from app.hub import Hub
from app.sdk import Module

class Thing:  # stands in for the ORM class of the item type
    pass


BASE = {"contract": 1, "id": "demo", "name": "Demo", "version": "1.0.0"}
ITEM = {"type": "thing", "label": "Rzecz", "href": "#/demo?id={id}"}


class IdIn(BaseModel):
    id: int


def make(manifest_extra=None, hooks=(), actions=(), gate=False, strict=False, bind=True):
    """A Hub with one module `demo`; `hooks` names the Module hooks to set in code."""
    module = Module()
    for name in hooks:
        {
            "search": lambda: module.search(lambda ctx, q, limit: []),
            "resolve": lambda: module.resolve(lambda ctx, ids: {}),
            "agenda": lambda: module.agenda(lambda ctx, start, end, tz: []),
            "reminders": lambda: module.reminders(lambda db, now: []),
        }[name]()
    for name in actions:
        module.action(name, input=IdIn)(lambda ctx, data: {})
    if gate:
        module.assistant_access(lambda ctx: True)
    if bind and (manifest_extra or {}).get("items"):
        module.item(Thing)
    manifest = {**BASE, "permissions": ["push.send"], **(manifest_extra or {})}
    manifest["actions"] = manifest.get("actions") or [{"name": a, "description": "x"} for a in actions]
    hub = Hub()
    hub.strict_integration = strict
    hub.register(validate_manifest(manifest, "demo"), module)
    hub.modules.append({"id": "demo", "name": "Demo", "status": "ok"})
    return hub


# --- schema ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("item", [
    {**ITEM, "href": "#/other?id={id}"},  # must open this module's page
    {**ITEM, "href": "#/demo"},  # needs ?id={id}
    {**ITEM, "capabilities": ["search", "teleport"]},
    {**ITEM, "open": "sideways"},
    {**ITEM, "actions": {"update": "upd"}},  # a role without id_field
    {**ITEM, "surprise": 1},
    {"type": "thing", "label": "Rzecz"},  # href is required
])
def test_bad_items_are_rejected(item):
    with pytest.raises(ManifestError):
        validate_manifest({**BASE, "items": [item]}, "demo")


def test_only_one_item_type_per_module_for_now():
    with pytest.raises(ManifestError):  # refs are "<module>:<id>" without a type
        validate_manifest({**BASE, "items": [ITEM, {**ITEM, "type": "other"}]}, "demo")


def test_good_item_is_valid():
    m = validate_manifest({**BASE, "items": [{**ITEM, "capabilities": ["search", "resolve"], "open": "highlight"}]}, "demo")
    assert m["items"][0]["type"] == "thing"


# --- loader: manifest and code must agree -------------------------------------------------------------------------
def test_capabilities_must_match_hooks():
    make({"items": [{**ITEM, "capabilities": ["search", "resolve"]}]}, hooks=["search", "resolve"])
    with pytest.raises(ValueError, match="capabilities differ"):  # declared but missing in code
        make({"items": [{**ITEM, "capabilities": ["search", "agenda"]}]}, hooks=["search"])
    with pytest.raises(ValueError, match="capabilities differ"):  # in code but not declared
        make({"items": [{**ITEM, "capabilities": ["search"]}]}, hooks=["search", "resolve"])


def test_undeclared_hooks_warn_then_fail_when_strict(caplog):
    with caplog.at_level(logging.WARNING, logger="jarvis.hub"):
        make(hooks=["resolve"])
    assert any("not declared" in r.message for r in caplog.records)
    with pytest.raises(ValueError, match="not declared"):
        make(hooks=["resolve"], strict=True)


def test_search_alone_needs_no_item_declaration():
    make(hooks=["search"], strict=True)  # global search hits can be external links (news): no item type


def test_item_needs_its_orm_class_in_code():
    with pytest.raises(ValueError, match="module.item"):
        make({"items": [ITEM]}, bind=False)


def test_item_actions_must_exist_and_take_the_id():
    ok = {**ITEM, "actions": {"update": "upd", "id_field": "id"}}
    make({"items": [ok]}, actions=["upd"])
    with pytest.raises(ValueError, match="unknown action"):
        make({"items": [{**ITEM, "actions": {"delete": "nope", "id_field": "id"}}]}, actions=["upd"])
    with pytest.raises(ValueError, match="no field"):
        make({"items": [{**ITEM, "actions": {"update": "upd", "id_field": "key"}}]}, actions=["upd"])


def test_assistant_gate_must_be_declared_both_ways():
    make({"assistant": {"gated": True}}, gate=True)
    with pytest.raises(ValueError, match="needs @module.assistant_access"):
        make({"assistant": {"gated": True}})
    with pytest.raises(ValueError, match="not declared"):
        make(gate=True, strict=True)


# --- registry ---------------------------------------------------------------------------------------------------------
def test_registry_reads_the_manifest():
    hub = make({"items": [{**ITEM, "capabilities": ["resolve"], "open": "highlight", "autofill": True}]}, hooks=["resolve"])
    (item,) = registry.items(hub)
    assert item["module"] == "demo" and item["label"] == "Rzecz" and item["module_name"] == "Demo"
    assert item["linkable"] and item["open"] == "highlight" and item["autofill"]


def test_registry_skips_modules_that_failed_and_items_without_resolve():
    hub = make({"items": [{**ITEM, "capabilities": ["search"]}]}, hooks=["search"])
    assert registry.items(hub)[0]["linkable"] is False  # no resolve: cannot be linked or tagged
    hub.modules[0]["status"] = "error"
    assert registry.items(hub) == []


def test_ref_from_href_follows_the_declaration():
    hub = make({"items": [{**ITEM, "capabilities": ["search"]}]}, hooks=["search"])
    assert registry.ref_from_href(hub, "demo", "#/demo?id=7") == "demo:7"
    assert registry.ref_from_href(hub, "demo", "#/demo?id=x") is None
    assert registry.ref_from_href(hub, "demo", "https://example.com") is None
    assert registry.ref_from_href(hub, "other", "#/other?id=1") is None  # no declaration, no ref


def test_registry_endpoint_needs_login(client):
    assert client.get("/api/hub/registry").status_code in (401, 403)


def test_registry_endpoint_lists_items(authed):
    r = authed.get("/api/hub/registry")
    assert r.status_code == 200
    assert isinstance(r.json()["items"], list)


def test_real_modules_declare_their_items(authed):
    items = {i["module"]: i for i in authed.get("/api/hub/registry").json()["items"]}
    assert set(items) == {"notes", "tasks", "calendar", "alarms", "mail", "shopping", "news"}
    assert items["tasks"]["capabilities"] == ["search", "resolve", "agenda", "reminders"]
    assert items["tasks"]["autofill"] and items["tasks"]["actions"]["complete"] == "complete_task"
    assert items["alarms"]["open"] == "edit" and items["news"]["open"] == "highlight"
    assert all(i["linkable"] for i in items.values())
    assert all(i["href"] == f"#/{i['module']}?id={{id}}" for i in items.values())


def test_mail_is_gated_in_its_manifest():
    import json
    from pathlib import Path

    m = json.loads((Path(__file__).parents[2] / "modules" / "mail" / "manifest.json").read_text(encoding="utf-8"))
    assert m["assistant"]["gated"] is True


def test_ssh_has_no_hub_surface():
    """The shell must never be reachable by the assistant or another module: no actions, no accepts, no items."""
    import json
    from pathlib import Path

    m = json.loads((Path(__file__).parents[2] / "modules" / "ssh" / "manifest.json").read_text(encoding="utf-8"))
    for key in ("actions", "accepts", "capture", "items", "quick", "brief"):
        assert not m.get(key), key


# --- one gate for the AI ----------------------------------------------------------------------------------------------
def test_assistant_hidden_is_the_single_decision(authed):
    from app import db
    from app.hub import hub

    with db.SessionLocal() as s:
        assert hub.assistant_hidden(s) == {"mail"}  # no consent yet
        assert all(a.module != "mail" for a in hub.assistant_actions(s))
    assert authed.put("/api/m/mail/settings", json={"allow_ai": True}).status_code == 200
    with db.SessionLocal() as s:
        assert hub.assistant_hidden(s) == set()
        assert any(a.module == "mail" for a in hub.assistant_actions(s))


def test_failing_gate_closes_its_module():
    hub = make({"assistant": {"gated": True}}, gate=True)

    def boom(ctx):
        raise RuntimeError("nope")

    hub.assistant_gates["demo"] = boom
    from app import db

    with db.SessionLocal() as s:
        assert hub.assistant_hidden(s) == {"demo"}


def test_assistant_state_and_prompt_come_from_the_manifest(authed):
    state = authed.get("/api/m/assistant/chat").json()
    assert state["gated"] == [{"id": "mail", "name": "Poczta"}]
    from app import db
    from app.hub import hub
    from modules.assistant.backend import service

    with db.SessionLocal() as s:
        ctx = service.Ctx(s, "assistant", hub)
        notices = service.gate_notices(ctx)
        assert len(notices) == 1 and "Poczta jest dla Ciebie niedostępna" in notices[0]
        assert "Poczta jest dla Ciebie niedostępna" in service.system_prompt(ctx, "UTC", ["Zadania"], notices)
        assert "niedostępna" not in service.system_prompt(ctx, "UTC", ["Zadania"], [])
