from datetime import UTC, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import AfterValidator


def utcnow() -> datetime:
    """Naive UTC now — all datetimes are stored as naive UTC."""
    return datetime.now(UTC).replace(tzinfo=None)


def to_utc_naive(dt: datetime) -> datetime:
    return dt.astimezone(UTC).replace(tzinfo=None) if dt.tzinfo else dt


def iso_z(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None


# --- time zones: one place that decides what a valid zone name is -----------------------------------------------
def zone(name: str | None) -> ZoneInfo:
    """The zone for an IANA name; ValueError when it is empty or unknown (also a pydantic validation error inside models)."""
    try:
        return ZoneInfo(name or "")
    except (KeyError, ValueError, OSError):  # ZoneInfoNotFoundError is a KeyError
        raise ValueError("unknown time zone") from None


def zone_or_utc(name: str | None) -> ZoneInfo:
    """For stored or foreign values where failing would break a whole feed or sync: unknown zone falls back to UTC."""
    try:
        return zone(name)
    except ValueError:
        return ZoneInfo("UTC")


def is_zone(name: str | None) -> bool:
    try:
        zone(name)
    except ValueError:
        return False
    return True


def zone_or_422(name: str | None, detail: str = "invalid_timezone") -> ZoneInfo:
    """Same as `zone` for request input outside a model: unknown zone -> HTTP 422."""
    try:
        return zone(name)
    except ValueError:
        raise HTTPException(422, detail) from None


def _check_zone(v: str) -> str:
    zone(v)
    return v


# Field type for a `tz` in request models: `tz: Zone = Field(default="Europe/Warsaw", max_length=64)`
Zone = Annotated[str, AfterValidator(_check_zone)]
