import { api, formatDay, hhmm, openQuick } from "@jarvis/sdk";
import { Button, Card, Dialog, ErrorBoundary, Kbd, LoadError, Menu, MenuEntry, ModuleIcon, PageTitle, ResizeGrip, Skeleton, Switch, Tag, toast } from "@jarvis/ui";
import {
  DndContext, DragEndEvent, DragOverEvent, DragOverlay, DragStartEvent, MeasuringStrategy, MouseSensor, TouchSensor,
  closestCenter, pointerWithin, useDraggable, useDroppable, useSensor, useSensors,
} from "@dnd-kit/core";
import { LazyMotion, MotionConfig, domMax, m } from "framer-motion";
import { useCallback, useEffect, useRef, useState } from "react";
import { BlockData, Blocks } from "./Blocks";
import { Bounds, Span, bucketOf, cols, fitUnits, presetSpan, sameSpan, spanOf } from "./dashGrid";
import { ResizePreview, useResize } from "./dashResize";
import { useMotion } from "./motion";
import { t } from "./i18n";
import { openPalette, paletteKeys } from "./Palette";
import { useQuick } from "./quick";
import { frontendModules } from "./registry";

interface CatalogEntry {
  module: string;
  module_name: string;
  widget: string;
  title: string;
  description: string;
  views: { id: string; title: string }[];
  sizes: string[];
  bounds: Bounds;
  default: string;
  refresh: number;
}
interface LayoutItem {
  module: string;
  widget: string;
  size: string;
  view: string | null;
  w?: number | null; // exact span in grid units (set by the corner handle); without it the span is the preset `size`
  h?: number | null;
}

const resizable = (c: CatalogEntry) => c.bounds.min[0] !== c.bounds.max[0] || c.bounds.min[1] !== c.bounds.max[1];
/** `size` is the preset the content is rendered for; w/h are kept only when the span is not exactly a preset. */
const withSpan = (c: CatalogEntry, s: Span): Partial<LayoutItem> => {
  const exact = c.sizes.find((z) => sameSpan(presetSpan(z), s));
  return exact ? { size: exact, w: null, h: null } : { size: bucketOf(s, c.sizes), w: s.w, h: s.h };
};
const move_ = <T,>(a: T[], from: number, to: number) => {
  const next = [...a];
  next.splice(to, 0, next.splice(from, 1)[0]);
  return next;
};
const GUIDE_KEY = "jarvis.dash.guide";
const key = (x: { module: string; widget: string }) => `${x.module}.${x.widget}`;
const TIP_KEY = "jarvis.tip.dashboard";
const touch = () => window.matchMedia?.("(pointer: coarse), (max-width: 720px)").matches;

function ago(iso: string | null, now: number): string {
  if (!iso) return "";
  const min = Math.round((now - new Date(iso).getTime()) / 60000);
  if (min < 1) return t.dash.justNow;
  if (min < 60) return t.dash.minAgo.replace("{n}", String(min));
  return hhmm(iso);
}

function useNow(ms = 30000) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(id);
  }, [ms]);
  return now;
}

function Tile({ entry, item, editing, menu, handle, grip, onFit }: {
  entry: CatalogEntry; item: LayoutItem; editing: boolean; menu: (updated: string) => MenuEntry[];
  handle?: React.HTMLAttributes<HTMLElement>; grip?: React.ReactNode; onFit?: (units: number) => void;
}) {
  const tileRef = useRef<HTMLElement>(null);
  const [blocks, setBlocks] = useState<BlockData[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [updated, setUpdated] = useState<string | null>(null);
  const now = useNow();
  const Custom = frontendModules[entry.module]?.widgets?.[entry.widget];

  const load = useCallback(() => {
    if (Custom) return;
    api<{ blocks: BlockData[]; updated_at: string }>(`/hub/widgets/${entry.module}/${entry.widget}`, { query: { size: item.size, view: item.view ?? undefined } })
      .then((r) => {
        setBlocks(r.blocks);
        setUpdated(r.updated_at);
        setFailed(false);
      })
      .catch(() => setFailed(true));
  }, [entry.module, entry.widget, item.size, item.view, Custom]);

  useEffect(() => {
    load();
    const onChanged = (e: Event) => (e as CustomEvent<{ module: string }>).detail.module === entry.module && load();
    window.addEventListener("jarvis:changed", onChanged);
    const id = entry.refresh ? setInterval(load, entry.refresh * 1000) : undefined;
    return () => {
      window.removeEventListener("jarvis:changed", onChanged);
      if (id) clearInterval(id);
    };
  }, [load, entry.refresh, entry.module]);

  // Rows are a fixed grid unit, so a tile whose content is taller than its saved size (an empty state with a button, a wider
  // theme font) would be clipped: report how many whole units the content needs; the dashboard grows the tile to that.
  useEffect(() => {
    const tile = tileRef.current;
    const blocksEl = tile?.querySelector<HTMLElement>(".tile-body > .blocks, .tile-body .blocks");
    const grid = tile?.closest<HTMLElement>(".dash");
    if (!tile || !grid || !onFit) return;
    if (!blocksEl || cols() < 12) return onFit(0); // custom widgets fill the tile; on a phone rows grow with the content
    const measure = () => {
      const body = tile.querySelector<HTMLElement>(".tile-body");
      if (body) onFit(fitUnits(tile.clientHeight - body.clientHeight + blocksEl.getBoundingClientRect().height, grid));
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(blocksEl);
    ro.observe(tile);
    return () => ro.disconnect();
  }, [blocks, failed, updated, onFit]);

  const view = entry.views.find((v) => v.id === item.view);
  const stale = updated && entry.refresh && now - new Date(updated).getTime() > entry.refresh * 3000;
  return (
    <section ref={tileRef} className={`card tile ${editing ? "editing" : ""}`} aria-label={entry.title}>
      <m.header layout="position" className="tile-head">
        {editing && <button type="button" className="bare drag-handle" aria-label={`${t.dash.dragHandle}: ${entry.title}`} {...handle}>⠿</button>}
        <a href={`#/${entry.module}`} title={entry.description}>
          <ModuleIcon id={entry.module} fallback="" />
          <h2>{entry.title}</h2>
          {view && <span className="tile-view">{view.title}</span>}
        </a>
        <Menu label={`${t.dash.tileMenu}: ${entry.title}`} trigger="⋯" entries={menu(updated ? ago(updated, now) : "")} />
      </m.header>
      {/* layout="position": while the tile's frame animates its size, the content is not stretched with it */}
      <m.div layout="position" className="tile-body">
        <ErrorBoundary compact resetKey={updated}>
        {Custom ? <Custom /> : failed ? (
          <LoadError className="tile-error" message={t.widgetFailed} onRetry={load} retryLabel={t.dash.retry} />
        ) : blocks ? <Blocks blocks={blocks} onChanged={load} /> : <Skeleton lines={item.size === "1x1" ? 2 : 3} />}
        </ErrorBoundary>
      </m.div>
      {stale && <footer className="tile-foot muted">{t.dash.stale.replace("{t}", ago(updated, now))}</footer>}
      {grip}
    </section>
  );
}

/** A tile's place in the grid. dnd-kit only reports which slot the pointer is over; framer-motion animates the move. */
function Slot({ it, entry, span, editing, menu, grip, ghost, onFit }: {
  it: LayoutItem; entry: CatalogEntry; span: Span; editing: boolean; menu: (updated: string) => MenuEntry[];
  grip: React.ReactNode; ghost: boolean; onFit: (units: number) => void;
}) {
  const drag = useDraggable({ id: key(it), disabled: !editing });
  const drop = useDroppable({ id: key(it), disabled: !editing });
  const ref = (n: HTMLDivElement | null) => {
    drag.setNodeRef(n);
    drop.setNodeRef(n);
  };
  return (
    <m.div
      ref={ref}
      layout
      data-key={key(it)}
      className={`tile-slot ${ghost ? "dragging" : ""}`}
      style={{ gridColumn: `span ${span.w}`, gridRow: `span ${span.h}` }}
      {...(editing ? drag.listeners : {})}
    >
      <Tile entry={entry} item={it} editing={editing} menu={menu} handle={drag.attributes as React.HTMLAttributes<HTMLElement>}
        grip={editing ? grip : null} onFit={onFit} />
    </m.div>
  );
}

/** Helper grid for edit mode: hairlines in the gaps between grid units (a background, not cells), plus - while a tile is
 * being resized - one outline where it will land. Same tracks as the dashboard, so the lines run between the tiles. */
function DashGuide({ target }: { target: ResizePreview | null }) {
  return (
    <div className="dash-guide" aria-hidden="true">
      {target && <i className="dash-target" style={{ gridColumn: `${target.col + 1} / span ${target.span.w}`, gridRow: `${target.row + 1} / span ${target.span.h}` }} />}
    </div>
  );
}

function Catalog({ catalog, layout, onAdd, onClose }: {
  catalog: CatalogEntry[]; layout: LayoutItem[]; onAdd: (c: CatalogEntry) => void; onClose: () => void;
}) {
  const groups = [...new Set(catalog.map((c) => c.module_name))];
  return (
    <Dialog open onClose={onClose} title={t.addWidget}>
      <p className="muted">{t.dash.catalogHint}</p>
      <div className="catalog">
        {groups.map((g) => (
          <section key={g}>
            <h3 className="eyebrow">{g}</h3>
            {catalog.filter((c) => c.module_name === g).map((c) => {
              const added = layout.some((l) => key(l) === key(c));
              return (
                <div key={key(c)} className="catalog-item">
                  <ModuleIcon id={c.module} fallback="" />
                  <div className="grow">
                    <b>{c.title}</b>
                    <small className="muted block">{c.description}</small>
                    <small className="muted block">
                      {c.sizes.map((s) => t.dash.sizes[s] ?? s).join(" · ")}
                      {c.views.length > 0 && ` — ${t.dash.views}: ${c.views.map((v) => v.title).join(", ")}`}
                    </small>
                  </div>
                  {added ? <Tag>{t.dash.onDashboard}</Tag> : <Button onClick={() => onAdd(c)}>{t.dash.add}</Button>}
                </div>
              );
            })}
          </section>
        ))}
      </div>
    </Dialog>
  );
}

const TWOFA_KEY = "jarvis.twofa.snooze";
const twofaSnoozed = () => {
  try {
    return Number(localStorage.getItem(TWOFA_KEY) ?? 0) > Date.now();
  } catch {
    return false;
  }
};

/** Shown while 2FA is off: the app is on the internet and opens SSH shells. "Later" hides it for 7 days. */
function TwofaNotice() {
  const [hidden, setHidden] = useState(twofaSnoozed);
  if (hidden) return null;
  const snooze = () => {
    try {
      localStorage.setItem(TWOFA_KEY, String(Date.now() + 7 * 86400_000));
    } catch {
      /* private mode: hide for this visit only */
    }
    setHidden(true);
  };
  return (
    <div className="notice" role="note">
      <b>{t.dash.twofaTitle}</b>
      <span className="muted">{t.dash.twofaText}</span>
      <span className="grow" />
      <Button variant="primary" onClick={() => (window.location.hash = "#/settings")}>{t.dash.twofaGo}</Button>
      <Button variant="ghost" onClick={snooze}>{t.dash.twofaLater}</Button>
    </div>
  );
}

export function Dashboard({ totpEnabled = true }: { totpEnabled?: boolean }) {
  const [catalog, setCatalog] = useState<CatalogEntry[]>([]);
  const [layout, setLayout] = useState<LayoutItem[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [editing, setEditing] = useState(false);
  const [showCatalog, setShowCatalog] = useState(false);
  const [draft, setDraft] = useState<LayoutItem[] | null>(null); // order while a tile is being dragged
  const [dragKey, setDragKey] = useState<string | null>(null);
  const [guide, setGuide] = useState(() => {
    try {
      return localStorage.getItem(GUIDE_KEY) !== "off";
    } catch {
      return true;
    }
  });
  const gridRef = useRef<HTMLDivElement>(null);
  const [fit, setFit] = useState<Record<string, number>>({}); // whole grid rows each tile's content needs (see Tile)
  const fitters = useRef<Record<string, (units: number) => void>>({});
  const onFit = (k: string) =>
    (fitters.current[k] ??= (n: number) => setFit((f) => (f[k] === n ? f : { ...f, [k]: n })));
  const spanNow = (it: LayoutItem): Span => {
    const s = spanOf(it);
    return { w: s.w, h: Math.max(s.h, fit[key(it)] ?? 0) }; // saved size is kept; the tile only grows while its content needs it
  };
  const boundsOf = (it: LayoutItem, b: Bounds): Bounds => ({ ...b, min: [b.min[0], Math.max(b.min[1], fit[key(it)] ?? 0)] });
  const transition = useMotion();
  const sensors = useSensors(
    useSensor(MouseSensor, { activationConstraint: { distance: 6 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 220, tolerance: 8 } }),
  );
  const [tip, setTip] = useState(() => {
    try {
      return localStorage.getItem(TIP_KEY) !== "off";
    } catch {
      return false;
    }
  });
  const quick = useQuick();
  const layoutRef = useRef(layout);
  layoutRef.current = layout;

  useEffect(() => {
    api<CatalogEntry[]>("/hub/widgets").then(setCatalog).catch(() => undefined);
    api<{ items: LayoutItem[] }>("/hub/layout")
      .then((r) => setLayout(r.items))
      .catch(() => toast(t.dash.layoutFailed, { tone: "error" }))
      .finally(() => setLoaded(true));
    const custom = () => setEditing(true);
    window.addEventListener("jarvis:customize", custom);
    return () => window.removeEventListener("jarvis:customize", custom);
  }, []);

  /** Every change is saved right away; destructive ones offer "Cofnij". */
  const save = async (next: LayoutItem[], message?: string, undo = false) => {
    const before = layoutRef.current;
    setLayout(next);
    try {
      await api("/hub/layout", { method: "PUT", body: next });
      if (message) toast(message, undo ? { action: { label: t.dash.undo, run: () => void save(before, t.dash.restored) } } : {});
    } catch {
      setLayout(before);
      toast(t.dash.saveFailed, { tone: "error" });
    }
  };
  const resetLayout = async () => {
    const before = layoutRef.current;
    try {
      const r = await api<{ items: LayoutItem[] }>("/hub/layout", { method: "DELETE" });
      setLayout(r.items);
      toast(t.dash.resetDone, { action: { label: t.dash.undo, run: () => void save(before, t.dash.restored) } });
    } catch {
      toast(t.dash.saveFailed, { tone: "error" });
    }
  };
  const entryOf = (it: LayoutItem) => catalog.find((c) => key(c) === key(it));
  const move = (from: number, to: number) => {
    if (to < 0 || to >= layout.length || from === to) return;
    void save(move_(layout, from, to));
  };
  const patch = (i: number, p: Partial<LayoutItem>) => save(layout.map((x, j) => (j === i ? { ...x, ...p } : x)));
  const { preview, grip } = useResize(gridRef, (k, span) => {
    const i = layout.findIndex((x) => key(x) === k);
    const entry = i >= 0 ? entryOf(layout[i]) : undefined;
    if (entry) void patch(i, withSpan(entry, span));
  });
  const toggleGuide = (on: boolean) => {
    setGuide(on);
    try {
      localStorage.setItem(GUIDE_KEY, on ? "on" : "off");
    } catch {
      /* private mode */
    }
  };

  // Drag: dnd-kit only says which slot the pointer is over (rects measured once, so the answer is stable while
  // tiles animate); the order is rebuilt from the original layout and saved once, on drop.
  const dragStart = (e: DragStartEvent) => {
    setDragKey(String(e.active.id));
    setDraft(layout);
  };
  const dragOver = (e: DragOverEvent) => {
    if (!e.over) return;
    const from = layout.findIndex((x) => key(x) === e.active.id);
    const to = layout.findIndex((x) => key(x) === e.over!.id);
    if (from >= 0 && to >= 0) setDraft(move_(layout, from, to));
  };
  const dragEnd = (e: DragEndEvent) => {
    const next = draft;
    setDraft(null);
    setDragKey(null);
    if (e.over && next && next.some((x, i) => key(x) !== key(layout[i]))) void save(next);
  };
  const dragCancel = () => {
    setDraft(null);
    setDragKey(null);
  };
  const add = (c: CatalogEntry) =>
    save([...layout, { module: c.module, widget: c.widget, size: c.default, view: c.views[0]?.id ?? null }], t.dash.added.replace("{w}", c.title));
  const hideTip = () => {
    setTip(false);
    try {
      localStorage.setItem(TIP_KEY, "off");
    } catch {
      /* private mode */
    }
  };

  const tileMenu = (it: LayoutItem, i: number, entry: CatalogEntry) => (updated: string): MenuEntry[] => [
    ...(updated ? [{ type: "note" as const, label: `${t.dash.updated} ${updated}` }] : []),
    ...(entry.views.length ? [{ type: "radio" as const, label: t.dash.view, value: it.view ?? entry.views[0].id,
      options: entry.views.map((v) => ({ value: v.id, label: v.title })), onChange: (v: string) => void patch(i, { view: v }) }] : []),
    ...(entry.sizes.length > 1 ? [{ type: "radio" as const, label: t.dash.size, value: it.w ? "" : it.size,
      options: entry.sizes.map((s) => ({ value: s, label: t.dash.sizes[s] ?? s })),
      onChange: (s: string) => void patch(i, { size: s, w: null, h: null }) }] : []),
    { type: "separator" },
    { type: "item", label: t.dash.refresh, onSelect: () => window.dispatchEvent(new CustomEvent("jarvis:changed", { detail: { module: it.module } })) },
    { type: "item", label: t.dash.open.replace("{m}", entry.module_name), onSelect: () => (window.location.hash = `#/${it.module}`) },
    ...(i > 0 ? [{ type: "item" as const, label: t.dash.moveEarlier, onSelect: () => move(i, i - 1) }] : []),
    ...(i < layout.length - 1 ? [{ type: "item" as const, label: t.dash.moveLater, onSelect: () => move(i, i + 1) }] : []),
    { type: "separator" },
    { type: "item", label: t.dash.remove, danger: true,
      onSelect: () => void save(layout.filter((_, j) => j !== i), t.dash.removed.replace("{w}", entry.title), true) },
  ];

  const hour = new Date().getHours();
  const greeting = hour < 5 ? t.greetings[0] : hour < 18 ? t.greetings[1] : t.greetings[3];
  return (
    <>
      <PageTitle
        sub={`${greeting} · ${formatDay(new Date())}`}
        actions={
          editing ? (
            <>
              <Button onClick={() => setShowCatalog(true)}>{t.addWidget}</Button>
              <Button variant="primary" onClick={() => setEditing(false)}>{t.done}</Button>
            </>
          ) : (
            <>
              <Button className="palette-btn" onClick={openPalette} aria-keyshortcuts="Control+K Meta+K">
                {t.palette.search} <Kbd>{paletteKeys()}</Kbd>
              </Button>
              <Button onClick={() => setEditing(true)}>{t.dash.customize}</Button>
            </>
          )
        }
      >
        {t.dashboard}
      </PageTitle>

      {!editing && quick.length > 0 && (
        <nav className="quick-bar" aria-label={t.dash.quickLabel}>
          <span className="eyebrow">{t.dash.quickLabel}</span>
          <button className="quick-btn" onClick={() => (window.location.hash = "#/capture")}>{t.capture.open}</button>
          {quick.map((q) => (
            <button key={q.id} className="quick-btn" onClick={() => openQuick(q.id)}>
              <ModuleIcon id={q.module} fallback="+" />
              {q.title}
            </button>
          ))}
        </nav>
      )}

      {!editing && !totpEnabled && <TwofaNotice />}

      {editing && (
        <div className="notice" role="status">
          <b>{t.dash.editTitle}</b>
          <span className="muted">{touch() ? t.dash.editHintTouch : t.dash.editHint}</span>
          <span className="grow" />
          <Switch checked={guide} onChange={toggleGuide} label={t.dash.guide} />
          <Button variant="ghost" onClick={resetLayout}>{t.dash.reset}</Button>
        </div>
      )}

      {!editing && tip && loaded && layout.length > 0 && (
        <div className="notice tip" role="note">
          <span className="muted">{touch() ? t.dash.tipTouch : t.dash.tip.replace("{k}", paletteKeys())}</span>
          <span className="grow" />
          <Button variant="ghost" onClick={hideTip}>{t.dash.gotIt}</Button>
        </div>
      )}

      {loaded && layout.length === 0 && (
        <Card className="empty-dash">
          <h2>{t.dash.emptyTitle}</h2>
          <p className="muted">{t.dash.emptyText}</p>
          <div className="row">
            <Button variant="primary" onClick={() => setShowCatalog(true)}>{t.addWidget}</Button>
            <Button onClick={resetLayout}>{t.dash.reset}</Button>
          </div>
        </Card>
      )}

      <LazyMotion features={domMax} strict>
        <MotionConfig reducedMotion="user" transition={transition}>
          <DndContext
            sensors={sensors}
            collisionDetection={(a) => {
              const hit = pointerWithin(a);
              return hit.length ? hit : closestCenter(a);
            }}
            measuring={{ droppable: { strategy: MeasuringStrategy.BeforeDragging } }}
            onDragStart={dragStart}
            onDragOver={dragOver}
            onDragEnd={dragEnd}
            onDragCancel={dragCancel}
          >
            <div className={`dash ${editing ? "editing" : ""}`} ref={gridRef}>
              {editing && guide && <DashGuide target={preview} />}
              {(draft ?? layout).map((it) => {
                const entry = entryOf(it);
                if (!entry) return null;
                const i = layout.findIndex((x) => key(x) === key(it));
                const span = preview?.key === key(it) ? preview.span : spanNow(it);
                return (
                  <Slot
                    key={key(it)}
                    it={it}
                    entry={entry}
                    span={span}
                    editing={editing}
                    ghost={dragKey === key(it)}
                    onFit={onFit(key(it))}
                    menu={tileMenu(it, i, entry)}
                    grip={resizable(entry) ? (
                      <ResizeGrip aria-label={`${t.dash.resize}: ${entry.title}`} title={t.dash.resizeHint}
                        {...grip(key(it), span, boundsOf(it, entry.bounds))} />
                    ) : null}
                  />
                );
              })}
            </div>
            <DragOverlay>
              {dragKey && (() => {
                const it = layout.find((x) => key(x) === dragKey);
                const entry = it && entryOf(it);
                return entry ? (
                  <section className="card tile drag-ghost" aria-hidden="true">
                    <header className="tile-head">
                      <span className="drag-handle">⠿</span>
                      <a><ModuleIcon id={entry.module} fallback="" /><h2>{entry.title}</h2></a>
                    </header>
                  </section>
                ) : null;
              })()}
            </DragOverlay>
          </DndContext>
        </MotionConfig>
      </LazyMotion>

      {showCatalog && <Catalog catalog={catalog} layout={layout} onAdd={add} onClose={() => setShowCatalog(false)} />}
    </>
  );
}
