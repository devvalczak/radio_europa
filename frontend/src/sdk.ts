import { type ComponentType, useCallback, useEffect, useRef, useState } from "react";

/**
 * What a frontend module (modules/<id>/frontend/index.tsx) exports as default.
 * Widgets are normally declarative (the backend returns blocks); `widgets` is the escape
 * hatch: a React component here replaces the block rendering of the widget with that id.
 */
export interface ModuleDef {
  id: string;
  Page: ComponentType;
  widgets?: Record<string, ComponentType>;
}

/** Tiny translator over a module's locales/pl.json: t("key", { n: 3 }) replaces {n}. */
export const createT =
  (dict: Record<string, string>) =>
  (key: string, vars: Record<string, string | number> = {}): string =>
    (dict[key] ?? key).replace(/\{(\w+)\}/g, (_, k) => String(vars[k] ?? `{${k}}`));

export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: string,
    /** Human-readable message when the server sent one (hub/ActionError: {code, detail}). */
    public info: string = "",
    /** Raw response body, e.g. FastAPI 422 validation errors [{loc, msg}]. */
    public data: unknown = undefined,
  ) {
    super(info || detail);
  }
}

/** What to show for a failed request: the server's own message, else a readable `detail`, else (for a bare code) `explain(code)`;
 *  `fallback` when it was not an API error at all (no network). One place, so every screen words errors the same way. */
export const errorMessage = (e: unknown, fallback: string, explain: (code: string) => string = (c) => c): string =>
  e instanceof ApiError ? e.info || (e.detail.includes(" ") ? e.detail : explain(e.detail)) || fallback : fallback;

/** Only the server's own sentence (`info`), else `fallback`: for forms where a raw error code must never reach the user. */
export const errorInfo = (e: unknown, fallback: string): string => (e instanceof ApiError && e.info ? e.info : fallback);

/** "Nie udało się zapisać (powód)": a module's own sentence plus the server's reason when there is one. */
export const errorWithDetail = (base: string, e: unknown): string => {
  const why = e instanceof ApiError ? e.info || e.detail : "";
  return why ? `${base} (${why})` : base;
};

/** The viewer's IANA time zone (what the API wants in `tz` fields). */
export const browserTz = (): string => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";

/** Load once on mount and again on `reload()` (retry buttons, after a change). `error` is set after a failed load until the next
 *  success; `setData` is for updates that already carry the new state (a PUT answer). The fetcher may change between renders. */
export function useLoad<T>(fetcher: () => Promise<T>) {
  const latest = useRef(fetcher);
  latest.current = fetcher;
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const reload = useCallback(() => {
    setError(null);
    latest.current().then(setData, (e) => setError(e ?? new Error("load failed")));
  }, []);
  useEffect(reload, [reload]);
  return { data, setData, error, failed: error !== null, reload };
}

/** Tell the dashboard (and anyone listening) that a module's data changed: its tiles reload. */
export const notifyChanged = (module: string) => window.dispatchEvent(new CustomEvent("jarvis:changed", { detail: { module } }));

/** What a module provides, read from its manifest by the core (GET /api/hub/registry): the item type it owns, how a
    deep link opens it and which actions create/change it. The UI asks this instead of keeping per-module lists. */
export interface ItemType {
  module: string;
  module_name: string;
  type: string;
  label: string;
  href: string; // "#/tasks?id={id}"
  capabilities: string[];
  linkable: boolean; // has `resolve`: can be linked and tagged
  open: "edit" | "highlight"; // what ?id= does on the module's page
  actions: Record<string, string>; // create / update / delete / complete -> action name, id_field -> input field
  autofill: boolean; // the module fills defaults after creation (POST /api/m/<module>/{id}/autofill)
}

/** "Utwórz z…": what a module creates from another item (manifest `accepts`). `map` goes from the source's fields
    (title, text, body = title and text) to the fields of the module's quick form; `limits` are the longest texts it takes. */
export interface Accepts {
  module: string;
  id: string;
  title: string;
  quick: string; // "<module>.<quick id>"
  map: Record<string, string>;
  limits: Record<string, number>;
}
/** What a sentence in "Dodaj zdaniem" can become (manifest `capture`), in display order. */
export interface CaptureKind {
  kind: string;
  title: string;
  module: string;
  saved: string; // the toast after saving
}
export interface Registry {
  items: ItemType[];
  accepts: Accepts[];
  capture: CaptureKind[];
  nav: { module: string; order: number }[]; // modules for the default tab bar of the phone, in order
}

let registry: Registry = { items: [], accepts: [], capture: [], nav: [] };
let registryLoad: Promise<Registry> | null = null;
const registryListeners = new Set<() => void>();

/** Loads the registry once (a failure is retried on the next call). Safe to call from anywhere. */
export function loadRegistry(): Promise<Registry> {
  registryLoad ??= api<Registry>("/hub/registry")
    .then((r) => {
      registry = r;
      registryListeners.forEach((fn) => fn());
      return registry;
    })
    .catch((e) => {
      registryLoad = null;
      throw e;
    });
  return registryLoad;
}

/** The item type of a module, from what is loaded so far (undefined: no item type, or not loaded yet). */
export const itemType = (module: string): ItemType | undefined => registry.items.find((i) => i.module === module);
/** Pages of the default phone tab bar, as the modules declare them (manifest `nav`); empty until the registry is loaded. */
export const defaultTabs = (): string[] => registry.nav.map((n) => n.module);
/** Name of an item type for people ("Zadanie"); falls back to the module id. */
export const itemLabel = (module: string): string => itemType(module)?.label ?? module;

/** Registry as React state: loads it on first use and re-renders when it arrives. */
export function useRegistry(): Registry {
  const [, bump] = useState(0);
  useEffect(() => {
    const fn = () => bump((n) => n + 1);
    registryListeners.add(fn);
    loadRegistry().catch(() => undefined);
    return () => void registryListeners.delete(fn);
  }, []);
  return registry;
}

/** Open a quick action form ("<module>.<quick id>" from the manifest `quick`) from anywhere. */
export interface QuickOpts {
  /** prefilled fields (by action field name) */
  values?: Record<string, string>;
  /** "module:id" of the item this one is created from: after saving, the two are linked ("utworzone z") */
  linkTo?: string;
}
export const openQuick = (id: string, opts: QuickOpts = {}) =>
  window.dispatchEvent(new CustomEvent("jarvis:quick", { detail: { id, ...opts } }));

interface Opts {
  method?: string;
  body?: unknown;
  query?: Record<string, string | undefined>;
  /** Return the response body as a Blob (file downloads) instead of parsing JSON. */
  blob?: boolean;
}

/* --- browser error reports ------------------------------------------------------------------------------
   The shell installs the real reporter after login (src/errorReport.ts); before that, reports are dropped. */
export type ErrorKind = "js" | "promise" | "react" | "api" | "network" | "resource";
export interface ErrorReport {
  message?: string;
  stack?: string;
  component?: string;
  source?: string;
  line?: number;
  col?: number;
  method?: string;
  path?: string;
  status?: number;
}
let reporter: ((kind: ErrorKind, data: ErrorReport) => void) | null = null;
export const setErrorReporter = (fn: typeof reporter) => (reporter = fn);
/** Send an error to the server log (jarvis.frontend). Never put text the user typed into it. */
export const reportError = (kind: ErrorKind, data: ErrorReport) => {
  try {
    reporter?.(kind, data);
  } catch {
    /* reporting must never break the app */
  }
};

export async function api<T = unknown>(path: string, opts: Opts = {}): Promise<T> {
  const url = new URL("/api" + path, window.location.origin);
  for (const [k, v] of Object.entries(opts.query ?? {})) if (v) url.searchParams.set(k, v);
  const method = opts.method ?? "GET";
  let res: Response;
  try {
    res = await fetch(url, {
      method,
      credentials: "same-origin",
      headers: { "X-Jarvis": "1", ...(opts.body ? { "Content-Type": "application/json" } : {}) },
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
  } catch (e) {
    reportError("network", { method, path: url.pathname, message: e instanceof Error ? e.message : String(e) });
    throw e;
  }
  if (res.status >= 500) reportError("api", { method, path: url.pathname, status: res.status });
  if (res.status === 204) return undefined as T;
  if (opts.blob && res.ok) return (await res.blob()) as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    // FastAPI errors: a plain string, or {code, detail} from the hub; expose the string / the code
    const d = data.detail;
    const detail = typeof d === "string" ? d : d && typeof d.code === "string" ? d.code : res.statusText;
    const info = d && typeof d === "object" && typeof d.detail === "string" ? d.detail : "";
    if (res.status === 401 && detail === "not_authenticated") window.dispatchEvent(new Event("jarvis:unauth"));
    throw new ApiError(res.status, detail, info, data);
  }
  return data as T;
}

export const moduleApi = (id: string) => ({
  get: <T>(p = "", query?: Opts["query"]) => api<T>(`/m/${id}${p}`, { query }),
  post: <T>(p: string, body: unknown) => api<T>(`/m/${id}${p}`, { method: "POST", body }),
  put: <T>(p: string, body: unknown, query?: Opts["query"]) => api<T>(`/m/${id}${p}`, { method: "PUT", body, query }),
  del: (p: string, query?: Opts["query"]) => api<void>(`/m/${id}${p}`, { method: "DELETE", query }),
});

/** A parameter of the current hash route: "#/notes?id=5" -> hashParam("id") === "5". */
export const hashParam = (name: string): string | null => {
  const q = window.location.hash.split("?")[1];
  return q ? new URLSearchParams(q).get(name) : null;
};

/** Same, re-read on every hash change (deep links from search results, notifications, widgets). */
export function useHashParam(name: string): string | null {
  const [value, setValue] = useState(() => hashParam(name));
  useEffect(() => {
    const on = () => setValue(hashParam(name));
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, [name]);
  return value;
}

/** Deep link from search, links and notifications (`#/<module>?id=5`) for modules that fetch the item by id: loads it once, clears the
 *  parameters (a reload must not reopen it) and hands it to `open`; `onMissing` when it no longer exists. */
export function useDeepLink<T>(load: (id: string) => Promise<T>, open: (item: T) => void, onMissing: () => void, param = "id") {
  const deep = useHashParam(param);
  const latest = useRef({ load, open, onMissing });
  latest.current = { load, open, onMissing };
  useEffect(() => {
    if (!deep) return;
    clearHashParams();
    latest.current.load(deep).then((x) => latest.current.open(x), () => latest.current.onMissing());
  }, [deep]);
}

/** Drop the parameters from the hash once the page has used them (so a reload does not reopen the item). */
export const clearHashParams = () => {
  const [route] = window.location.hash.split("?");
  if (window.location.hash !== route) history.replaceState(null, "", route || "#/");
};


/* --- dates: one place for how the app writes times (always the viewer's zone, Polish) ----------------------- */
export const dayKey = (d: Date) => `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`;
export const hhmm = (iso: string) => new Date(iso).toLocaleTimeString("pl-PL", { hour: "2-digit", minute: "2-digit" });
/** "27 lis, 11:00" (date only for all-day items); `weekday` adds the day name: "pt., 27 lis, 11:00". */
export const formatWhen = (iso?: string | null, allDay = false, weekday = false) =>
  iso ? new Date(iso).toLocaleString("pl-PL", { ...(weekday ? { weekday: "short" } : {}), day: "numeric", month: "short", ...(allDay ? {} : { hour: "2-digit", minute: "2-digit" }) }) : "";
/** Full date and time: "medium" = "27 lis 2026, 11:00", "short" = "27.11.2026, 11:00". Empty for a missing value. */
export const formatDateTime = (iso?: string | null, style: "medium" | "short" = "medium") =>
  iso ? new Date(iso).toLocaleString("pl-PL", { dateStyle: style, timeStyle: "short" }) : "";
/** "piątek, 27 listopada, 11:00" (without the hour for all-day items): how the assistant and quick-add read a time back. */
export const formatDayTime = (iso: string, allDay = false) =>
  new Date(iso).toLocaleString("pl-PL", { weekday: "long", day: "numeric", month: "long", ...(allDay ? {} : { hour: "2-digit", minute: "2-digit" }) });
/** A day for headings: "long" = "piątek, 27 listopada", "monthYear" = "listopad 2026". */
export const formatDay = (d: Date | string, variant: "long" | "monthYear" = "long") =>
  new Date(d).toLocaleDateString("pl-PL", variant === "long" ? { weekday: "long", day: "numeric", month: "long" } : { month: "long", year: "numeric" });
