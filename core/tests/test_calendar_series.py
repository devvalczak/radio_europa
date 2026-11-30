"""Repeating events made in Jarvis: stored once, expanded on read; edit/delete one occurrence or the whole series."""
import importlib
from datetime import UTC, datetime, timedelta

from app.db import SessionLocal

cal_router = importlib.import_module("modules.calendar.backend.router")
WAW = "Europe/Warsaw"
FROM, TO = "2030-03-18T00:00:00Z", "2030-04-10T00:00:00Z"


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def make_series(authed, **kw):
    # Wednesday 18:00 in Warsaw (CET, UTC+1) on 2030-03-20; summer time starts on 2030-03-31
    body = {"title": "Siłownia", "start": "2030-03-20T17:00:00Z", "end": "2030-03-20T18:00:00Z", "repeat": "weekly", "tz": WAW, **kw}
    r = authed.post("/api/m/calendar", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def listed(authed, frm=FROM, to=TO):
    return authed.get("/api/m/calendar", params={"from": frm, "to": to}).json()


def starts(items):
    return [e["start"] for e in items]


def act(authed, name, **inp):
    return authed.post(f"/api/hub/actions/calendar.{name}", json={"input": inp, "confirmed": True})


# --- creating and listing ------------------------------------------------------------------------------------------
def test_a_series_is_expanded_on_the_wall_clock_across_daylight_saving_time(authed):
    ev = make_series(authed)
    assert ev["repeat"] == "weekly" and ev["occurrence"] == "2030-03-20T17:00:00Z"
    got = listed(authed)
    assert starts(got) == ["2030-03-20T17:00:00Z", "2030-03-27T17:00:00Z", "2030-04-03T16:00:00Z"]  # 18:00 Warsaw each time
    assert {e["id"] for e in got} == {ev["id"]}  # one stored event
    assert [e["end"] for e in got][2] == "2030-04-03T17:00:00Z"  # the length is kept
    assert all(e["occurrence"] == e["start"] and e["repeat"] == "weekly" for e in got)


def test_single_events_and_series_mix_in_one_list_ordered_by_start(authed):
    make_series(authed)
    authed.post("/api/m/calendar", json={"title": "Dentysta", "start": "2030-03-22T08:00:00Z"})
    got = listed(authed)
    assert [e["title"] for e in got] == ["Siłownia", "Dentysta", "Siłownia", "Siłownia"]
    assert [e["repeat"] for e in got] == ["weekly", None, "weekly", "weekly"] and got[1]["occurrence"] is None


def test_a_repeating_event_needs_a_valid_zone_and_rule(authed):
    base = {"title": "x", "start": "2030-03-20T17:00:00Z", "repeat": "weekly"}
    assert authed.post("/api/m/calendar", json=base).status_code == 422  # no tz
    assert authed.post("/api/m/calendar", json={**base, "tz": "Mars/Olympus"}).status_code == 422
    assert authed.post("/api/m/calendar", json={**base, "tz": WAW, "repeat": "fortnightly"}).status_code == 422
    assert authed.post("/api/m/calendar", json={**base, "tz": WAW}).status_code == 201


def test_a_series_started_long_ago_still_shows_in_a_window_now(authed):
    now = datetime.now(UTC).replace(microsecond=0, second=0)
    authed.post("/api/m/calendar", json={"title": "Stały", "start": iso(now - timedelta(days=800)), "repeat": "daily", "tz": WAW})
    got = authed.get("/api/m/calendar", params={"from": iso(now), "to": iso(now + timedelta(days=3))}).json()
    assert len(got) >= 3 and all(e["title"] == "Stały" for e in got)


# --- one event, with the occurrence asked for ----------------------------------------------------------------------
def test_get_returns_the_next_occurrence_or_the_one_asked_for(authed):
    ev = make_series(authed)
    assert authed.get(f"/api/m/calendar/{ev['id']}").json()["start"] == "2030-03-20T17:00:00Z"  # nothing has happened yet: the first one
    exact = authed.get(f"/api/m/calendar/{ev['id']}", params={"occurrence": "2030-04-03T16:00:00Z"}).json()
    assert exact["start"] == "2030-04-03T16:00:00Z" and exact["end"] == "2030-04-03T17:00:00Z"
    assert authed.get(f"/api/m/calendar/{ev['id']}", params={"occurrence": "2030-04-04T16:00:00Z"}).status_code == 404  # not a time of the series


# --- edit and delete: this occurrence or the whole series ----------------------------------------------------------
def test_editing_only_one_occurrence_makes_it_an_event_of_its_own(authed):
    ev = make_series(authed)
    r = authed.put(f"/api/m/calendar/{ev['id']}", params={"occurrence": "2030-03-27T17:00:00Z", "scope": "this"},
                   json={"title": "Siłownia (inna sala)", "start": "2030-03-27T17:00:00Z", "end": "2030-03-27T18:00:00Z"})
    assert r.status_code == 200, r.text
    own = r.json()
    assert own["id"] != ev["id"] and own["repeat"] is None and own["title"] == "Siłownia (inna sala)"
    got = listed(authed)
    assert [(e["title"], e["start"]) for e in got] == [
        ("Siłownia", "2030-03-20T17:00:00Z"), ("Siłownia (inna sala)", "2030-03-27T17:00:00Z"), ("Siłownia", "2030-04-03T16:00:00Z")]
    assert authed.get(f"/api/m/calendar/{ev['id']}", params={"occurrence": "2030-03-27T17:00:00Z"}).status_code == 404  # left the series


def test_editing_the_whole_series_from_an_occurrence_moves_all_of_them_on_the_wall_clock(authed):
    ev = make_series(authed)
    # move the 3 April occurrence (18:00 summer time) one hour later: the whole series becomes 19:00 Warsaw, winter and summer
    r = authed.put(f"/api/m/calendar/{ev['id']}", params={"occurrence": "2030-04-03T16:00:00Z", "scope": "series"},
                   json={"title": "Siłownia wieczorem", "start": "2030-04-03T17:00:00Z", "end": "2030-04-03T18:00:00Z",
                         "repeat": "weekly", "tz": WAW})
    assert r.status_code == 200, r.text
    assert r.json()["start"] == "2030-04-03T17:00:00Z" and r.json()["title"] == "Siłownia wieczorem"
    got = listed(authed)
    assert starts(got) == ["2030-03-20T18:00:00Z", "2030-03-27T18:00:00Z", "2030-04-03T17:00:00Z"]  # 19:00 Warsaw each time
    assert {e["title"] for e in got} == {"Siłownia wieczorem"}


def test_moving_a_series_keeps_the_occurrences_that_were_taken_out(authed):
    ev = make_series(authed)
    assert authed.delete(f"/api/m/calendar/{ev['id']}", params={"occurrence": "2030-03-27T17:00:00Z", "scope": "this"}).status_code == 204
    authed.put(f"/api/m/calendar/{ev['id']}", params={"occurrence": "2030-03-20T17:00:00Z", "scope": "series"},
               json={"title": "Siłownia", "start": "2030-03-21T17:00:00Z", "end": "2030-03-21T18:00:00Z", "repeat": "weekly", "tz": WAW})
    got = listed(authed)  # moved a day later (Thursday); the deleted week is still gone, shifted with it
    assert starts(got) == ["2030-03-21T17:00:00Z", "2030-04-04T16:00:00Z"]


def test_deleting_one_occurrence_or_the_series(authed):
    ev = make_series(authed)
    url = f"/api/m/calendar/{ev['id']}"
    assert authed.delete(url, params={"occurrence": "2030-03-27T17:00:00Z", "scope": "this"}).status_code == 204
    assert starts(listed(authed)) == ["2030-03-20T17:00:00Z", "2030-04-03T16:00:00Z"]
    assert authed.delete(url, params={"scope": "this"}).status_code == 422  # which one?
    assert authed.delete(url, params={"occurrence": "2030-03-27T17:00:00Z", "scope": "this"}).status_code == 404  # already gone
    assert authed.delete(url).status_code == 204  # the whole series (default scope)
    assert listed(authed) == [] and authed.get(url).status_code == 404


def test_series_edit_needs_a_real_occurrence(authed):
    ev = make_series(authed)
    body = {"title": "x", "start": "2030-03-20T17:00:00Z", "repeat": "weekly", "tz": WAW}
    assert authed.put(f"/api/m/calendar/{ev['id']}", params={"scope": "this"}, json=body).status_code == 422
    assert authed.put(f"/api/m/calendar/{ev['id']}", params={"occurrence": "2030-03-21T17:00:00Z"}, json=body).status_code == 404


def test_a_single_event_can_become_a_series_and_stop_being_one(authed):
    one = authed.post("/api/m/calendar", json={"title": "Leki", "start": "2030-03-20T07:00:00Z"}).json()
    r = authed.put(f"/api/m/calendar/{one['id']}", json={"title": "Leki", "start": "2030-03-20T07:00:00Z", "repeat": "daily", "tz": WAW})
    assert r.status_code == 200 and len(listed(authed, FROM, "2030-03-23T00:00:00Z")) == 3
    r = authed.put(f"/api/m/calendar/{one['id']}", json={"title": "Leki", "start": "2030-03-20T07:00:00Z"})
    assert r.json()["repeat"] is None and len(listed(authed, FROM, "2030-03-23T00:00:00Z")) == 1


def test_repeat_is_not_offered_for_events_of_an_external_calendar(authed):
    from modules.calendar.backend.models import CalendarSource, Event

    with SessionLocal() as s:
        src = CalendarSource(kind="caldav", label="Nextcloud", url_enc="x", writable=True, created_at=datetime.now(UTC).replace(tzinfo=None))
        s.add(src)
        s.flush()
        ev = Event(title="Zdalne", start=datetime(2030, 3, 20, 9), source_id=src.id)
        s.add(ev)
        s.commit()
        eid = ev.id
    r = authed.put(f"/api/m/calendar/{eid}", json={"title": "Zdalne", "start": "2030-03-20T09:00:00Z", "repeat": "weekly", "tz": WAW})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "repeat_not_supported"


def test_a_new_series_stays_in_jarvis_even_when_new_events_go_to_a_calendar(authed):
    from modules.calendar.backend.models import CalendarSource, Event

    with SessionLocal() as s:
        s.add(CalendarSource(kind="caldav", label="Nextcloud", url_enc="x", writable=True, push_new=True, created_at=datetime.now(UTC).replace(tzinfo=None)))
        s.commit()
    single = authed.post("/api/m/calendar", json={"title": "Jednorazowe", "start": "2030-03-20T09:00:00Z"}).json()
    rep = make_series(authed)
    with SessionLocal() as s:
        assert s.get(Event, single["id"]).source_id is not None  # goes to the calendar as before
        assert s.get(Event, rep["id"]).source_id is None  # a rule is not pushed to a server (not verified live)


# --- the other readers ------------------------------------------------------------------------------------------------
def test_agenda_and_widgets_and_the_assistants_list_see_every_occurrence(authed):
    now = datetime.now(UTC).replace(microsecond=0, second=0)
    anchor = now - timedelta(days=60) + timedelta(hours=2)
    authed.post("/api/m/calendar", json={"title": "Co tydzień", "start": iso(anchor), "repeat": "weekly", "tz": WAW})
    ag = authed.get("/api/hub/agenda", params={"from": iso(now), "to": iso(now + timedelta(days=15)), "tz": WAW}).json()
    mine = [i for i in ag if i["title"] == "Co tydzień"]
    assert len(mine) in (2, 3) and len({i["start"] for i in mine}) == len(mine)
    listed_by_action = act(authed, "list_events", days=15).json()["result"]
    assert len([e for e in listed_by_action if e["title"] == "Co tydzień"]) == len(mine)
    tile = authed.get("/api/hub/widgets/calendar/upcoming", params={"view": "month"}).json()
    assert any(i["title"] == "Co tydzień" for b in tile["blocks"] for i in b.get("items", []))


def test_search_and_links_show_the_next_occurrence_of_a_series(authed):
    now = datetime.now(UTC).replace(microsecond=0, second=0)
    ev = authed.post("/api/m/calendar", json={"title": "Zebranie zespołu", "start": iso(now - timedelta(days=100)), "repeat": "weekly", "tz": WAW}).json()
    hit = next(g for g in authed.get("/api/hub/search", params={"q": "zebranie"}).json() if g["module"] == "calendar")["items"][0]
    assert hit["ref"] == f"calendar:{ev['id']}" and datetime.fromisoformat(hit["time"].replace("Z", "+00:00")) >= now - timedelta(minutes=1)
    note = authed.post("/api/m/notes", json={"content": "# Agenda"}).json()["id"]
    authed.post("/api/hub/links", json={"a": f"notes:{note}", "b": f"calendar:{ev['id']}"})
    rel = authed.get("/api/hub/links", params={"ref": f"notes:{note}"}).json()
    assert rel[0]["title"] == "Zebranie zespołu" and datetime.fromisoformat(rel[0]["time"].replace("Z", "+00:00")) >= now - timedelta(minutes=1)


def test_a_series_reminds_once_per_occurrence(authed):
    ev = make_series(authed, remind_minutes=30)
    first, second = datetime(2030, 3, 20, 17, 0), datetime(2030, 3, 27, 17, 0)
    with SessionLocal() as s:
        assert cal_router.collect_reminders(s, first - timedelta(minutes=40)) == []  # too early
        due = cal_router.collect_reminders(s, first - timedelta(minutes=20))
        assert [r.title for r in due] == ["Siłownia"] and due[0].url == f"/#/calendar?id={ev['id']}"
        assert cal_router.collect_reminders(s, first - timedelta(minutes=10)) == []  # that occurrence was done
        assert len(cal_router.collect_reminders(s, second - timedelta(minutes=5))) == 1  # and the next week's is a new one
        assert cal_router.collect_reminders(s, second + timedelta(hours=3)) == []  # started long ago: not worth a reminder


def test_the_ical_feed_has_one_event_per_occurrence_with_unique_ids(authed):
    now = datetime.now(UTC).replace(microsecond=0, second=0)
    authed.post("/api/m/calendar", json={"title": "Co tydzień", "start": iso(now + timedelta(days=1)), "repeat": "weekly", "tz": WAW})
    authed.post("/api/m/calendar", json={"title": "Raz", "start": iso(now + timedelta(days=2))})
    path = authed.post("/api/m/calendar/feed", json={"tz": WAW}).json()["path"]
    body = authed.get(path).text
    uids = [ln for ln in body.splitlines() if ln.startswith("UID:")]
    assert len(uids) == len(set(uids)) and 50 <= len(uids) <= 56  # a year ahead of weekly + the single one
    assert body.count("SUMMARY:Co tydzień") == len(uids) - 1 and "RRULE" not in body


# --- the assistant ---------------------------------------------------------------------------------------------------------
def test_assistant_actions_edit_and_delete_a_single_occurrence(authed):
    ev = make_series(authed)
    r = act(authed, "update_event", id=ev["id"], occurrence="2030-03-27T17:00:00Z", scope="this", title="Siłownia (wyjątek)")
    assert r.status_code == 200, r.text
    got = listed(authed)
    assert [(e["title"], e["start"]) for e in got][1] == ("Siłownia (wyjątek)", "2030-03-27T17:00:00Z")  # same time, own title
    r = act(authed, "delete_event", id=ev["id"], occurrence="2030-04-03T16:00:00Z", scope="this")
    assert r.status_code == 200 and r.json()["result"]["scope"] == "this"
    assert starts(listed(authed)) == ["2030-03-20T17:00:00Z", "2030-03-27T17:00:00Z"]
    assert act(authed, "delete_event", id=ev["id"], scope="this").status_code == 422  # the assistant must name the occurrence


def test_assistant_can_create_a_series_and_change_its_rule(authed):
    r = act(authed, "create_event", title="Spacer", start="2030-03-20T17:00:00Z", repeat="daily", tz=WAW)
    assert r.status_code == 200, r.text
    eid = r.json()["result"]["id"]
    assert len(listed(authed, FROM, "2030-03-23T00:00:00Z")) == 3
    assert act(authed, "update_event", id=eid, repeat="weekly").status_code == 200  # an existing series keeps its zone
    assert len(listed(authed, FROM, "2030-03-30T00:00:00Z")) == 2
    assert act(authed, "create_event", title="Bez strefy", start="2030-03-20T17:00:00Z", repeat="daily").status_code == 422


def test_listing_for_the_assistant_names_the_occurrence_so_it_can_be_edited(authed):
    now = datetime.now(UTC)
    authed.post("/api/m/calendar", json={"title": "Blisko", "start": iso(now + timedelta(days=1)), "repeat": "weekly", "tz": WAW})
    items = [e for e in act(authed, "list_events", days=20).json()["result"] if e["title"] == "Blisko"]
    assert items and all(e["occurrence"] == e["start"] and e["repeat"] == "weekly" for e in items)


def test_editing_a_series_from_another_zone_keeps_the_zone_it_repeats_in(authed):
    from modules.calendar.backend.models import Event

    ev = make_series(authed)
    r = authed.put(f"/api/m/calendar/{ev['id']}", params={"occurrence": "2030-03-20T17:00:00Z", "scope": "series"},
                   json={"title": "Siłownia", "start": "2030-03-20T17:00:00Z", "end": "2030-03-20T18:00:00Z",
                         "repeat": "weekly", "tz": "America/New_York"})  # e.g. the browser is abroad
    assert r.status_code == 200, r.text
    with SessionLocal() as s:
        assert s.get(Event, ev["id"]).repeat_tz == WAW
    assert starts(listed(authed)) == ["2030-03-20T17:00:00Z", "2030-03-27T17:00:00Z", "2030-04-03T16:00:00Z"]  # still 18:00 Warsaw


def test_migration_0018_keeps_existing_events_as_single_events(tmp_path):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine

    from app import migrate

    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    cfg = Config(str(migrate._INI))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0017")
        conn.exec_driver_sql("INSERT INTO calendar_events (title, description, start, all_day, reminded, recurring, dirty) "
                             "VALUES ('Stare', '', '2026-01-01 09:00:00', 0, 0, 0, 0)")
        command.upgrade(cfg, "0018")
        row = conn.exec_driver_sql("SELECT title, repeat, repeat_tz, exdates, reminded_for FROM calendar_events").one()
        assert tuple(row) == ("Stare", None, None, "", None)  # not a series, nothing excluded
        command.downgrade(cfg, "0017")
        assert conn.exec_driver_sql("SELECT title FROM calendar_events").scalar() == "Stare"
