import { api, ApiError } from "@jarvis/sdk";
import { Button, confirmDialog, ErrorText, Field, Muted, Skeleton, Switch, Tag, toast } from "@jarvis/ui";
import { useCallback, useEffect, useRef, useState } from "react";
import { errorText } from "./i18n";

// Ustawienia → AI → Modele lokalne: Ollama z compose (make up-ai / make dev-ai). Jedno miejsce na pobranie modelu, szybkie
// przełączenie aktywnego i usunięcie niepotrzebnych. Aktywny model to pole „model” połączenia „Ollama (lokalny)”, które
// serwer tworzy przy pierwszym użyciu — dalej działa jak każde inne połączenie (osobno dla funkcji, tylko lokalnie, zapasowe).

interface Local {
  configured: boolean; reachable: boolean;
  models: { name: string; size_gb: number }[];
  catalog: { name: string; size_gb: number; tools: boolean; note: string; installed: boolean }[];
  connection: { id: string; model: string; enabled: boolean; is_default: boolean } | null;
  pull: { model: string; status: string; total: number; completed: number; error: string; done: boolean } | null;
}

const msg = (e: unknown) => (e instanceof ApiError ? (e.detail.includes(" ") ? e.detail : errorText(e.detail)) : "Nie udało się. Spróbuj ponownie.");

export function LocalModels({ onChange }: { onChange: () => void }) {
  const [d, setD] = useState<Local | null>(null);
  const [error, setError] = useState("");
  const [asDefault, setAsDefault] = useState(true);
  const [custom, setCustom] = useState("");
  const announced = useRef<string | null>(null);

  const load = useCallback(() => {
    api<Local>("/system/ai/local").then((r) => { setD(r); setError(""); }).catch(() => setError("Nie udało się sprawdzić Ollamy."));
  }, []);
  useEffect(load, [load]);

  const pulling = !!d?.pull && !d.pull.done;
  useEffect(() => {
    if (!pulling) return;
    const t = window.setInterval(load, 1500);
    return () => window.clearInterval(t);
  }, [pulling, load]);

  // announce a finished download once (the poll keeps returning the last state)
  useEffect(() => {
    const p = d?.pull;
    if (!p?.done || announced.current === p.model) return;
    announced.current = p.model;
    toast(p.error ? p.error : `Pobrano model ${p.model}`, p.error ? { tone: "error" } : undefined);
  }, [d]);

  const run = async (path: string, body: object, ok?: string) => {
    try {
      setD(await api<Local>(`/system/ai/local/${path}`, { method: "POST", body }));
      if (ok) toast(ok);
      onChange();
    } catch (e) {
      toast(msg(e), { tone: "error" });
      load();
    }
  };
  const use = (model: string) => run("use", { model, as_default: asDefault }, `Aktywny model: ${model}`);
  const pull = (model: string) => {
    const name = model.trim();
    if (!name) return;
    announced.current = null;
    void run("pull", { model: name });
    setCustom("");
  };
  const remove = async (model: string) => {
    if (!(await confirmDialog(`Usunąć model ${model} z dysku? Pobranie go ponownie zajmie czas.`))) return;
    void run("delete", { model }, `Usunięto ${model}`);
  };

  if (error) return (
    <section className="card stack"><h2>Modele lokalne</h2><ErrorText>{error}</ErrorText><div><Button onClick={load}>Spróbuj ponownie</Button></div></section>
  );
  if (!d) return <section className="card stack"><h2>Modele lokalne</h2><Skeleton lines={2} /></section>;
  if (!d.configured) return null;

  if (!d.reachable) return (
    <section className="card stack" aria-labelledby="ai-local">
      <h2 id="ai-local">Modele lokalne</h2>
      <Muted>
        Ollama nie odpowiada. Uruchom ją poleceniem <code>make up-ai</code> (produkcja) albo <code>make dev-ai</code> (rozwój w Dockerze);
        bez Dockera zainstaluj Ollamę na komputerze. Własny adres ustawisz w <code>JARVIS_OLLAMA_URL</code>.
      </Muted>
      <div><Button onClick={load}>Sprawdź ponownie</Button></div>
    </section>
  );

  const active = d.connection?.model ?? "";
  const p = d.pull;
  const todo = d.catalog.filter((c) => !c.installed);
  return (
    <section className="card stack" aria-labelledby="ai-local">
      <h2 id="ai-local">Modele lokalne</h2>
      <p className="muted">Modele działają na tym komputerze, a dane nie wychodzą poza niego. Przełączenie zmienia model połączenia „Ollama (lokalny)”.</p>

      {d.models.length === 0 ? (
        <Muted>Nie ma jeszcze żadnego modelu. Pobierz pierwszy z listy poniżej (na laptopie z 8 GB RAM zacznij od najmniejszego).</Muted>
      ) : (
        <>
          <Field label="Aktywny model">
            <select value={active} onChange={(e) => e.target.value && void use(e.target.value)}>
              {!active && <option value="">Wybierz model…</option>}
              {d.models.map((m) => <option key={m.name} value={m.name}>{m.name} · {m.size_gb} GB</option>)}
            </select>
          </Field>
          <Switch checked={asDefault} onChange={setAsDefault} label="Używaj go dla całej aplikacji (połączenie domyślne)" />
          {d.connection && !d.connection.is_default && (
            <small className="muted">To połączenie nie jest domyślne — działa tylko tam, gdzie wskażesz je poniżej, w „Osobno dla funkcji”.</small>
          )}
          <ul className="ai-list">
            {d.models.map((m) => (
              <li key={m.name} className="ai-conn">
                <div className="row between">
                  <span><b>{m.name}</b> <span className="muted">{m.size_gb} GB</span></span>
                  <span className="row">
                    {m.name === active && <Tag>aktywny</Tag>}
                    {m.name !== active && <Button onClick={() => void use(m.name)}>Używaj</Button>}
                    <Button variant="danger" disabled={m.name === active} onClick={() => void remove(m.name)}>Usuń</Button>
                  </span>
                </div>
              </li>
            ))}
          </ul>
        </>
      )}

      {p && !p.done && (
        <div className="stack" role="status">
          <b>Pobieram {p.model}</b>
          <progress max={p.total || undefined} value={p.total ? p.completed : undefined} />
          <small className="muted">
            {p.total ? `${Math.round((p.completed / p.total) * 100)}% · ${(p.completed / 1e9).toFixed(2)} z ${(p.total / 1e9).toFixed(2)} GB` : p.status || "Łączę…"}
          </small>
          <div><Button onClick={() => void run("pull/cancel", {})}>Przerwij</Button></div>
        </div>
      )}

      <details open={d.models.length === 0}>
        <summary>Pobierz model</summary>
        <ul className="ai-list">
          {todo.map((c) => (
            <li key={c.name} className="ai-conn">
              <div className="row between">
                <span><b>{c.name}</b> <span className="muted">~{c.size_gb} GB</span></span>
                <span className="row">
                  <Tag>{c.tools ? "z narzędziami" : "bez narzędzi"}</Tag>
                  <Button disabled={pulling} onClick={() => pull(c.name)}>Pobierz</Button>
                </span>
              </div>
              <small className="muted">{c.note}</small>
            </li>
          ))}
        </ul>
        <form className="row" onSubmit={(e) => { e.preventDefault(); pull(custom); }}>
          <Field label="Inny model (nazwa z ollama.com/library)">
            <input value={custom} maxLength={100} placeholder="np. mistral:7b" onChange={(e) => setCustom(e.target.value)} />
          </Field>
          <Button type="submit" disabled={pulling || !custom.trim()}>Pobierz</Button>
        </form>
        <small className="muted">Rozmiary są orientacyjne. „Z narzędziami” = asystent może zmieniać dane; przycisk „Sprawdź narzędzia” w połączeniu potwierdzi to dla wybranego modelu.</small>
      </details>
    </section>
  );
}
