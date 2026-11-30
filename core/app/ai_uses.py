"""The functions of the app that use AI. Each can have its own connection (Ustawienia → AI); the rest follow the default.

A module's `ctx.ai(...)` uses the module id as its function (news, mail), so a module only needs an entry (manifest `ai`)
when it wants its own label; any other key simply follows the default."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Use:
    key: str
    label: str
    description: str
    private: bool = False  # works on private data (mail): "only local" is on until the user decides otherwise
    needs_tools: bool = False  # tool calling: the connection's model must support it
    order: int = 100  # position in Ustawienia → AI


# Functions that belong to the core, not to a module. The others (assistant, autofill, news, mail) are declared by their
# modules in manifest `ai` and added by `Hub.register`, so a new module with AI needs no edit here.
CORE_USES: tuple[Use, ...] = (
    Use("capture", "„Dodaj zdaniem”", "Zamienia jedno zdanie na zadanie, wydarzenie lub notatkę. Krótkie zadanie, wystarczy szybki model.", order=20),
    Use("test", "Test w Diagnostyce", "Sprawdza, czy AI odpowiada.", order=90),
)
# Live objects (never rebound): `from .ai_uses import USES` elsewhere keeps seeing what modules declare.
USES: list[Use] = sorted(CORE_USES, key=lambda u: u.order)
BY_KEY: dict[str, Use] = {u.key: u for u in USES}


def declare(uses: list[Use]) -> None:
    """Adds the functions a module declared. Keys are unique (the loader checks); the list stays in `order`."""
    for u in uses:
        BY_KEY[u.key] = u
    USES[:] = sorted(BY_KEY.values(), key=lambda u: (u.order, u.key))


def forget(keys: list[str]) -> None:
    """Takes back what a hub declared when it is reset (modules reloaded)."""
    for k in keys:
        if k not in {u.key for u in CORE_USES}:
            BY_KEY.pop(k, None)
    USES[:] = sorted(BY_KEY.values(), key=lambda u: (u.order, u.key))


DEFAULT = "default"
