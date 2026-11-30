"""Quick capture: one Polish sentence -> a task, event, shopping item or note (no AI, pure functions).

`parse(text, tz, now, kind, kinds)` only guesses and describes; nothing is saved here. The UI shows the preview and then
calls the ordinary hub action named in the result (`action` + `input`), so audit and toasts work as for any other write.

What a sentence can become comes from the modules' manifests (`capture`, see `registry.capture_kinds`): the keywords that
force a kind ("kup", "notatka"), the action and how the parsed fields map onto its input. The recognition of dates,
priorities, lengths and quantities stays here: the four kind ids (task, event, shopping, note) are the vocabulary of this parser.
"""
from __future__ import annotations

import re
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

WEEKDAYS = {"poniedziałek": 0, "poniedziałku": 0, "wtorek": 1, "wtorku": 1, "środę": 2, "środa": 2, "środy": 2,
            "czwartek": 3, "czwartku": 3, "piątek": 4, "piątku": 4, "sobotę": 5, "sobota": 5, "soboty": 5,
            "niedzielę": 6, "niedziela": 6, "niedzieli": 6}
MONTHS = {"stycznia": 1, "lutego": 2, "marca": 3, "kwietnia": 4, "maja": 5, "czerwca": 6, "lipca": 7, "sierpnia": 8,
          "września": 9, "października": 10, "listopada": 11, "grudnia": 12}
PERIODS = {"rano": time(8), "z rana": time(8), "w południe": time(12), "po południu": time(15), "wieczorem": time(19),
           "wieczór": time(19)}

_WD = "|".join(sorted(WEEKDAYS, key=len, reverse=True))
_MO = "|".join(MONTHS)
_PERIOD = "|".join(sorted(PERIODS, key=len, reverse=True))
# an hour right after a date word: "jutro 9", "w piątek o 9:30" (not "jutro 2 szt")
_HOUR_AFTER = re.compile(r"^\s*(?:o\s+|godz\.?\s*)?(\d{1,2})(?::(\d{2}))?(?![\d:.,]|\s*(?:szt|zł|x\b|kg|l\b|g\b|op))")

RELATIVE = re.compile(r"\bza\s+(\d{1,3})\s*(godz\w*|h|min\w*|m)\b")
DAY_WORD = re.compile(r"\b(dziś|dzisiaj|jutro|pojutrze)\b")
WEEKDAY = re.compile(rf"\b(?:(?:w|we|na)\s+)?({_WD})\b")
DAY_MONTH = re.compile(rf"\b(\d{{1,2}})\s+({_MO})\b")
NUM_DATE = re.compile(r"\b(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?(?![\d:])")
CLOCK = re.compile(r"(?:\b(?:o|godz\.?)\s*)?\b(\d{1,2}):(\d{2})\b")
AT_HOUR = re.compile(r"\bo\s+(\d{1,2})\b(?!\s*(?:szt|zł|x\b|kg))")
PERIOD_RE = re.compile(rf"\b({_PERIOD})\b")
REPEATS = {"codziennie": "daily", "co dzień": "daily", "w dni robocze": "weekdays", "co tydzień": "weekly",
           "co miesiąc": "monthly", "co rok": "yearly", "co roku": "yearly"}
LOW_RE = re.compile(r"\b(?:niski\s+priorytet|mało\s+ważne|bez\s+pośpiechu|nie\s+pilne)\b")
HIGH_RE = re.compile(r"\bwysoki\s+priorytet\b")
# "na 30 min", "na 2 h", "na godzinę", "na pół godziny", "na 1,5 h": how long it takes (always with "na": "za 30 min" is a time)
DURATION_RES = (
    (re.compile(r"\bna\s+(\d{1,3})\s*(?:min(?:ut\w*)?|m)\b"), lambda m: int(m.group(1))),
    (re.compile(r"\bna\s+(\d{1,2})(?:[,.](5))?\s*(?:h|godz\w*)\b"), lambda m: int(m.group(1)) * 60 + (30 if m.group(2) else 0)),
    (re.compile(r"\bna\s+pół\s+godziny\b"), lambda m: 30),
    (re.compile(r"\bna\s+godzinę\b"), lambda m: 60),
)
REPEAT_RE = re.compile(r"\b(codziennie|co\s+dzień|w\s+dni\s+robocze|co\s+tydzień|co\s+miesiąc|co\s+roku?)\b")
IMPORTANT = re.compile(r"(?:^|\s)!+(?=\s|$)|\bpilne\b|\bważne\b")
SHOP_QTY = re.compile(r"^(?P<name>.+?)\s+(?P<q>\d{1,2})\s*(?:szt\.?|sztuk\w*|x|op\.?)?$")
SHOP_QTY_ALT = re.compile(r"^(?P<q>\d{1,2})\s*(?:x|szt\.?)\s+(?P<name>.+)$")


def _force_re(kinds: dict) -> tuple[re.Pattern | None, dict[str, str]]:
    """The regex for "kup mleko" / "notatka: ..." (keywords of the loaded modules, longest first) and keyword -> kind."""
    by_word = {w: k for k, spec in kinds.items() for w in spec["keywords"]}
    if not by_word:
        return None, by_word
    words = "|".join(re.escape(w) for w in sorted(by_word, key=len, reverse=True))
    return re.compile(rf"^({words})\s*[:\-]?\s+(.+)$", re.IGNORECASE | re.DOTALL), by_word


def _next_weekday(today: date, wd: int) -> date:
    delta = (wd - today.weekday()) % 7
    return today + timedelta(days=delta or 7)  # "w piątek" said on a Friday means next week


def _cut(text: str, span: tuple[int, int]) -> str:
    return text[:span[0]] + " " + text[span[1]:]


def _local_to_utc(d: date, t: time, tz: ZoneInfo) -> datetime:
    return datetime.combine(d, t, tzinfo=tz).astimezone(UTC)


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).replace(tzinfo=None).isoformat() + "Z"


TAG = re.compile(r"(?:^|(?<=\s))#([^\W\d_][\w-]{0,39})(?=\s|$|[,.;:!?])", re.UNICODE)


def parse(text: str, tz: ZoneInfo, now: datetime, kind: str | None = None, kinds: dict | None = None) -> dict:
    """Like `_parse`, plus `tags`: "#word" in the sentence becomes a shared tag (removed from the title).
    `kinds`: what the loaded modules accept (registry.capture_kinds)."""
    kinds = kinds or {}
    tags = [m.group(1).lower() for m in TAG.finditer(text)]
    rest = TAG.sub(" ", text) if tags else text
    if not rest.strip():  # only tags: keep the text, the user wrote something odd
        rest, tags = text, []
    out = _parse(rest, tz, now, kind, kinds)
    out["tags"] = list(dict.fromkeys(tags))[:12]
    return out


def _parse(text: str, tz: ZoneInfo, now: datetime, kind: str | None, kinds: dict) -> dict:
    """`now` is an aware datetime; `kind` (a key of `kinds`) overrides the guess.
    Returns {kind, title, due, all_day, important, found, action, input, problem}."""
    raw = " ".join(text.split())
    forced: str | None = kind if kind in kinds else None
    force_re, by_word = _force_re(kinds)
    m = force_re.match(raw) if force_re else None
    if m and forced is None:
        forced = by_word[m.group(1).lower()]
        raw = m.group(2)
    if forced == "note":
        return _result("note", raw, None, False, False, [], raw, kinds=kinds)

    local_now = now.astimezone(tz)
    today = local_now.date()
    low = raw.lower()
    found: list[str] = []
    day: date | None = None
    at: time | None = None
    relative: datetime | None = None
    period_time: time | None = None

    def take(match: re.Match, label: str | None = None) -> None:
        nonlocal low, raw
        found.append(label or match.group(0).strip())
        low = _cut(low, match.span())
        raw = _cut(raw, match.span())

    def hour_after(match: re.Match) -> None:
        """Consume an hour right after the matched date word, in both `low` and `raw` (same offsets)."""
        nonlocal at, low, raw
        h = _HOUR_AFTER.match(low[match.start():])  # low and raw are cut in step, so offsets agree
        if h and int(h.group(1)) <= 23 and int(h.group(2) or 0) <= 59:
            at = time(int(h.group(1)), int(h.group(2) or 0))
            found.append(h.group(0).strip())
            span = (match.start(), match.start() + h.end())
            low, raw = _cut(low, span), _cut(raw, span)

    repeat: str | None = None
    if (r := REPEAT_RE.search(low)):
        repeat = REPEATS[" ".join(r.group(1).split())]
        take(r)

    if (r := RELATIVE.search(low)):
        n = int(r.group(1))
        relative = local_now + (timedelta(minutes=n) if r.group(2).startswith("m") else timedelta(hours=n))
        take(r)
    elif (r := DAY_WORD.search(low)):
        day = today + timedelta(days={"dziś": 0, "dzisiaj": 0, "jutro": 1, "pojutrze": 2}[r.group(1)])
        start = r.start()
        take(r)
        hour_after(re.compile(r"").match(low, start))  # hour directly where the date word was
    elif (r := DAY_MONTH.search(low)):
        mo = MONTHS[r.group(2)]
        d = date(today.year, mo, min(int(r.group(1)), 28 if mo == 2 else 30 if mo in (4, 6, 9, 11) else 31))
        day = d if d >= today else d.replace(year=today.year + 1)
        start = r.start()
        take(r)
        hour_after(re.compile(r"").match(low, start))
    elif (r := NUM_DATE.search(low)) and 1 <= int(r.group(1)) <= 31 and 1 <= int(r.group(2)) <= 12:
        y = int(r.group(3)) if r.group(3) else today.year
        y += 2000 if y < 100 else 0
        try:
            d = date(y, int(r.group(2)), int(r.group(1)))
            day = d if (d >= today or r.group(3)) else d.replace(year=today.year + 1)
            start = r.start()
            take(r)
            hour_after(re.compile(r"").match(low, start))
        except ValueError:
            pass
    elif (r := WEEKDAY.search(low)):
        day = _next_weekday(today, WEEKDAYS[r.group(1)])
        start = r.start()
        take(r)
        hour_after(re.compile(r"").match(low, start))

    if at is None and relative is None:
        if (r := CLOCK.search(low)) and int(r.group(1)) <= 23 and int(r.group(2)) <= 59:
            at = time(int(r.group(1)), int(r.group(2)))
            take(r)
        elif (r := AT_HOUR.search(low)) and int(r.group(1)) <= 23:
            at = time(int(r.group(1)))
            take(r)
    if (r := PERIOD_RE.search(low)):
        period_time = PERIODS[r.group(1)]
        take(r)
        if at is not None and at.hour < 12 and r.group(1) in ("wieczorem", "wieczór", "po południu"):
            at = at.replace(hour=at.hour + 12)
        elif at is None and relative is None:
            at = period_time
    priority = "normal"
    for rx, level in ((LOW_RE, "low"), (HIGH_RE, "high")):
        if (r := rx.search(low)):
            priority = level
            found.append(r.group(0).strip())
            low, raw = _cut(low, r.span()), _cut(raw, r.span())
    if IMPORTANT.search(low):
        for r in list(IMPORTANT.finditer(low))[::-1]:
            raw = _cut(raw, r.span())
            low = _cut(low, r.span())
        found.append("!")
        if priority != "low":  # "mało ważne" wins over the "ważne" inside it
            priority = "high"
    important = priority == "high"
    duration: int | None = None
    for rx, minutes in DURATION_RES:
        if (r := rx.search(low)) and 1 <= (n := minutes(r)) <= 24 * 60:
            duration = n
            found.append(r.group(0).strip())
            low, raw = _cut(low, r.span()), _cut(raw, r.span())
            break

    title = " ".join(raw.split()).strip(" ,;:-–.")
    title = re.sub(r"^(?:o|w|we|na|do)\s+", "", title) if found else title
    title = title[:1].upper() + title[1:] if title else ""

    due: datetime | None = None
    all_day = False
    if relative is not None:
        due = relative.replace(second=0, microsecond=0)
    elif day is not None or at is not None:
        d = day or today
        if at is None:
            all_day = True
            due = datetime.combine(d, time(0), tzinfo=tz)
        else:
            due = datetime.combine(d, at, tzinfo=tz)
            if day is None and due < local_now:  # "o 9" said in the evening means tomorrow
                due = datetime.combine(d + timedelta(days=1), at, tzinfo=tz)

    if repeat and due is None and forced in (None, "task"):
        all_day, due = True, datetime.combine(today, time(0), tzinfo=tz)  # "codziennie wyrzucić śmieci": from today
    if due is None and forced in (None, "shopping") and "shopping" in kinds:
        alt = SHOP_QTY_ALT.match(raw)
        s = alt or SHOP_QTY.match(raw)
        has_unit = alt is not None or re.search(r"\b(?:szt|sztuk\w*|x|op)\b\.?", raw, re.IGNORECASE)
        if forced == "shopping" or (s and has_unit):
            if s:
                return _result("shopping", s.group("name").strip().capitalize(), None, False, False, found, raw, int(s.group("q")), kinds=kinds)
            return _result("shopping", raw.capitalize(), None, False, False, found, raw, kinds=kinds)

    # a sentence with a clock time is an event, repeating or not ("co tydzień w środę o 18 siłownia"); without a time a repeat is a task
    timed = due is not None and not all_day and relative is None and "event" in kinds  # no calendar loaded: a task
    chosen = forced or ("event" if timed else "task")
    return _result(chosen, title or text.strip(), due, all_day, important, found, raw,
                   repeat=repeat if chosen in ("task", "event") else None, tz=tz.key, priority=priority, duration=duration, kinds=kinds)


def _result(kind: str, title: str, due: datetime | None, all_day: bool, important: bool, found: list[str], raw: str,
            quantity: int = 1, repeat: str | None = None, tz: str = "Europe/Warsaw", priority: str | None = None,
            duration: int | None = None, *, kinds: dict) -> dict:
    """The preview: what was understood plus the hub action that saves it. The action and the mapping of the parsed
    fields onto its input come from the module's manifest `capture`; no module for the kind -> `problem: unavailable`."""
    due_iso = _iso(due) if due else None
    priority = priority or ("high" if important else "normal")
    important = priority == "high"
    parsed: dict = {"title": title, "due": due_iso, "all_day": all_day, "priority": priority, "quantity": quantity}
    if duration:
        parsed["duration_minutes"] = duration
        if due and not all_day:  # an event lasts as long as it was said to
            parsed["end"] = _iso(due + timedelta(minutes=duration))
    if repeat:
        parsed.update(repeat=repeat, tz=tz)
    spec = kinds.get(kind)
    if spec is None:
        action, payload, problem = None, {}, "unavailable"
    else:
        action = spec["action"]
        payload = {to: parsed[frm] for frm, to in spec["map"].items() if frm in parsed}
        problem = "no_date" if "due" in spec["requires"] and due is None else None  # an event needs a start
    return {"kind": kind, "problem": problem, "title": title, "due": due_iso, "all_day": all_day, "important": important,
            "priority": priority, "duration_minutes": duration, "repeat": repeat, "found": found, "action": action, "input": payload}
