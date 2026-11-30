import { ApiError, clearHashParams, createT, moduleApi, ModuleDef, notifyChanged, useHashParam } from "@jarvis/sdk";
import { Button, Card, confirmDialog, ErrorText, Field, ItemTags, Muted, PageTitle, RelatedPanel, Row, Switch, Tag, toast } from "@jarvis/ui";
import { useCallback, useEffect, useState } from "react";
import pl from "../locales/pl.json";

interface Alarm {
  id: number;
  label: string;
  time: string;
  days: number[];
  tz: string;
  enabled: boolean;
  next_fire: string | null;
}

const t = createT(pl);
const api = moduleApi("alarms");
const DOW = t("dow").split(",");
const browserTz = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";

const nextText = (iso: string) => new Date(iso).toLocaleString("pl-PL", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const daysText = (days: number[]) => (days.length === 0 ? t("once") : days.length === 7 ? t("everyDay") : days.map((d) => DOW[d - 1]).join(", "));

function Page() {
  const [alarms, setAlarms] = useState<Alarm[]>([]);
  const EMPTY = { label: "", time: "07:00", days: [] as number[] };
  const [draft, setDraft] = useState(EMPTY);
  const [editing, setEditing] = useState<Alarm | null>(null); // the "new alarm" card doubles as the editor, like in the calendar
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);

  const load = useCallback(() => {
    api.get<Alarm[]>().then((rows) => { setAlarms(rows); setLoaded(true); }).catch(() => setError(t("loadFailed")));
  }, []);
  useEffect(load, [load]);

  const edit = (a: Alarm) => {
    setEditing(a);
    setDraft({ label: a.label, time: a.time, days: a.days });
    setError("");
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  const stopEditing = () => {
    setEditing(null);
    setDraft(EMPTY);
  };

  // #/alarms?id=5 (search, links, notification): opens that alarm for editing
  const deep = useHashParam("id");
  useEffect(() => {
    if (!deep || !loaded) return;
    const found = alarms.find((a) => a.id === Number(deep));
    clearHashParams();
    if (found) edit(found);
    else toast(t("notFound"), { tone: "error" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [deep, loaded]);

  const save = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      setError("");
      notifyChanged("alarms"); // the dashboard tile and "Dzisiaj" follow
      load();
    } catch (e) {
      setError(e instanceof ApiError && e.status === 409 ? e.detail : t("saveFailed"));
    }
  };

  const toggleDay = (d: number) => setDraft({ ...draft, days: draft.days.includes(d) ? draft.days.filter((x) => x !== d) : [...draft.days, d] });

  return (
    <>
      <PageTitle>{t("title")}</PageTitle>
      <Card title={editing ? t("editTitle") : t("new")}>
        <Row>
          <Field label={t("time")}><input type="time" value={draft.time} onChange={(e) => setDraft({ ...draft, time: e.target.value })} /></Field>
          <Field label={t("label")}><input value={draft.label} maxLength={100} onChange={(e) => setDraft({ ...draft, label: e.target.value })} /></Field>
        </Row>
        <Muted>{t("days")}</Muted>
        <Row>
          {DOW.map((name, i) => (
            <Button key={name} variant={draft.days.includes(i + 1) ? "primary" : "default"} onClick={() => toggleDay(i + 1)}>{name}</Button>
          ))}
        </Row>
        <Row>
          <Button variant="primary" disabled={!draft.time}
            onClick={() => save(async () => {
              if (editing) {
                // the switch can be flipped while the form is open: take enabled/tz from the list, not from the copy made on "Edytuj"
                const now = alarms.find((a) => a.id === editing.id) ?? editing;
                await api.put(`/${editing.id}`, { ...draft, tz: now.tz, enabled: now.enabled });
                stopEditing();
                toast(t("saved"));
              } else {
                await api.post("", { ...draft, tz: browserTz() });
                setDraft(EMPTY);
              }
            })}>{editing ? t("save") : t("add")}</Button>
          {editing && <Button onClick={stopEditing}>{t("cancel")}</Button>}
        </Row>
        {editing && <ItemTags itemRef={`alarms:${editing.id}`} />}
        {editing && <RelatedPanel itemRef={`alarms:${editing.id}`} />}
        <small className="muted">{t("pushNote")}</small>
        <ErrorText>{error}</ErrorText>
      </Card>

      <Card>
        {alarms.length === 0 && <Muted>{t("none")}</Muted>}
        {alarms.map((a) => (
          <div key={a.id} id={`alarm-${a.id}`} className={`alarm-row ${editing?.id === a.id ? "marked" : ""}`}>
            <Row between>
              <span>
                <b className="alarm-time">{a.time}</b> {a.label}
                <small className="muted block">
                  {daysText(a.days)} · {a.enabled && a.next_fire ? `${t("next")}: ${nextText(a.next_fire)}` : t("off")}
                </small>
              </span>
              <Row>
                <Switch checked={a.enabled} label={a.enabled ? t("on") : t("off")}
                  onChange={(v) => save(() => api.put(`/${a.id}`, { label: a.label, time: a.time, days: a.days, tz: a.tz, enabled: v }))} />
                <Tag onClick={() => edit(a)}>{t("edit")}</Tag>
                <Tag onClick={() => void confirmDialog(t("confirmDelete")).then((ok) => {
                  if (ok) void save(() => api.del(`/${a.id}`)).then(() => {
                    if (editing?.id === a.id) stopEditing();
                    toast(t("removed"));
                  });
                })}>{t("remove")}</Tag>
              </Row>
            </Row>
          </div>
        ))}
      </Card>
    </>
  );
}

export default { id: "alarms", Page } satisfies ModuleDef;
