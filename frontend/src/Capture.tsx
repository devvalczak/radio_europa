import { api, ApiError, clearHashParams, itemType, notifyChanged, useHashParam, useRegistry } from "@jarvis/sdk";
import { autofillTask, Button, Card, ErrorText, PageTitle, Tabs, toast } from "@jarvis/ui";
import { useEffect, useRef, useState } from "react";
import { errorText, t } from "./i18n";

type Kind = string; // task | event | shopping | note: the kinds the loaded modules accept (manifest `capture`)
interface Parsed {
  kind: Kind;
  problem: string | null;
  title: string;
  due: string | null;
  all_day: boolean;
  important: boolean;
  priority?: "high" | "normal" | "low";
  duration_minutes?: number | null;
  repeat: string | null;
  tags?: string[];
  ai: boolean;
  found: string[];
  action: string | null; // null: no module for this kind (problem "unavailable")
  input: Record<string, unknown>;
}

const durText = (m: number) => (m % 60 === 0 ? `${m / 60} h` : m > 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`);
const tz = () => Intl.DateTimeFormat().resolvedOptions().timeZone;
const when = (p: Parsed) =>
  p.due
    ? new Date(p.due).toLocaleString("pl-PL", p.all_day
        ? { weekday: "long", day: "numeric", month: "long" }
        : { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" })
    : "";

type Recognition = { lang: string; onresult: ((e: { results: { 0: { 0: { transcript: string } } } }) => void) | null; onend: (() => void) | null; start: () => void };
const speech = (): (new () => Recognition) | null => {
  const w = window as unknown as { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
};

/** One sentence in, a preview out, then the ordinary hub action (audit + toast like every other write). */
export function Capture() {
  const shared = useHashParam("text");
  const kindParam = useHashParam("kind");
  const { capture: kinds } = useRegistry();
  const [text, setText] = useState(shared ?? "");
  const [kind, setKind] = useState<Kind | null>(kindParam);
  useEffect(() => {
    if (kinds.length > 0 && kind && !kinds.some((k) => k.kind === kind)) setKind(null); // a stale or unknown ?kind=
  }, [kinds, kind]);
  const [parsed, setParsed] = useState<Parsed | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [aiMode, setAiMode] = useState(false); // the preview comes from the AI, not from the local parser
  const [aiBusy, setAiBusy] = useState(false);
  const seq = useRef(0);
  const Rec = speech();

  useEffect(() => {
    if (shared !== null || kindParam !== null) clearHashParams(); // used once: a reload must not refill the form
  }, [shared, kindParam]);

  useEffect(() => {
    if (aiMode) return; // an AI result stays until the text changes
    if (!text.trim()) {
      setParsed(null);
      setError("");
      return;
    }
    const mine = ++seq.current;
    const id = setTimeout(() => {
      api<Parsed>("/hub/capture/parse", { method: "POST", body: { text, tz: tz(), kind } })
        .then((p) => mine === seq.current && (setParsed(p), setError("")))
        .catch((e) => mine === seq.current && setError(e instanceof ApiError ? errorText(e.detail) : t.today.noNetwork));
    }, 250);
    return () => clearTimeout(id);
  }, [text, kind, aiMode]);

  const runAi = async (k: Kind | null) => {
    setAiBusy(true);
    setError("");
    try {
      const p = await api<Parsed>("/hub/capture/ai", { method: "POST", body: { text, tz: tz(), kind: k } });
      seq.current++; // drop any local-parser answer still on its way
      setParsed(p);
      setAiMode(true);
    } catch (e) {
      // the server's message is already Polish and safe to show (not configured, rate limit, unreadable answer)
      setError(e instanceof ApiError && e.detail.includes(" ") ? e.detail : t.today.noNetwork);
    } finally {
      setAiBusy(false);
    }
  };

  const save = async () => {
    if (!parsed || parsed.problem || !parsed.action) return;
    setBusy(true);
    setError("");
    try {
      const res = await api<{ result?: { id?: number } }>(`/hub/actions/${parsed.action}`, { method: "POST", body: { input: parsed.input } });
      const module = parsed.action.split(".")[0];
      notifyChanged(module);
      // these pages open a single item from ?id= (the others only open the page)
      const itemId = res?.result?.id;
      if (itemId && parsed.tags?.length) {
        // "#praca" in the sentence: the shared tags of the new item (a failure here must not hide that it was saved)
        await api("/hub/tags", { method: "PUT", body: { ref: `${module}:${itemId}`, tags: parsed.tags } }).catch(() => toast(t.capture.tagsFailed, { tone: "error" }));
      }
      const it = itemType(module); // modules that declare an item type open a single item from ?id=
      const id = it ? itemId : undefined;
      // a task written without a priority or a length: the AI (if configured) suggests them, with "Cofnij"
      if (it?.autofill && parsed.action === `${module}.${it.actions.create}` && itemId && parsed.priority !== "high" && parsed.priority !== "low" && !parsed.duration_minutes) void autofillTask(itemId, () => notifyChanged(module));
      toast(kinds.find((k) => k.kind === parsed.kind)?.saved ?? t.capture.savedFallback, { action: { label: t.quick.open, run: () => (window.location.hash = `#/${module}${id ? `?id=${id}` : ""}`) } });
      setText("");
      setKind(null);
      setParsed(null);
      setAiMode(false);
    } catch (e) {
      setError(e instanceof ApiError ? errorText(e.detail) : t.today.noNetwork);
    } finally {
      setBusy(false);
    }
  };

  const dictate = () => {
    if (!Rec) return;
    const r = new Rec();
    r.lang = "pl-PL";
    r.onresult = (e) => setText(e.results[0][0].transcript);
    r.onend = () => setListening(false);
    setListening(true);
    r.start();
  };

  return (
    <>
      <PageTitle>{t.capture.title}</PageTitle>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); void save(); }}>
        <label>
          {t.capture.label}
          <input value={text} onChange={(e) => { setText(e.target.value); setAiMode(false); }} placeholder={t.capture.placeholder} autoFocus maxLength={500} />
        </label>
        <div className="row">
          {Rec && <Button type="button" onClick={dictate} disabled={listening}>{listening ? t.capture.listening : t.capture.dictate}</Button>}
        </div>
        <p className="muted">{t.capture.hint}</p>
        {!text.trim() && (
          <div className="stack">
            <small className="muted">{t.capture.examplesLabel}</small>
            <div className="row">
              {t.capture.examples.map((ex) => (
                <Button key={ex} type="button" onClick={() => { setText(ex); setAiMode(false); }}>{ex}</Button>
              ))}
            </div>
          </div>
        )}

        {parsed && (
          <Card title={t.capture.preview}>
            <Tabs
              label={t.capture.kindLabel}
              value={parsed.kind}
              onChange={(k) => { setKind(k); if (aiMode) void runAi(k); }}
              items={kinds.map((k) => ({ value: k.kind, label: k.title }))}
            />
            <p><b>{parsed.title}</b></p>
            {parsed.due && <p className="muted">{when(parsed)}{parsed.repeat ? ` · ${t.capture.repeats[parsed.repeat] ?? ""}` : ""}</p>}
            {(parsed.priority && parsed.priority !== "normal" || parsed.duration_minutes) && (
              <p className="muted">
                {[parsed.priority === "high" ? t.capture.priHigh : parsed.priority === "low" ? t.capture.priLow : "", parsed.duration_minutes ? durText(parsed.duration_minutes) : ""].filter(Boolean).join(" · ")}
              </p>
            )}
            {parsed.tags && parsed.tags.length > 0 && <p className="muted">{parsed.tags.map((x) => `#${x}`).join(" ")}</p>}
            {parsed.input.quantity != null && Number(parsed.input.quantity) > 1 && <p className="muted">{t.capture.quantity(Number(parsed.input.quantity))}</p>}
            {parsed.problem && <p className="error">{parsed.problem === "no_date" ? t.capture.noDate : t.capture.unavailable}</p>}
            {aiMode && <p className="muted">{t.capture.fromAi}</p>}
            {parsed.ai && !aiMode && (parsed.found.length === 0 || parsed.problem) && (
              <div className="stack">
                <p className="muted">{t.capture.unsure}</p>
                <div className="row">
                  <Button type="button" onClick={() => void runAi(kind)} disabled={aiBusy}>{aiBusy ? t.capture.aiBusy : t.capture.aiButton}</Button>
                </div>
              </div>
            )}
            <div className="row">
              <Button type="submit" variant="primary" disabled={busy || !!parsed.problem}>{t.capture.save}</Button>
            </div>
          </Card>
        )}
        <ErrorText>{error}</ErrorText>
      </form>
    </>
  );
}
