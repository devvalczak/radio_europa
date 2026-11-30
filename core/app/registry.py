"""Capability registry: what every loaded module provides, read from the manifests.

The manifest is the single source of truth (`items`, later also `accepts`, `capture`, ...). The core and the UI ask
this registry instead of keeping per-module lists of their own. Only modules with status "ok" appear.
"""

import re

from .hub import Hub


def items(hub: Hub) -> list[dict]:
    out = []
    for m in hub.modules:
        if m["status"] != "ok":
            continue
        manifest = hub.manifests[m["id"]]
        for it in manifest.get("items", []):
            caps = list(it.get("capabilities", []))
            out.append({
                "module": m["id"],
                "module_name": manifest["name"],
                "type": it["type"],
                "label": it["label"],
                "href": it["href"],
                "capabilities": caps,
                "linkable": "resolve" in caps,  # refs, tags and "Powiązane" need the module to resolve its ids
                "open": it.get("open", "edit"),  # edit: the page opens the item for editing; highlight: scrolls to it
                "actions": it.get("actions", {}),
                "autofill": bool(it.get("autofill", False)),
            })
    return out


def item_of(hub: Hub, module: str) -> dict | None:
    return next((i for i in items(hub) if i["module"] == module), None)


def ref_from_href(hub: Hub, module: str, href: str | None) -> str | None:
    """`<module>:<id>` for a deep link of the module's declared item type, else None."""
    item = item_of(hub, module)
    if item is None or not href:
        return None
    pattern = re.escape(item["href"]).replace(re.escape("{id}"), r"(\d+)")
    mt = re.fullmatch(pattern, href)
    return f"{module}:{mt.group(1)}" if mt else None


def capture_kinds_from(manifests) -> dict[str, dict]:
    """"Dodaj zdaniem": the kinds a sentence can become, from manifests `capture`: {kind: {module, title, keywords,
    action ("<module>.<action>"), map (parsed field -> action field), requires}}. Pure, so tests can feed manifests."""
    out = {}
    for manifest in manifests:
        cap = manifest.get("capture")
        if cap:
            out[cap["kind"]] = {"module": manifest["id"], "title": cap["title"], "keywords": list(cap["keywords"]),
                                "action": f"{manifest['id']}.{cap['action']}", "map": dict(cap["map"]),
                                "requires": list(cap.get("requires", [])), "saved": cap.get("saved") or f"Dodano: {cap['title']}",
                                "order": cap.get("order", 100)}
    return dict(sorted(out.items(), key=lambda kv: (kv[1]["order"], kv[1]["module"])))


def capture_kinds(hub: Hub) -> dict[str, dict]:
    ok = {m["id"] for m in hub.modules if m["status"] == "ok"}
    return capture_kinds_from(m for mid, m in hub.manifests.items() if mid in ok)


def _limits(hub: Hub, module: str, action: str, mapping: dict[str, str]) -> dict[str, int]:
    """Longest text the target field takes (from the action's input schema), per source field, so the UI can clip."""
    model = hub.actions[f"{module}.{action}"].input_model
    props = model.model_json_schema().get("properties", {}) if model else {}
    return {src: props[dst]["maxLength"] for src, dst in mapping.items() if "maxLength" in props.get(dst, {})}


def accepts(hub: Hub) -> list[dict]:
    """"Utwórz z…": what each module creates from another item. `map` goes from the source's fields (title, text, body =
    title and text) to the fields of the module's quick form."""
    ok = {m["id"] for m in hub.modules if m["status"] == "ok"}
    out = []
    for mid, manifest in hub.manifests.items():
        if mid not in ok:
            continue
        quick = {q["id"]: q for q in manifest.get("quick", [])}
        for a in manifest.get("accepts", []):
            out.append({"module": mid, "id": a["id"], "from": list(a["from"]), "title": a["title"], "quick": f"{mid}.{a['quick']}",
                        "map": dict(a["map"]), "limits": _limits(hub, mid, quick[a["quick"]]["action"], a["map"]),
                        "order": a.get("order", 100)})
    return sorted(out, key=lambda a: (a["order"], a["module"]))


def brief_sections(hub: Hub) -> dict[str, dict]:
    """Sections of the morning brief that modules offer (manifest `brief`): {id: {module, title, href, action ("<module>.<action>"),
    input, default}}, in `order`. How a section is written stays in the brief module; what to call and when is declared here."""
    ok = {m["id"] for m in hub.modules if m["status"] == "ok"}
    found = []
    for mid, m in hub.manifests.items():
        b = m.get("brief")
        if b and mid in ok:
            found.append((b.get("order", 100), b["section"], {"module": mid, "title": b["title"], "href": f"#/{mid}",
                          "action": f"{mid}.{b['action']}", "input": dict(b.get("input", {})), "default": b.get("default", True)}))
    return {sid: spec for _, sid, spec in sorted(found, key=lambda f: (f[0], f[1]))}


def nav(hub: Hub) -> list[dict]:
    """Pages for the default tab bar of the phone (manifest `nav.tabbar_default`), in order."""
    ok = {m["id"] for m in hub.modules if m["status"] == "ok"}
    out = [{"module": mid, "order": m["nav"].get("order", 100)} for mid, m in hub.manifests.items() if mid in ok and m.get("nav", {}).get("tabbar_default")]
    return sorted(out, key=lambda n: (n["order"], n["module"]))


def build(hub: Hub) -> dict:
    kinds = capture_kinds(hub)
    return {"items": items(hub), "accepts": accepts(hub), "nav": nav(hub),
            "capture": [{"kind": k, "title": v["title"], "module": v["module"], "saved": v["saved"]} for k, v in kinds.items()]}
