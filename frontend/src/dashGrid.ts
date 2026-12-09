// Dashboard grid maths. The grid is 12 columns (6 on a phone) and every unit is 1/3 of the old 4-column cell,
// so the presets declared in manifests ("1x1", "2x1", "2x2") are 3x3, 6x3 and 6x6 units. Keep UNIT in sync with
// GRID_UNIT in core/app/hub_api.py (the server validates and repairs the span against the same box).
export const UNIT = 3;
export const GAP = 16;
export const ROW = (156 - 2 * GAP) / UNIT; // 41.33px: a preset row = UNIT rows + gaps = the old 156px cell

export interface Span { w: number; h: number }
export interface Bounds { min: [number, number]; max: [number, number] }
export interface Sized { size: string; w?: number | null; h?: number | null }

export const cols = () => (window.matchMedia?.("(max-width: 720px)").matches ? 6 : 12);

export function presetSpan(size: string): Span {
  const [w, h] = size.split("x").map(Number);
  return { w: w * UNIT, h: h * UNIT };
}

/** Exact span of a layout item: the stored one, or its preset when the user never used the corner handle. */
export const spanOf = (it: Sized): Span => (it.w && it.h ? { w: it.w, h: it.h } : presetSpan(it.size));

export const clampSpan = (s: Span, b: Bounds, max = cols()): Span => ({
  w: Math.max(b.min[0], Math.min(b.max[0], max, Math.round(s.w))),
  h: Math.max(b.min[1], Math.min(b.max[1], Math.round(s.h))),
});

/** The preset a tile renders its content for ("?size="): the largest one that fits inside the span, or the smallest when none does.
 * Widgets decide how many rows to return per preset, so "closest" could ask for more rows than an in-between tile has room for. */
export function bucketOf(s: Span, sizes: string[]): string {
  const area = (z: string) => presetSpan(z).w * presetSpan(z).h;
  const fits = sizes.filter((z) => presetSpan(z).w <= s.w && presetSpan(z).h <= s.h);
  const pool = fits.length ? fits : [sizes.reduce((a, z) => (area(z) < area(a) ? z : a))];
  return pool.reduce((a, z) => (area(z) > area(a) || (area(z) === area(a) && presetSpan(z).w > presetSpan(a).w) ? z : a));
}

export const sameSpan = (a: Span, b: Span) => a.w === b.w && a.h === b.h;

/** Pixel size of one grid unit, measured on the real grid (so it is right for any viewport and theme). */
export function measureGrid(grid: HTMLElement): { cell: number; row: number; gap: number; cols: number } {
  const cs = getComputedStyle(grid);
  const gap = parseFloat(cs.columnGap) || GAP;
  const n = cs.gridTemplateColumns.split(" ").length;
  const row = parseFloat(cs.gridAutoRows) || ROW;
  return { cell: (grid.clientWidth - gap * (n - 1)) / n, row, gap, cols: n };
}

/** New span for a corner drag of (dx, dy) pixels from `from`, snapped to whole grid units. */
export function dragSpan(from: Span, dx: number, dy: number, m: { cell: number; row: number; gap: number }): Span {
  return { w: from.w + Math.round(dx / (m.cell + m.gap)), h: from.h + Math.round(dy / (m.row + m.gap)) };
}

/** Whole grid rows a tile needs to show `px` pixels of content without clipping it (n rows are n*row + (n-1)*gap tall). */
export function fitUnits(px: number, grid: HTMLElement): number {
  const m = measureGrid(grid);
  return Math.max(1, Math.ceil((px + 1 + m.gap) / (m.row + m.gap))); // +1px: content heights are rounded
}
