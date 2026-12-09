import { PointerEvent as ReactPointerEvent, KeyboardEvent as ReactKeyboardEvent, RefObject, useCallback, useEffect, useRef, useState } from "react";
import { Bounds, Span, clampSpan, dragSpan, measureGrid, sameSpan } from "./dashGrid";

export interface ResizePreview { key: string; span: Span; col: number; row: number }

/** Corner-drag resizing for dashboard tiles: snaps to whole grid units, shows a live preview, commits on release.
 * Escape cancels; the arrow keys on the focused grip resize by one unit (the menu presets stay for touch). */
export function useResize(gridRef: RefObject<HTMLElement>, commit: (key: string, span: Span) => void) {
  const [preview, setPreview] = useState<ResizePreview | null>(null);
  const st = useRef<{ key: string; from: Span; x: number; y: number; bounds: Bounds; m: ReturnType<typeof measureGrid>; last: Span } | null>(null);

  const stop = useCallback((apply: boolean) => {
    const s = st.current;
    st.current = null;
    setPreview(null);
    if (apply && s && !sameSpan(s.last, s.from)) commit(s.key, s.last);
  }, [commit]);

  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === "Escape" && st.current && stop(false);
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [stop]);

  /** Props for the grip of one tile (`from` = its span now). */
  const grip = (key: string, from: Span, bounds: Bounds) => ({
    onPointerDown: (e: ReactPointerEvent<HTMLElement>) => {
      const grid = gridRef.current;
      if (!grid || e.button > 0) return;
      e.preventDefault();
      e.stopPropagation(); // not a tile drag
      e.currentTarget.setPointerCapture(e.pointerId);
      const m = measureGrid(grid);
      const g = grid.getBoundingClientRect();
      const r = (e.currentTarget.closest(".tile-slot") ?? e.currentTarget).getBoundingClientRect();
      st.current = { key, from, x: e.clientX, y: e.clientY, bounds, m, last: from };
      setPreview({ key, span: from, col: Math.round((r.left - g.left) / (m.cell + m.gap)), row: Math.round((r.top - g.top) / (m.row + m.gap)) });
    },
    onPointerMove: (e: ReactPointerEvent<HTMLElement>) => {
      const s = st.current;
      if (!s) return;
      const next = clampSpan(dragSpan(s.from, e.clientX - s.x, e.clientY - s.y, s.m), s.bounds, s.m.cols);
      if (sameSpan(next, s.last)) return;
      s.last = next;
      setPreview((p) => (p ? { ...p, span: next } : p));
    },
    onPointerUp: () => stop(true),
    onPointerCancel: () => stop(false),
    onKeyDown: (e: ReactKeyboardEvent<HTMLElement>) => {
      const d: Record<string, [number, number]> = { ArrowRight: [1, 0], ArrowLeft: [-1, 0], ArrowDown: [0, 1], ArrowUp: [0, -1] };
      if (!d[e.key]) return;
      e.preventDefault();
      const next = clampSpan({ w: from.w + d[e.key][0], h: from.h + d[e.key][1] }, bounds);
      if (!sameSpan(next, from)) commit(key, next);
    },
  });

  return { preview, grip };
}
