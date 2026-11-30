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


# --- accepts ("Utwórz z…") and capture ("Dodaj zdaniem") --------------------------------------------------------------
class NoteIn(BaseModel):
    content: str


def make_with(manifest_extra, other=None):
    """Module `demo` with action `add` (input NoteIn) and a quick form `new` with the field `content`."""
    module = Module()
    module.action("add", input=NoteIn)(lambda ctx, data: {})
    manifest = {**BASE, "actions": [{"name": "add", "description": "x"}],
                "quick": [{"id": "new", "title": "Nowa", "action": "add", "fields": [{"name": "content", "label": "Treść"}]}],
                **manifest_extra}
    hub = Hub()
    for m in other or []:
        hub.manifests[m["id"]] = m
    hub.register(validate_manifest(manifest, "demo"), module)
    return hub


CAP = {"kind": "note", "title": "Notatka", "keywords": ["notatka"], "action": "add", "map": {"title": "content"}}
ACC = {"id": "from_item", "from": ["item"], "title": "Notatka", "quick": "new", "map": {"body": "content"}}


def test_good_accepts_and_capture_load():
    hub = make_with({"capture": CAP, "accepts": [ACC]})
    assert hub.manifests["demo"]["capture"]["kind"] == "note"


@pytest.mark.parametrize("extra,message", [
    ({"accepts": [{**ACC, "quick": "nope"}]}, "unknown quick"),
    ({"accepts": [{**ACC, "map": {"body": "title"}}]}, "not fields of quick"),
    ({"accepts": [ACC, ACC]}, "must be unique"),
    ({"capture": {**CAP, "action": "nope"}}, "unknown action"),
    ({"capture": {**CAP, "map": {"title": "missing"}}}, "not in the action input"),
    ({"capture": {**CAP, "map": {"quantity": "content", "title": "content"}, "requires": ["due"]}}, "map` has no due"),
])
def test_accepts_and_capture_must_match_the_code(extra, message):
    with pytest.raises(ValueError, match=message):
        make_with(extra)


def test_capture_must_fill_the_required_fields_of_its_action():
    class Two(BaseModel):
        content: str
        author: str  # required and not mapped

    module = Module()
    module.action("add", input=Two)(lambda ctx, data: {})
    manifest = {**BASE, "actions": [{"name": "add", "description": "x"}], "capture": CAP}
    with pytest.raises(ValueError, match="required fields"):
        Hub().register(validate_manifest(manifest, "demo"), module)


def test_capture_cannot_use_an_action_that_needs_confirmation():
    module = Module()
    module.action("add", input=NoteIn)(lambda ctx, data: {})
    manifest = {**BASE, "actions": [{"name": "add", "description": "x", "confirm": True}], "capture": CAP}
    with pytest.raises(ValueError, match="needs confirmation"):
        Hub().register(validate_manifest(manifest, "demo"), module)


def test_capture_kind_and_keywords_belong_to_one_module():
    taken = {**BASE, "id": "other", "capture": {**CAP, "keywords": ["zapisz"]}}
    with pytest.raises(ValueError, match="already taken"):
        make_with({"capture": CAP}, other=[taken])  # same kind
    taken = {**BASE, "id": "other", "capture": {**CAP, "kind": "task", "keywords": ["notatka"]}}
    with pytest.raises(ValueError, match="already taken"):
        make_with({"capture": CAP}, other=[taken])  # same keyword


@pytest.mark.parametrize("bad", [
    {"kind": "alarm"},  # the parser's vocabulary is closed: task, event, shopping, note
    {"keywords": ["Nota"]}, {"keywords": []}, {"map": {"colour": "x"}}, {"surprise": 1},
])
def test_capture_schema_rejects(bad):
    with pytest.raises(ManifestError):
        validate_manifest({**BASE, "capture": {**CAP, **bad}}, "demo")


def test_accepts_schema_rejects():
    for bad in ({"from": ["mail"]}, {"map": {"colour": "content"}}, {"order": -1}, {"surprise": 1}):
        with pytest.raises(ManifestError):
            validate_manifest({**BASE, "accepts": [{**ACC, **bad}]}, "demo")


def test_real_modules_registry_for_the_ui(authed):
    r = authed.get("/api/hub/registry").json()
    assert [(a["module"], a["title"], a["quick"], a["map"]) for a in r["accepts"]] == [
        ("tasks", "Zadanie", "tasks.new", {"title": "title"}),
        ("calendar", "Wydarzenie", "calendar.new", {"title": "title"}),
        ("notes", "Notatka", "notes.new", {"body": "content"}),
    ]
    assert {c["kind"]: c["module"] for c in r["capture"]} == {"task": "tasks", "event": "calendar", "shopping": "shopping", "note": "notes"}


def test_a_kind_without_its_module_is_unavailable_not_a_crash():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from app.capture import parse
    from kinds import KINDS

    waw = ZoneInfo("Europe/Warsaw")
    now = datetime(2026, 11, 26, 10, 0, tzinfo=waw)
    no_shop = {k: v for k, v in KINDS.items() if k != "shopping"}
    r = parse("kup mleko", waw, now, None, no_shop)
    assert r["kind"] == "task" and r["action"] == "tasks.add_task"  # nothing sells groceries now: it is just a task
    no_notes = {k: v for k, v in KINDS.items() if k != "note"}
    r = parse("jutro o 9 dentysta", waw, now, None, {k: v for k, v in KINDS.items() if k != "event"})
    assert r["kind"] == "task"  # no calendar: a timed sentence is a task with a time
    assert parse("notatka: coś", waw, now, None, no_notes)["kind"] == "task"  # "notatka" is no keyword without the notes module
    r = parse("coś", waw, now, "task", {})
    assert r["problem"] == "unavailable" and r["action"] is None


def test_unknown_forced_kind_is_rejected(authed):
    r = authed.post("/api/hub/capture/parse", json={"text": "coś", "kind": "alarm"})
    assert r.status_code == 422
    assert authed.post("/api/hub/capture/parse", json={"text": "coś", "kind": "note"}).json()["action"] == "notes.create"


def test_accepts_limits_come_from_the_action_schema(authed):
    r = authed.get("/api/hub/registry").json()
    limits = {a["module"]: a["limits"] for a in r["accepts"]}
    assert limits["tasks"]["title"] == 300 and limits["calendar"]["title"] == 200  # what the old UI hard-coded
    assert limits["notes"]["body"] > 1000
    assert [c["kind"] for c in r["capture"]] == ["task", "event", "shopping", "note"]  # stable order for the UI
    assert {c["kind"]: c["saved"] for c in r["capture"]}["shopping"] == "Dodano do zakupów"


# --- assistant hints and item names come from the manifests -------------------------------------------------------------
def test_prompt_hints_are_only_for_the_modules_the_assistant_can_use(authed):
    from app import db
    from app.hub import hub
    from modules.assistant.backend import service

    with db.SessionLocal() as s:
        ctx = service.Ctx(s, "assistant", hub)
        only_tasks = service.module_hints(ctx, {"tasks"})
        assert len(only_tasks) == 1 and "tasks__add_task" in only_tasks[0] and "calendar__create_event" not in only_tasks[0]
        every = " ".join(service.module_hints(ctx, {"calendar", "tasks", "shopping", "notes", "links"}))
        for tool in ("calendar__create_event", "tasks__add_task", "shopping__add_item", "notes__create", "links__link", "calendar__delete_event"):
            assert tool in every
        assert service.module_hints(ctx, {"mail"}) == []  # mail has no hint (and a closed gate)
        prompt = service.system_prompt(ctx, "UTC", ["Zadania"], [], only_tasks)
        assert "tasks__add_task" in prompt and "shopping__add_item" not in prompt  # a module that is not there is not mentioned


def test_every_hint_names_tools_that_exist(authed):
    """A hint that names a tool no action provides would send the model after something missing."""
    import json
    import re
    from pathlib import Path

    from app.hub import hub

    for path in sorted((Path(__file__).parents[2] / "modules").glob("*/manifest.json")):
        m = json.loads(path.read_text(encoding="utf-8"))
        for tool in re.findall(r"\b([a-z]+__[a-z_]+)\b", m.get("assistant", {}).get("hint", "")):
            assert tool.replace("__", ".") in hub.actions, f"{m['id']}: hint names {tool}"


def test_resolve_names_an_existing_item_by_ref(authed):
    t = authed.post("/api/m/tasks", json={"title": "Zapłacić za prąd"}).json()["id"]
    assert authed.get("/api/hub/resolve", params={"ref": f"tasks:{t}"}).json()["title"] == "Zapłacić za prąd"
    assert authed.get("/api/hub/resolve", params={"ref": "tasks:9999"}).status_code == 404
    assert authed.get("/api/hub/resolve", params={"ref": "nonsense"}).status_code == 422


def test_alarm_actions_are_named_for_the_assistant_card(authed):
    items = {i["module"]: i for i in authed.get("/api/hub/registry").json()["items"]}
    assert items["alarms"]["actions"] == {"create": "create", "update": "set_enabled", "id_field": "id"}
    assert items["calendar"]["actions"]["delete"] == "delete_event" and items["calendar"]["actions"]["id_field"] == "id"


# --- AI functions declared by modules (manifest `ai`) ---------------------------------------------------------------------
def test_ai_functions_are_the_core_ones_plus_what_modules_declare(authed):
    from app.ai_uses import BY_KEY, USES

    assert [u.key for u in USES] == ["assistant", "capture", "autofill", "news", "mail", "test"]  # the order the settings always had
    assert BY_KEY["assistant"].needs_tools and BY_KEY["mail"].private and not BY_KEY["news"].private
    out = authed.get("/api/system/ai").json()
    assert [u["key"] for u in out["uses"]] == [u.key for u in USES]


def test_ai_declaration_rules():
    entry = {"key": "summaries", "label": "Streszczenia", "description": "x"}
    with pytest.raises(ValueError, match="ai.complete"):
        make({"ai": [entry]})
    with pytest.raises(ValueError, match="already used"):
        make({"permissions": ["ai.complete"], "ai": [{**entry, "key": "capture"}]})  # the core's own function
    with pytest.raises(ValueError, match="unique"):
        make({"permissions": ["ai.complete"], "ai": [entry, entry]})
    other = Hub()
    other.manifests["x"] = {**BASE, "id": "x", "ai": [entry]}
    module = Module()
    with pytest.raises(ValueError, match="already used"):
        other.register(validate_manifest({**BASE, "permissions": ["ai.complete"], "ai": [entry]}, "demo"), module)


def test_a_module_can_add_a_function_and_a_reset_takes_only_its_own_back():
    from app import ai_uses

    hub = make({"permissions": ["ai.complete"], "ai": [{"key": "digest", "label": "Streszczenia", "description": "x", "order": 45}]})
    assert "digest" in ai_uses.BY_KEY and [u.key for u in ai_uses.USES].index("digest") > [u.key for u in ai_uses.USES].index("news")
    Hub()  # another hub (as the tests build them) must not take it away
    assert "digest" in ai_uses.BY_KEY
    hub.reset()
    assert "digest" not in ai_uses.BY_KEY and "capture" in ai_uses.BY_KEY


def test_ai_schema_rejects():
    base = {"key": "digest", "label": "L", "description": "d"}
    for bad in ({"key": "Bad Key"}, {"label": ""}, {"surprise": 1}, {"order": -1}):
        with pytest.raises(ManifestError):
            validate_manifest({**BASE, "ai": [{**base, **bad}]}, "demo")


# --- default dashboard and phone tab bar come from the manifests -------------------------------------------------------------
def test_default_dashboard_is_what_the_manifests_curate(authed):
    items = authed.get("/api/hub/layout").json()["items"]
    assert [(i["module"], i["widget"]) for i in items] == [
        ("brief", "today"), ("weather", "current"), ("mail", "unread_count"), ("shopping", "summary"), ("alarms", "next"), ("notes", "recent")]


def test_default_tabs_are_declared_in_order(authed):
    assert [n["module"] for n in authed.get("/api/hub/registry").json()["nav"]] == ["tasks", "calendar", "notes"]


def test_nav_and_dashboard_order_schema():
    for bad in ({"tabbar_default": "yes"}, {"order": 5000}, {"surprise": 1}):
        with pytest.raises(ManifestError):
            validate_manifest({**BASE, "nav": bad}, "demo")
    widget = {"id": "w", "title": "W", "sizes": ["1x1"], "default": "1x1"}
    validate_manifest({**BASE, "widgets": [{**widget, "dashboard_order": 10}]}, "demo")
    with pytest.raises(ManifestError):
        validate_manifest({**BASE, "widgets": [{**widget, "dashboard_order": -1}]}, "demo")


# --- sections of the morning brief (manifest `brief`) ----------------------------------------------------------------------
class DaysIn(BaseModel):
    days: int = 1


BRIEF = {"section": "stuff", "title": "Rzeczy", "action": "read", "input": {"days": 2}}


def make_brief(spec, readonly=True, confirm=False, other=None, model=DaysIn):
    module = Module()
    module.action("read", input=model)(lambda ctx, data: [])
    manifest = {**BASE, "actions": [{"name": "read", "description": "x", "readonly": readonly, "confirm": confirm}], "brief": spec}
    hub = Hub()
    for m in other or []:
        hub.manifests[m["id"]] = m
    hub.register(validate_manifest(manifest, "demo"), module)
    hub.modules.append({"id": "demo", "name": "Demo", "status": "ok"})
    return hub


def test_brief_section_is_registered_with_its_call():
    hub = make_brief(BRIEF)
    assert registry.brief_sections(hub) == {"stuff": {"module": "demo", "title": "Rzeczy", "href": "#/demo", "action": "demo.read",
                                                       "input": {"days": 2}, "default": True}}


@pytest.mark.parametrize("kwargs,message", [
    ({"spec": {**BRIEF, "action": "nope"}}, "unknown action"),
    ({"spec": BRIEF, "readonly": False}, "readonly"),  # the brief calls it without asking anyone
    ({"spec": BRIEF, "confirm": True}, "readonly"),
    ({"spec": {**BRIEF, "input": {"days": "tomorrow"}}}, "bad input"),
    ({"spec": {**BRIEF, "input": {"days": 1}}, "model": None}, "takes no input"),
    ({"spec": BRIEF, "other": [{**BASE, "id": "other", "brief": BRIEF}]}, "already declared"),
])
def test_brief_declaration_must_be_safe_and_valid(kwargs, message):
    with pytest.raises(ValueError, match=message):
        make_brief(**kwargs)


def test_brief_sections_of_real_modules_keep_their_order_and_defaults(authed):
    from app.hub import hub

    sections = registry.brief_sections(hub)
    assert list(sections) == ["weather", "calendar", "tasks", "mail", "shopping", "news"]
    assert [k for k, v in sections.items() if v["default"]] == ["weather", "calendar", "tasks", "mail", "shopping"]
    assert sections["tasks"]["input"] == {"scope": "soon", "days": 2, "limit": 50}
    assert all(hub.actions[v["action"]].readonly for v in sections.values())


def test_brief_skips_a_section_whose_module_is_gone(authed):
    from app.hub import hub
    from app.registry import brief_sections

    hub.modules[[m["id"] for m in hub.modules].index("weather")]["status"] = "error"
    try:
        assert "weather" not in brief_sections(hub)
    finally:
        hub.modules[[m["id"] for m in hub.modules].index("weather")]["status"] = "ok"


# --- events: the page, the notification button and the action announce the same thing ---------------------------------------
@pytest.fixture()
def probe():
    """A listener on the hub bus, as a module with `@module.on` would be."""
    from app.hub import hub

    seen = []
    keys = ("tasks.task_created", "tasks.task_done", "calendar.event_created")
    for k in keys:
        hub.subscribers.setdefault(k, []).append(("probe", lambda ctx, payload, k=k: seen.append((k, payload))))
    yield seen
    for k in keys:
        hub.subscribers[k] = [s for s in hub.subscribers[k] if s[0] != "probe"]


def test_task_events_are_the_same_from_the_page_and_from_the_action(authed, probe):
    page = authed.post("/api/m/tasks", json={"title": "Z trasy"}).json()
    act = authed.post("/api/hub/actions/tasks.add_task", json={"input": {"title": "Z akcji"}}).json()["result"]
    created = [p for k, p in probe if k == "tasks.task_created"]
    assert [sorted(p) for p in created] == [["due", "id", "title"]] * 2
    assert [p["id"] for p in created] == [page["id"], act["id"]]
    probe.clear()
    authed.post(f"/api/m/tasks/{page['id']}/done", json={"done": True})  # also what the notification button calls
    authed.post("/api/hub/actions/tasks.complete_task", json={"input": {"id": act["id"]}})
    done = [p for k, p in probe if k == "tasks.task_done"]
    assert [p["id"] for p in done] == [page["id"], act["id"]] and all(sorted(p) == ["id", "title"] for p in done)
    probe.clear()
    authed.post(f"/api/m/tasks/{page['id']}/done", json={"done": True})  # already done: nothing new happened
    assert probe == []


def test_event_created_is_the_same_from_the_page_and_from_the_action(authed, probe):
    body = {"title": "Spotkanie", "start": "2030-01-01T10:00:00Z"}
    page = authed.post("/api/m/calendar", json=body).json()
    act = authed.post("/api/hub/actions/calendar.create_event", json={"input": body}).json()["result"]
    got = [p for k, p in probe if k == "calendar.event_created"]
    assert [p["id"] for p in got] == [page["id"], act["id"]] and all(sorted(p) == ["id", "start", "title"] for p in got)


def test_a_failing_listener_does_not_break_the_page(authed):
    from app.hub import hub

    hub.subscribers.setdefault("tasks.task_created", []).append(("bad", lambda ctx, payload: 1 / 0))
    try:
        assert authed.post("/api/m/tasks", json={"title": "Mimo błędu"}).status_code == 201
    finally:
        hub.subscribers["tasks.task_created"] = [s for s in hub.subscribers["tasks.task_created"] if s[0] != "bad"]
