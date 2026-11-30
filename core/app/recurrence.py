"""Occurrences of a repeating event, computed from its rule (pure functions, no database).

A series is stored once (anchor start/end + `repeat` + the zone it repeats in + excluded occurrences) and expanded
when something reads it. Dates are walked on the wall clock of the user's zone, so "every Wednesday at 18:00" stays
18:00 across daylight saving time, and a monthly series on the 31st is the 31st again after a short month (each
occurrence is computed from the anchor, never from the previous one). Stored values are naive UTC like everywhere else.
"""
import calendar
from collections.abc import Collection
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

REPEATS = ("daily", "weekdays", "weekly", "monthly", "yearly")
MAX_OCCURRENCES = 2000  # a hard bound for one expansion (a daily series over the widest window is ~370)


def _local(dt: datetime, tz: ZoneInfo) -> datetime:
    return dt.replace(tzinfo=UTC).astimezone(tz)


def _utc(d: date, t: time, tz: ZoneInfo) -> datetime:
    return datetime.combine(d, t, tzinfo=tz).astimezone(UTC).replace(tzinfo=None)


def _months(anchor: date, n: int, months_per_step: int) -> date:
    """`n` steps after the anchor, clipped to the month's length: Jan 31 -> Feb 28 -> Mar 31 (not Mar 28)."""
    total = anchor.year * 12 + (anchor.month - 1) + n * months_per_step
    y, m = divmod(total, 12)
    return date(y, m + 1, min(anchor.day, calendar.monthrange(y, m + 1)[1]))


def _dates(anchor: date, repeat: str, first: date, last: date):
    """Dates of the series within [first, last] (never before the anchor), ascending."""
    first = max(first, anchor)
    if first > last:
        return
    if repeat == "daily":
        d = first
        while d <= last:
            yield d
            d += timedelta(days=1)
    elif repeat == "weekdays":
        # the anchor itself always belongs to the series (even on a weekend), every Mon-Fri after it does too
        if anchor == first:
            yield anchor
        d = first + timedelta(days=1) if anchor == first else first
        while d <= last:
            if d.weekday() < 5:
                yield d
            d += timedelta(days=1)
    elif repeat == "weekly":
        n = max(0, -(-(first - anchor).days // 7))  # first multiple of 7 days at or after `first`
        d = anchor + timedelta(days=7 * n)
        while d <= last:
            yield d
            d += timedelta(days=7)
    elif repeat in ("monthly", "yearly"):
        step = 1 if repeat == "monthly" else 12
        n = max(0, ((first.year * 12 + first.month) - (anchor.year * 12 + anchor.month)) // step - 1)
        while True:
            d = _months(anchor, n, step)
            if d > last:
                return
            if d >= first:
                yield d
            n += 1
    else:
        raise ValueError(repeat)


def expand(start: datetime, end: datetime | None, all_day: bool, repeat: str, tz_name: str, lo: datetime, hi: datetime,
           exdates: Collection[datetime] = ()) -> list[tuple[datetime, datetime | None]]:
    """The occurrences (start, end) of the series that overlap [lo, hi), naive UTC in and out, the anchor first.
    Overlap is the same test the page uses for single events: an occurrence with no end is a point at its start.
    A timed event keeps its length; an all-day one keeps its length in days. `exdates`: occurrence starts that were
    deleted or moved out of the series."""
    tz = ZoneInfo(tz_name)
    anchor_local = _local(start, tz)
    t = time(0) if all_day else anchor_local.time()
    anchor = anchor_local.date()
    span = timedelta(0)
    days = 0
    if end is not None:
        if all_day:
            days = (_local(end, tz).date() - anchor).days
        else:
            span = end - start
    excluded = set(exdates)
    # a long event can start before `lo` and still overlap it: look back by its length
    first = _local(lo, tz).date() - timedelta(days=days + (span.days + 1 if span else 0) + 1)
    last = _local(hi, tz).date() + timedelta(days=1)
    out: list[tuple[datetime, datetime | None]] = []
    for d in _dates(anchor, repeat, first, last):
        s = _utc(d, t, tz)
        if s in excluded:
            continue
        e = _utc(d + timedelta(days=days), t, tz) if (all_day and end is not None) else (s + span if end is not None else None)
        if s < hi and ((e >= lo) if e is not None else (s >= lo)):
            out.append((s, e))
            if len(out) >= MAX_OCCURRENCES:
                break
    return out


def next_occurrence(start: datetime, end: datetime | None, all_day: bool, repeat: str, tz_name: str, now: datetime,
                    exdates: Collection[datetime] = (), horizon_days: int = 800) -> tuple[datetime, datetime | None] | None:
    """The first occurrence that has not ended yet (a point in time counts as ended once it passed), or None."""
    found = expand(start, end, all_day, repeat, tz_name, now, now + timedelta(days=horizon_days), exdates)
    return found[0] if found else None
