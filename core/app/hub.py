"""The hub: registry of modules, actions, widgets and events, plus the audit log."""

import inspect
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from .db import SessionLocal
from .models import AuditLog
from . import ai_uses, links
from .sdk import AUTO_FIELDS, Ctx, Module, WidgetOpts

log = logging.getLogger("jarvis.hub")


class HubError(Exception):
    def __init__(self, status: int, code: str, detail: Any = None):
        super().__init__(code)
        self.status, self.code, self.detail = status, code, detail


@dataclass
class ActionDef:
    module: str
    name: str
    description: str
    confirm: bool
    handler: Callable
    input_model: type[BaseModel] | None
    readonly: bool = False  # only reads: the assistant may run it without asking
    assistant: bool = True  # offered to the AI assistant as a tool

    @property
    def full_name(self) -> str:
        return f"{self.module}.{self.name}"


# manifest `items[].capabilities` -> the Module attribute that holds the hook
HOOK_CAPABILITIES = {"search": "search_hook", "resolve": "resolve_hook", "agenda": "agenda_hook", "reminders": "reminder_hook"}


class Hub:
    # True: a module whose hooks are not declared in the manifest is rejected. False: only a warning in the log
    # (tests that build a bare Hub, or a migration period).
    strict_integration = True

    def __init__(self) -> None:
        self.reset()

    @property
    def running(self) -> list[dict]:
        """Status entries of the modules that loaded (the ones a broken module is not among): iterate this, not `modules`."""
        return [m for m in self.modules if m["status"] == "ok"]

    @property
    def running_ids(self) -> set[str]:
        return {m["id"] for m in self.running}

    def reset(self) -> None:
        for model in getattr(self, "_item_models", []):  # only what this hub registered, other hubs (tests) keep theirs
            links.ITEM_MODELS.pop(model, None)
        self._item_models: list[type] = []
        ai_uses.forget(getattr(self, "_ai_keys", []))  # same: only the functions this hub declared
        self._ai_keys: list[str] = []
        self.modules: list[dict] = []  # status entries for every module found, ok or not
        self.manifests: dict[str, dict] = {}
        self.actions: dict[str, ActionDef] = {}
        self.widgets: dict[tuple[str, str], Callable] = {}
        self.subscribers: dict[str, list[tuple[str, Callable]]] = {}
        self.reminder_hooks: list[tuple[str, Callable]] = []
        self.tasks: list[tuple[str, str, int, Callable]] = []  # (module, task id, every seconds, fn)
        self.diagnostics: list[tuple[str, str, str, bool, Callable]] = []  # (module, id, title, slow, fn)
        self.assistant_gates: dict[str, Callable] = {}  # module -> fn(ctx) -> bool
        self.searchers: list[tuple[str, Callable]] = []  # (module, fn(ctx, q, limit)) for the global search
        self.resolvers: list[tuple[str, Callable]] = []  # (module, fn(ctx, ids) -> {id: ListItem}) for links and tags
        self.agendas: list[tuple[str, Callable]] = []  # (module, fn(ctx, start, end, tz) -> [AgendaItem]) for the timeline

    # --- registration -------------------------------------------------------------
    def check(self, manifest: dict, module: Module) -> None:
        """Raise ValueError when code and manifest disagree. Registers nothing."""
        declared = {a["name"] for a in manifest.get("actions", [])}
        if declared != set(module.actions):
            raise ValueError(f"actions differ: manifest={sorted(declared)} code={sorted(module.actions)}")
        declared = {w["id"] for w in manifest.get("widgets", [])}
        if declared != set(module.widgets):
            raise ValueError(f"widgets differ: manifest={sorted(declared)} code={sorted(module.widgets)}")
        declared = set(manifest.get("events", {}).get("subscribes", []))
        if declared != set(module.subscriptions):
            raise ValueError(f"subscriptions differ: manifest={sorted(declared)} code={sorted(module.subscriptions)}")
        declared = {t["id"] for t in manifest.get("tasks", [])}
        if declared != set(module.tasks):
            raise ValueError(f"tasks differ: manifest={sorted(declared)} code={sorted(module.tasks)}")
        actions = {a["name"]: a for a in manifest.get("actions", [])}
        for q in manifest.get("quick", []):
            if q["action"] not in actions:
                raise ValueError(f"quick '{q['id']}': unknown action '{q['action']}'")
            if actions[q["action"]].get("confirm"):
                raise ValueError(f"quick '{q['id']}': action needs confirmation, not allowed as a quick action")
            model = module.actions[q["action"]][1]
            known = set(model.model_fields) if model else set()
            names = [f["name"] for f in q["fields"]]
            if len(set(names)) != len(names):
                raise ValueError(f"quick '{q['id']}': duplicate fields")
            if unknown := set(names) - known:
                raise ValueError(f"quick '{q['id']}': fields not in the action input: {sorted(unknown)}")
            required = {n for n, f in (model.model_fields.items() if model else []) if f.is_required()}
            if missing := required - set(names) - AUTO_FIELDS:
                raise ValueError(f"quick '{q['id']}': required fields missing from the form: {sorted(missing)}")
        if len({q["id"] for q in manifest.get("quick", [])}) != len(manifest.get("quick", [])):
            raise ValueError("quick ids must be unique")
        for w in manifest.get("widgets", []):
            if w["default"] not in w["sizes"]:
                raise ValueError(f"widget '{w['id']}': default size {w['default']} is not in sizes")
            if len({v["id"] for v in w.get("views", [])}) != len(w.get("views", [])):
                raise ValueError(f"widget '{w['id']}': view ids must be unique")
        has_public = module.public_router is not None and bool(module.public_router.routes)
        if has_public != ("public" in manifest):
            raise ValueError("public routes need manifest `public.reason` (and a declared `public` needs a public_router)")
        perms = manifest.get("permissions", [])
        if module.reminder_hook and "push.send" not in perms:
            raise ValueError("reminders need the 'push.send' permission")
        self._check_integration(manifest, module, actions)

    def _check_integration(self, manifest: dict, module: Module, actions: dict[str, dict]) -> None:
        """`items` / `assistant` of the manifest against the hooks and actions in code (same rule as actions/widgets:
        what is declared must exist and what exists must be declared). While `strict_integration` is off, hooks
        without a declaration only produce a warning in the log, so modules can be migrated one by one."""
        mid = manifest["id"]
        items = manifest.get("items", [])
        in_code = {cap for cap, attr in HOOK_CAPABILITIES.items() if getattr(module, attr)}
        if items:
            if module.item_model is None:
                raise ValueError("manifest `items` needs `module.item(Model)` in code (the ORM class of the item)")
            declared = set(items[0].get("capabilities", []))
            if declared != in_code:
                raise ValueError(f"item capabilities differ: manifest={sorted(declared)} code={sorted(in_code)}")
            acts = items[0].get("actions", {})
            for role, name in acts.items():
                if role == "id_field":
                    continue
                if name not in actions:
                    raise ValueError(f"item action '{role}': unknown action '{name}'")
                if role == "create":
                    continue  # creates a new item: there is no id to take
                model = module.actions[name][1]
                if model is None or acts["id_field"] not in model.model_fields:
                    raise ValueError(f"item action '{role}': input of '{name}' has no field '{acts['id_field']}'")
        elif in_code - {"search"}:  # search alone is a module-level hook (news hits are external links, no item type)
            msg = f"hooks {sorted(in_code - {'search'})} are not declared in manifest `items`"
            if self.strict_integration:
                raise ValueError(msg)
            log.warning("module %s: %s", mid, msg)
        self._check_accepts(manifest, module, actions)
        self._check_ai(manifest, module)
        self._check_brief(manifest, module, actions)
        gated = bool(manifest.get("assistant", {}).get("gated"))
        if gated and module.assistant_gate is None:
            raise ValueError("assistant.gated needs @module.assistant_access in code")
        if module.assistant_gate is not None and not gated:
            msg = "@module.assistant_access is not declared (assistant.gated)"
            if self.strict_integration:
                raise ValueError(msg)
            log.warning("module %s: %s", mid, msg)

    def _check_brief(self, manifest: dict, module: Module, actions: dict[str, dict]) -> None:
        """A section of the morning brief (manifest `brief`): the brief calls this action without asking anyone, so it must
        only read, and its input must be valid for it. The section id is unique across modules."""
        spec = manifest.get("brief")
        if spec is None:
            return
        action = actions.get(spec["action"])
        if action is None:
            raise ValueError(f"brief: unknown action '{spec['action']}'")
        if not action.get("readonly") or action.get("confirm"):
            raise ValueError("brief: the action must be readonly and need no confirmation")
        model = module.actions[spec["action"]][1]
        try:
            if model is not None:
                model.model_validate(spec.get("input", {}))
            elif spec.get("input"):
                raise ValueError("the action takes no input")
        except (ValidationError, ValueError) as exc:
            raise ValueError(f"brief: bad input for '{spec['action']}': {str(exc)[:200]}") from exc
        for other_id, other in self.manifests.items():
            if other_id != manifest["id"] and other.get("brief", {}).get("section") == spec["section"]:
                raise ValueError(f"brief: section '{spec['section']}' already declared by module '{other_id}'")

    def _check_ai(self, manifest: dict, module: Module) -> None:
        """Functions of the AI settings declared in `ai`: keys unique across the app and not the core's own; a module that
        calls ctx.ai needs the permission (the SDK enforces it, this makes the omission visible at load time)."""
        keys = [a["key"] for a in manifest.get("ai", [])]
        if len(set(keys)) != len(keys):
            raise ValueError("ai keys must be unique")
        taken = {u.key for u in ai_uses.CORE_USES} | {a["key"] for mid, m in self.manifests.items() if mid != manifest["id"] for a in m.get("ai", [])}
        if clash := set(keys) & taken:
            raise ValueError(f"ai keys already used: {sorted(clash)}")
        if keys and "ai.complete" not in manifest.get("permissions", []):
            raise ValueError("`ai` needs the 'ai.complete' permission")

    def _check_accepts(self, manifest: dict, module: Module, actions: dict[str, dict]) -> None:
        """`accepts` ("Utwórz z…") and `capture` ("Dodaj zdaniem") only point at things that exist, never at an action
        that needs confirmation, and cannot leave a required field of the action unfilled."""
        mid = manifest["id"]
        quick = {q["id"]: q for q in manifest.get("quick", [])}
        ids = [a["id"] for a in manifest.get("accepts", [])]
        if len(set(ids)) != len(ids):
            raise ValueError("accepts ids must be unique")
        for acc in manifest.get("accepts", []):
            q = quick.get(acc["quick"])
            if q is None:
                raise ValueError(f"accepts '{acc['id']}': unknown quick '{acc['quick']}'")
            if unknown := set(acc["map"].values()) - {f["name"] for f in q["fields"]}:
                raise ValueError(f"accepts '{acc['id']}': not fields of quick '{acc['quick']}': {sorted(unknown)}")
        cap = manifest.get("capture")
        if cap is None:
            return
        if cap["action"] not in actions:
            raise ValueError(f"capture: unknown action '{cap['action']}'")
        if actions[cap["action"]].get("confirm"):
            raise ValueError("capture: an action that needs confirmation cannot be used here")
        model = module.actions[cap["action"]][1]
        fields = set(model.model_fields) if model else set()
        if unknown := set(cap["map"].values()) - fields:
            raise ValueError(f"capture: fields not in the action input: {sorted(unknown)}")
        required = {n for n, f in (model.model_fields.items() if model else []) if f.is_required()}
        if missing := required - set(cap["map"].values()) - AUTO_FIELDS:
            raise ValueError(f"capture: required fields of the action are not mapped: {sorted(missing)}")
        if "due" in cap.get("requires", []) and "due" not in cap["map"]:
            raise ValueError("capture: `requires` due, but `map` has no due")
        for other_id, other in self.manifests.items():
            oc = other.get("capture")
            if other_id != mid and oc and (oc["kind"] == cap["kind"] or set(oc["keywords"]) & set(cap["keywords"])):
                raise ValueError(f"capture: kind or keywords already taken by module '{other_id}'")

    def register(self, manifest: dict, module: Module) -> None:
        self.check(manifest, module)
        mid = manifest["id"]
        self.manifests[mid] = manifest
        for a in manifest.get("actions", []):
            handler, model = module.actions[a["name"]]
            self.actions[f"{mid}.{a['name']}"] = ActionDef(
                mid, a["name"], a["description"], a.get("confirm", False), handler, model,
                a.get("readonly", False), a.get("assistant", True),
            )
        for wid, fn in module.widgets.items():
            self.widgets[(mid, wid)] = fn
        for event, fn in module.subscriptions.items():
            self.subscribers.setdefault(event, []).append((mid, fn))
        for t in manifest.get("tasks", []):
            self.tasks.append((mid, t["id"], t["every"], module.tasks[t["id"]]))
        if module.item_model is not None:
            links.ITEM_MODELS[module.item_model] = mid
            self._item_models.append(module.item_model)
        uses = [ai_uses.Use(a["key"], a["label"], a["description"], a.get("private", False), a.get("needs_tools", False), a.get("order", 100))
                for a in manifest.get("ai", [])]
        ai_uses.declare(uses)
        self._ai_keys += [u.key for u in uses]
        if module.reminder_hook:
            self.reminder_hooks.append((mid, module.reminder_hook))
        if module.assistant_gate:
            self.assistant_gates[mid] = module.assistant_gate
        if module.search_hook:
            self.searchers.append((mid, module.search_hook))
        if module.resolve_hook:
            self.resolvers.append((mid, module.resolve_hook))
        if module.agenda_hook:
            self.agendas.append((mid, module.agenda_hook))
        for did, (title, slow, fn) in module.diagnostics.items():
            self.diagnostics.append((mid, did, title, slow, fn))

    # --- assistant --------------------------------------------------------------------
    def assistant_hidden(self, db: Session) -> set[str]:
        """Loaded modules the AI must not see right now: their gate (manifest `assistant.gated`, e.g. mail: user
        consent) is closed. A gate that fails closes its module. The one place that decides; the assistant's tools and
        prompt, and the links module (tags, backlinks) all ask here."""
        hidden = set()
        for m in self.modules:
            gate = self.assistant_gates.get(m["id"])
            if m["status"] != "ok" or gate is None:
                continue
            try:
                if not gate(Ctx(db, m["id"], self)):
                    hidden.add(m["id"])
            except Exception:  # noqa: BLE001
                log.exception("assistant gate of %s failed", m["id"])
                hidden.add(m["id"])
        return hidden

    def assistant_actions(self, db: Session) -> list[ActionDef]:
        """Actions the AI assistant may use right now: manifest `assistant` not false, module loaded, gate open."""
        hidden = self.assistant_hidden(db)
        ok = self.running_ids
        return [a for a in self.actions.values() if a.assistant and a.module in ok and a.module not in hidden]

    # --- widgets --------------------------------------------------------------------
    def widget_spec(self, module: str, widget: str) -> dict | None:
        return next((w for w in self.manifests.get(module, {}).get("widgets", []) if w["id"] == widget), None)

    def render_widget(self, ctx: Ctx, widget: str, size: str | None = None, view: str | None = None) -> Any:
        """Calls the handler; size/view fall back to the manifest defaults. Raises HubError on bad input."""
        spec = self.widget_spec(ctx.module, widget)
        fn = self.widgets.get((ctx.module, widget))
        if spec is None or fn is None:
            raise HubError(404, "unknown_widget")
        size = size or spec["default"]
        if size not in spec["sizes"]:
            raise HubError(422, "invalid_size", size)
        views = [v["id"] for v in spec.get("views", [])]
        if view and view not in views:
            raise HubError(422, "invalid_view", view)
        opts = WidgetOpts(size=size, view=view or (views[0] if views else None))
        return fn(ctx, opts) if _takes_opts(fn) else fn(ctx)

    # --- actions --------------------------------------------------------------------
    def call(self, name: str, data: dict | None, *, actor: str, db: Session | None = None, confirmed: bool = False) -> Any:
        """Run an action. With `db` (nested call from a module) the caller's session is used and
        its transaction is left to the caller; otherwise a session is opened and committed here."""
        action = self.actions.get(name)
        if action is None:
            raise HubError(404, "unknown_action", name)
        own = db is None
        session = SessionLocal() if own else db
        try:
            try:
                if action.confirm and not confirmed:
                    raise HubError(409, "confirmation_required", name)
                ctx = Ctx(session, action.module, self, actor=actor)
                if action.input_model is not None:
                    try:
                        parsed = action.input_model.model_validate(data or {})
                    except ValidationError as exc:
                        raise HubError(422, "invalid_input", json.loads(exc.json())) from exc
                    result = action.handler(ctx, parsed)
                else:
                    result = action.handler(ctx)
                result = jsonable_encoder(result)
            except Exception as exc:
                if own:
                    session.rollback()
                self._audit(session, actor, name, data, ok=False, error=str(exc)[:500])
                if own:
                    session.commit()
                raise
            self._audit(session, actor, name, data, ok=True)
            if own:
                session.commit()
            return result
        finally:
            if own:
                session.close()

    @staticmethod
    def _audit(db: Session, actor: str, action: str, data: Any, ok: bool, error: str | None = None) -> None:
        db.add(AuditLog(actor=actor, action=action, input=json.dumps(data, default=str)[:2000], ok=ok, error=error))

    # --- events ---------------------------------------------------------------------
    def emit(self, module: str, event: str, payload: dict, db: Session) -> None:
        declared = self.manifests[module].get("events", {}).get("emits", [])
        if event not in declared:
            raise ValueError(f"module '{module}' did not declare event '{event}' in manifest events.emits")
        for sub_module, fn in self.subscribers.get(f"{module}.{event}", []):
            try:
                fn(Ctx(db, sub_module, self), payload)
            except Exception:
                log.exception("subscriber %s failed on %s.%s", sub_module, module, event)


def _takes_opts(fn: Callable) -> bool:
    try:
        return len(inspect.signature(fn).parameters) >= 2
    except (TypeError, ValueError):
        return False


hub = Hub()
