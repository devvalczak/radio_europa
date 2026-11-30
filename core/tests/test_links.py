"""Links between items of different modules, shared tags, and note mentions."""
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine

from app import migrate


def _task(authed, title="Zadzwonić do księgowej"):
    return authed.post("/api/m/tasks", json={"title": title}).json()["id"]


def _note(authed, content="# Faktura\nszczegóły", tags=None):
    return authed.post("/api/m/notes", json={"content": content, "tags": tags or []}).json()["id"]


def test_link_both_directions_idempotent(authed):
    t, n = _task(authed), _note(authed)
    r = authed.post("/api/hub/links", json={"a": f"tasks:{t}", "b": f"notes:{n}"})
    assert r.status_code == 200
    again = authed.post("/api/hub/links", json={"a": f"notes:{n}", "b": f"tasks:{t}"})  # reversed: same link
    assert again.json()["id"] == r.json()["id"]

    from_task = authed.get("/api/hub/links", params={"ref": f"tasks:{t}"}).json()
    assert [(x["ref"], x["title"], x["href"]) for x in from_task] == [(f"notes:{n}", "Faktura", f"#/notes?id={n}")]
    from_note = authed.get("/api/hub/links", params={"ref": f"notes:{n}"}).json()
    assert from_note[0]["ref"] == f"tasks:{t}" and from_note[0]["title"] == "Zadzwonić do księgowej"

    assert authed.delete(f"/api/hub/links/{r.json()['id']}").status_code == 204
    assert authed.get("/api/hub/links", params={"ref": f"tasks:{t}"}).json() == []


def test_link_validation(authed):
    t = _task(authed)
    assert authed.post("/api/hub/links", json={"a": f"tasks:{t}", "b": f"tasks:{t}"}).status_code == 422  # itself
    assert authed.post("/api/hub/links", json={"a": f"tasks:{t}", "b": "notes:9999"}).status_code == 404  # missing item
    assert authed.post("/api/hub/links", json={"a": "nonsense", "b": f"tasks:{t}"}).status_code == 422
    assert authed.get("/api/hub/links", params={"ref": "x"}).status_code == 422


def test_deleting_an_item_removes_its_links_and_tags(authed):
    t, n = _task(authed), _note(authed, tags=["praca"])
    authed.post("/api/hub/links", json={"a": f"tasks:{t}", "b": f"notes:{n}"})
    authed.put("/api/hub/tags", json={"ref": f"tasks:{t}", "tags": ["pilne"]})
    assert authed.delete(f"/api/m/tasks/{t}").status_code == 204
    assert authed.get("/api/hub/links", params={"ref": f"notes:{n}"}).json() == []
    assert {x["tag"] for x in authed.get("/api/hub/tags").json()} == {"praca"}


def test_orphans_are_skipped_and_purged(authed, client):
    """A module that deletes rows without calling forget (e.g. a sync) leaves links that simply stop showing."""
    from sqlalchemy import text

    from app import db, links
    from app.hub import hub

    t, n = _task(authed), _note(authed)
    authed.post("/api/hub/links", json={"a": f"tasks:{t}", "b": f"notes:{n}"})
    with db.SessionLocal() as s:
        s.execute(text("DELETE FROM tasks WHERE id = :i"), {"i": t})
        s.commit()
    assert authed.get("/api/hub/links", params={"ref": f"notes:{n}"}).json() == []
    with db.SessionLocal() as s:
        assert links.purge_orphans(hub, s) == 1
        assert s.execute(text("SELECT count(*) FROM entity_links")).scalar() == 0


def test_tags_are_shared_and_normalised(authed):
    t, n = _task(authed), _note(authed)
    assert authed.put("/api/hub/tags", json={"ref": f"tasks:{t}", "tags": ["#Praca", " dom ", "praca", ""]}).json() == ["dom", "praca"]
    authed.put("/api/hub/tags", json={"ref": f"notes:{n}", "tags": ["praca"]})
    assert authed.get("/api/hub/tags").json() == [{"tag": "praca", "count": 2}, {"tag": "dom", "count": 1}]
    assert authed.get("/api/hub/tags", params={"ref": f"tasks:{t}"}).json() == ["dom", "praca"]
    items = authed.get("/api/hub/tags/praca/items").json()
    assert {i["ref"] for i in items} == {f"tasks:{t}", f"notes:{n}"}
    assert authed.put("/api/hub/tags", json={"ref": f"tasks:{t}", "tags": [f"t{i}" for i in range(13)]}).status_code == 422
    assert authed.put("/api/hub/tags", json={"ref": "tasks:9999", "tags": ["x"]}).status_code == 404


def test_search_finds_items_by_shared_tags_and_gives_refs(authed):
    t = _task(authed, "Zadzwonić do księgowej")
    authed.put("/api/hub/tags", json={"ref": f"tasks:{t}", "tags": ["faktury"]})
    groups = {g["module"]: g for g in authed.get("/api/hub/search", params={"q": "księgowej faktury"}).json()}
    assert groups["tasks"]["items"][0]["ref"] == f"tasks:{t}"
    assert [g["module"] for g in authed.get("/api/hub/search", params={"q": "#faktury"}).json()] == ["tasks"]


def test_notes_keep_the_tags_api_and_filter_by_tag(authed):
    n = _note(authed, tags=["Kuchnia", "kuchnia", "przepisy"])
    assert authed.get(f"/api/m/notes/{n}").json()["tags"] == ["kuchnia", "przepisy"]
    _note(authed, "Inna")
    assert [x["id"] for x in authed.get("/api/m/notes", params={"tag": "kuchnia"}).json()] == [n]
    authed.put(f"/api/m/notes/{n}", json={"content": "# X", "tags": ["nowy"]})
    assert authed.get(f"/api/m/notes/{n}").json()["tags"] == ["nowy"]


def test_note_mentions_become_links_and_follow_the_text(authed):
    t = _task(authed)
    n = _note(authed, f"# Plan\nZrobić [księgowa](#/tasks?id={t}) do piątku")
    rel = authed.get("/api/hub/links", params={"ref": f"notes:{n}"}).json()
    assert [(x["ref"], x["kind"], x["direction"]) for x in rel] == [(f"tasks:{t}", "mention", "out")]
    back = authed.get("/api/hub/links", params={"ref": f"tasks:{t}"}).json()  # backlink on the task
    assert back[0]["ref"] == f"notes:{n}" and back[0]["direction"] == "in"
    authed.put(f"/api/m/notes/{n}", json={"content": "# Plan\nbez linku", "tags": []})  # link removed from the text
    assert authed.get("/api/hub/links", params={"ref": f"tasks:{t}"}).json() == []


def test_manual_link_survives_note_edits(authed):
    t, n = _task(authed), _note(authed)
    authed.post("/api/hub/links", json={"a": f"notes:{n}", "b": f"tasks:{t}"})
    authed.put(f"/api/m/notes/{n}", json={"content": "# Nowa treść", "tags": []})
    assert len(authed.get("/api/hub/links", params={"ref": f"notes:{n}"}).json()) == 1


def test_links_need_login(client):
    assert client.get("/api/hub/links", params={"ref": "tasks:1"}).status_code == 401
    assert client.get("/api/hub/tags").status_code == 401


def test_tags_of_existing_notes_are_copied_by_the_migration(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    cfg = Config(str(migrate._INI))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0013")
        conn.exec_driver_sql("INSERT INTO notes (title, content, tags, pinned, created_at, updated_at) "
                             "VALUES ('a', '', 'Dom, #praca,dom', 0, '2026-01-01', '2026-01-01')")
        command.upgrade(cfg, "0014")
        rows = conn.exec_driver_sql("SELECT module, tag FROM entity_tags ORDER BY tag").fetchall()
    assert [tuple(r) for r in rows] == [("notes", "dom"), ("notes", "praca")]


def _mail_message(subject="Faktura za prąd"):
    from datetime import datetime

    from app import db
    from modules.mail.backend.models import MailAccount, MailMessage

    with db.SessionLocal() as s:
        acc = MailAccount(label="Dom", host="imap.example.com", username="u", password_enc="x")
        s.add(acc)
        s.flush()
        m = MailMessage(account_id=acc.id, uid=1, subject=subject, from_addr="a@b.pl", received=datetime(2026, 1, 1))
        s.add(m)
        s.commit()
        return m.id


def test_assistant_actions_never_reveal_mail_without_consent(authed):
    """The links module serves the assistant too: a link to a mail must stay invisible while the user has not allowed AI."""
    from app import db
    from app.hub import hub

    t, mail = _task(authed), _mail_message()
    # the user links them in the UI (an HTTP route: the user's own view shows the mail title)
    assert authed.post("/api/hub/links", json={"a": f"tasks:{t}", "b": f"mail:{mail}"}).status_code == 200
    assert authed.get("/api/hub/links", params={"ref": f"tasks:{t}"}).json()[0]["title"] == "Faktura za prąd"

    with db.SessionLocal() as s:
        seen = hub.call("links.list_links", {"ref": f"tasks:{t}"}, actor="module:assistant", db=s)
        assert seen == []  # consent off: the mail is not shown to the assistant
        try:
            hub.call("links.list_links", {"ref": f"mail:{mail}"}, actor="module:assistant", db=s)
            raise AssertionError("assistant must not read links of a hidden module")
        except Exception as exc:
            assert getattr(exc, "status", None) == 403 or "module_hidden" in str(exc)

    authed.put("/api/m/mail/settings", json={"allow_ai": True})
    with db.SessionLocal() as s:
        seen = hub.call("links.list_links", {"ref": f"tasks:{t}"}, actor="module:assistant", db=s)
        assert [x["title"] for x in seen] == ["Faktura za prąd"]


def test_assistant_can_link_and_tag(authed):
    from app import db
    from app.hub import hub

    t, n = _task(authed), _note(authed)
    with db.SessionLocal() as s:
        hub.call("links.link", {"a": f"tasks:{t}", "b": f"notes:{n}"}, actor="module:assistant", db=s, confirmed=True)
        s.commit()
        assert hub.call("links.set_tags", {"ref": f"tasks:{t}", "tags": ["Pilne"]}, actor="module:assistant", db=s) == ["pilne"]
        s.commit()
        found = hub.call("links.find_by_tag", {"tag": "pilne"}, actor="module:assistant", db=s)
        assert [x["ref"] for x in found] == [f"tasks:{t}"]
    assert len(authed.get("/api/hub/links", params={"ref": f"tasks:{t}"}).json()) == 1


def test_link_actions_are_marked_for_the_assistant(client):
    from app.hub import hub

    acts = {k: v for k, v in hub.actions.items() if k.startswith("links.")}
    assert {k for k, v in acts.items() if v.readonly} == {"links.list_tags", "links.find_by_tag", "links.list_links"}
    assert not acts["links.link"].readonly and not acts["links.set_tags"].readonly  # asking the user first


# --- one deletion path: deleting a declared item model forgets its links and tags -----------------------------------
def test_deleting_through_an_action_forgets_links_and_tags(authed):
    """calendar.delete_event used to be the only path with a hand-written forget; now every path goes through the model."""
    ev = authed.post("/api/m/calendar", json={"title": "Spotkanie", "start": "2030-01-01T10:00:00Z"}).json()["id"]
    n = _note(authed)
    authed.post("/api/hub/links", json={"a": f"calendar:{ev}", "b": f"notes:{n}"})
    authed.put("/api/hub/tags", json={"ref": f"calendar:{ev}", "tags": ["pilne"]})
    r = authed.post("/api/hub/actions/calendar.delete_event", json={"input": {"id": ev}, "confirmed": True})
    assert r.status_code == 200
    assert authed.get("/api/hub/links", params={"ref": f"notes:{n}"}).json() == []
    assert authed.get("/api/hub/tags").json() == []


def test_bulk_delete_helpers_forget_links_and_tags(authed):
    """A bulk DELETE skips the ORM event, so the callers forget the ids first (mail cache, calendar source removal)."""
    from datetime import UTC, datetime

    from app import db as app_db
    from app.models import EntityTag
    from modules.calendar.backend import sync
    from modules.calendar.backend.models import CalendarSource, Event
    from modules.mail.backend import service
    from modules.mail.backend.models import MailAccount, MailMessage

    with app_db.SessionLocal() as s:
        acc = MailAccount(label="A", host="h", username="u", password_enc="x")
        src = CalendarSource(kind="ics", label="S", url_enc="x", created_at=datetime.now(UTC).replace(tzinfo=None))
        s.add_all([acc, src])
        s.flush()
        now = datetime.now(UTC).replace(tzinfo=None)
        m1, m2 = (MailMessage(account_id=acc.id, uid=u, received=now) for u in (1, 2))
        e1 = Event(title="z", start=now, source_id=src.id)
        e2 = Event(title="wlasne", start=now)
        s.add_all([m1, m2, e1, e2])
        s.flush()
        s.add_all([EntityTag(module="mail", item_id=m1.id, tag="a"), EntityTag(module="mail", item_id=m2.id, tag="b"),
                   EntityTag(module="calendar", item_id=e1.id, tag="c"), EntityTag(module="calendar", item_id=e2.id, tag="d")])
        s.commit()
        ids = (m1.id, m2.id, e1.id, e2.id)
        service.drop_messages(s, MailMessage.id == ids[0])
        sync.remove_source(s, src)
        tags = {(t.module, t.item_id) for t in s.query(EntityTag).all()}
    assert tags == {("mail", ids[1]), ("calendar", ids[3])}  # only the untouched items keep their tags


# --- news articles can be linked and tagged (resolve + ref) -------------------------------------------------------
def _article(title="Rząd zapowiada podwyżki", link="https://example.com/a"):
    from datetime import datetime

    from app import db
    from modules.news.backend.models import Article, Feed

    with db.SessionLocal() as s:
        feed = Feed(url="https://example.com/rss", title="Portal")
        s.add(feed)
        s.flush()
        art = Article(feed_id=feed.id, guid="g1", title=title, link=link, published=datetime(2026, 1, 1))
        s.add(art)
        s.commit()
        return art.id, feed.id


def test_news_search_has_a_ref_and_the_article_can_be_linked(authed):
    art, _ = _article()
    hit = next(g for g in authed.get("/api/hub/search", params={"q": "podwyżki"}).json() if g["module"] == "news")["items"][0]
    assert hit["ref"] == f"news:{art}" and hit["href"] == "https://example.com/a"  # the palette still opens the article
    n = _note(authed)
    assert authed.post("/api/hub/links", json={"a": f"notes:{n}", "b": f"news:{art}"}).status_code == 200
    rel = authed.get("/api/hub/links", params={"ref": f"notes:{n}"}).json()
    assert [(x["ref"], x["title"], x["subtitle"]) for x in rel] == [(f"news:{art}", "Rząd zapowiada podwyżki", "Portal")]
    authed.put("/api/hub/tags", json={"ref": f"news:{art}", "tags": ["polityka"]})
    assert authed.get("/api/hub/tags/polityka/items").json()[0]["ref"] == f"news:{art}"


def test_removing_a_feed_forgets_its_articles_links(authed):
    art, feed = _article()
    n = _note(authed)
    authed.post("/api/hub/links", json={"a": f"notes:{n}", "b": f"news:{art}"})
    assert authed.delete(f"/api/m/news/feeds/{feed}").status_code == 204
    from app import db
    from app.models import EntityLink

    with db.SessionLocal() as s:
        assert s.query(EntityLink).count() == 0


def test_assistant_does_not_even_see_tags_that_only_mail_has(authed):
    """Tag names are the user's own words about an item: a tag that exists only on a mail stays unnamed while AI is not allowed."""
    from app import db
    from app.hub import hub

    t, mail = _task(authed), _mail_message()
    authed.put("/api/hub/tags", json={"ref": f"mail:{mail}", "tags": ["bank", "wspolny"]})
    authed.put("/api/hub/tags", json={"ref": f"tasks:{t}", "tags": ["wspolny"]})

    def seen():
        with db.SessionLocal() as s:
            return {x["tag"]: x["count"] for x in hub.call("links.list_tags", {}, actor="module:assistant", db=s)}

    assert seen() == {"wspolny": 1}  # "bank" is hidden, and "wspolny" counts only the task
    assert {x["tag"]: x["count"] for x in authed.get("/api/hub/tags").json()} == {"bank": 1, "wspolny": 2}  # the user sees all
    authed.put("/api/m/mail/settings", json={"allow_ai": True})
    assert seen() == {"bank": 1, "wspolny": 2}
