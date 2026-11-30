"""Repeating events as the rest of the module sees them: occurrences.

An event with `repeat` is stored once; everything that reads events (list, agenda, widgets, search, reminders, the iCal
feed) asks this module for the occurrences in a window and gets plain `Occ` objects, one per time it happens. A single
event is just one occurrence, so callers treat both the same way.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import recurrence
from app.timeutil import utcnow

from .models import Event

DEFAULT_PAST = timedelta(days=30)  # series need bounds: a list asked without them gets this window around now
DEFAULT_FUTURE = timedelta(days=366)


@dataclass
class Occ:
    event: Event
    start: datetime  # naive UTC, this occurrence
    end: datetime | None

    @property
    def id(self) -> int:
        return self.event.id

    @property
    def title(self) -> str:
        return self.event.title

    @property
    def description(self) -> str:
        return self.event.description

    @property
    def all_day(self) -> bool:
        return self.event.all_day

    @property
    def remind_minutes(self) -> int | None:
        return self.event.remind_minutes

    @property
    def series(self) -> bool:
        return bool(self.event.repeat)

    @property
    def uid_key(self) -> str:
        """Stable id of this occurrence inside the iCal feed."""
        return str(self.event.id) if not self.series else f"{self.event.id}-{self.start:%Y%m%dT%H%M%S}"


def of(event: Event) -> Occ:
    return Occ(event, event.start, event.end)


def occurrences(event: Event, lo: datetime, hi: datetime) -> list[Occ]:
    """Occurrences of one event overlapping [lo, hi): a series is expanded, a single event is itself (same overlap test)."""
    if not event.repeat:
        ends = event.end if event.end is not None else event.start
        return [of(event)] if event.start < hi and ends >= lo else []
    return [Occ(event, s, e) for s, e in recurrence.expand(event.start, event.end, event.all_day, event.repeat,
                                                           event.repeat_tz or "UTC", lo, hi, event.excluded)]


def window(db: Session, lo: datetime | None, hi: datetime | None) -> list[Occ]:
    """Every occurrence overlapping [lo, hi) (either bound may be None = open for single events; series then use the
    default window around now), ordered by start. Single events are selected in SQL, series are expanded."""
    now = utcnow()
    stmt = select(Event).where(Event.repeat.is_(None)).order_by(Event.start)
    if lo is not None:
        # overlap test: an event with no end is a point at `start`
        stmt = stmt.where((Event.end >= lo) | ((Event.end.is_(None)) & (Event.start >= lo)))
    if hi is not None:
        stmt = stmt.where(Event.start < hi)
    out = [of(e) for e in db.scalars(stmt).all()]
    s_lo, s_hi = lo or now - DEFAULT_PAST, hi or now + DEFAULT_FUTURE
    series_stmt = select(Event).where(Event.repeat.is_not(None), Event.start < s_hi)
    for event in db.scalars(series_stmt).all():
        out += occurrences(event, s_lo, s_hi)
    return sorted(out, key=lambda o: (o.start, o.id))


def still_going(o: Occ, now: datetime) -> bool:
    """The widgets' notion of "upcoming": it has an end in the future; no end = a point in time, except all-day events
    (they last the whole day)."""
    if o.end is not None:
        return o.end >= now
    return o.start >= now or (o.all_day and o.start > now - timedelta(days=1))


def upcoming(db: Session, days: int) -> list[Occ]:
    now = utcnow()
    return [o for o in window(db, now - timedelta(days=1), now + timedelta(days=days)) if still_going(o, now)]


def next_of(event: Event, now: datetime) -> Occ:
    """The occurrence to show for an event as a whole (search, links): the next one for a series, else the event."""
    if event.repeat:
        found = recurrence.next_occurrence(event.start, event.end, event.all_day, event.repeat, event.repeat_tz or "UTC", now,
                                           event.excluded)
        if found is not None:
            return Occ(event, found[0], found[1])
    return of(event)


def find(event: Event, occurrence: datetime) -> Occ | None:
    """The occurrence of a series that starts exactly at `occurrence` (naive UTC), or None if there is none."""
    for o in occurrences(event, occurrence, occurrence + timedelta(seconds=1)):
        if o.start == occurrence:
            return o
    return None
