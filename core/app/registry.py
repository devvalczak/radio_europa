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


def build(hub: Hub) -> dict:
    return {"items": items(hub)}
