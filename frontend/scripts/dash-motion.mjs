// Measures the dashboard grid, the helper grid, corner resize and drag-to-reorder in EVERY installed theme.
//
//   JARVIS_URL=http://localhost:5173 JARVIS_USER=owner JARVIS_PASSWORD=... \
//     node scripts/dash-motion.mjs [out-dir]
//
// Checks (desktop 1280px unless noted): preset spans have the exact pixel size of the old 4-column grid; the helper
// grid is a faint background whose period matches the tiles; the corner grip snaps to whole grid units and saves w/h; the move animates (a
// sample taken 40 ms after the drop differs from the settled position) and settles; reordering by drag is saved;
// with prefers-reduced-motion nothing is animated; on a phone the page does not overflow.
// Resets the account's saved dashboard layout. Needs Playwright + Chromium and an account without 2FA.
import { readFileSync, mkdirSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const here = dirname(fileURLToPath(import.meta.url));
const themes = JSON.parse(readFileSync(join(here, "..", "public", "themes", "index.json"), "utf8"));
const base = (process.env.JARVIS_URL ?? "http://localhost:5173").replace(/\/$/, "");
const { JARVIS_USER: user, JARVIS_PASSWORD: password } = process.env;
const out = process.argv[2] ?? "dash-motion";
if (!user || !password) {
  console.error("Set JARVIS_USER and JARVIS_PASSWORD (an account without 2FA).");
  process.exit(2);
}
mkdirSync(out, { recursive: true });
const H = { "X-Jarvis": "1" };
const problems = [];
const fail = (theme, what) => problems.push(`${theme}: ${what}`);
const near = (a, b, tol = 1.5) => Math.abs(a - b) <= tol;

const browser = await chromium.launch();
try {
  const login = await browser.newContext();
  const res = await login.request.post(`${base}/api/auth/login`, { headers: H, data: { username: user, password } });
  if (!res.ok()) throw new Error(`login failed: HTTP ${res.status()}`);
  const state = await login.storageState();
  const catalog = await (await login.request.get(`${base}/api/hub/widgets`)).json();
  const bounds = Object.fromEntries(catalog.map((w) => [`${w.module}.${w.widget}`, w.bounds]));
  const reset = async () => (await login.request.delete(`${base}/api/hub/layout`, { headers: H })).json();
  const saved = async () => (await (await login.request.get(`${base}/api/hub/layout`)).json()).items;

  const measure = (page) => page.evaluate(() => {
    const grid = document.querySelector(".dash");
    const cs = getComputedStyle(grid);
    const gap = parseFloat(cs.columnGap);
    const n = cs.gridTemplateColumns.split(" ").length;
    const g = grid.getBoundingClientRect();
    const cell = (g.width - gap * (n - 1)) / n;
    const row = parseFloat(cs.gridAutoRows);
    const slots = [...document.querySelectorAll(".tile-slot")].map((s) => {
      const r = s.getBoundingClientRect();
      return { key: s.dataset.key, x: r.left - g.left, y: r.top - g.top, w: r.width, h: r.height };
    });
    return { gap, n, cell, row, slots };
  });
  const sample = (page, key) => page.evaluate((k) => {
    const r = document.querySelector(`.tile-slot[data-key="${k}"]`).getBoundingClientRect();
    return { x: r.left, y: r.top, w: r.width, h: r.height };
  }, key);
  const differs = (a, b) => ["x", "y", "w", "h"].some((k) => Math.abs(a[k] - b[k]) > 1);

  // nothing may be clipped: every tile body shows all its content, and tiles are a whole number of grid rows tall
  const noClipping = async (page, tag, where) => {
    const m = await measure(page);
    const bad = await page.evaluate(() => [...document.querySelectorAll(".tile-slot")].filter((s) => {
      const b = s.querySelector(".tile-body");
      // own React components (chat, terminal, "Dzisiaj") scroll inside the tile by design; dash-widgets.mjs reports them
      return b && b.scrollHeight > b.clientHeight + 1 && !b.querySelector(".chat, .ssh-widget-term") && s.dataset.key !== "brief.today";
    }).map((s) => s.dataset.key));
    if (bad.length) fail(tag, `${where}: content clipped in ${bad.join(", ")}`);
    for (const s of m.slots) {
      const n = Math.round((s.h + m.gap) / (m.row + m.gap));
      if (!near(s.h, m.row * n + m.gap * (n - 1), 1.5)) fail(tag, `${where}: ${s.key} is ${s.h.toFixed(1)}px tall, not a whole number of grid rows`);
    }
    const noteBtn = page.locator('.tile-slot[data-key="notes.recent"] .tile-body button').first();
    const notes = (await noteBtn.count()) ? await noteBtn.boundingBox() : null; // only present while there are no notes: do not wait 30 s for it
    const body = await page.locator('.tile-slot[data-key="notes.recent"] .tile-body').boundingBox().catch(() => null);
    if (notes && body && notes.y + notes.height > body.y + body.height + 1) fail(tag, `${where}: the "Nowa notatka" button is cut off`);
  };

  const runTheme = async (theme, { reduced = false, phone = false } = {}) => {
    const tag = `${theme.id}${phone ? "/phone" : ""}${reduced ? "/reduced" : ""}`;
    await reset();
    const ctx = await browser.newContext({
      viewport: phone ? { width: 390, height: 844 } : { width: 1280, height: 860 },
      storageState: state,
      reducedMotion: reduced ? "reduce" : "no-preference",
    });
    await ctx.addInitScript((id) => localStorage.setItem("jarvis.theme", id), theme.id);
    const page = await ctx.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(`${base}/#/dashboard`, { waitUntil: "networkidle" });
    await page.waitForFunction((id) => document.documentElement.dataset.theme === id, theme.id, { timeout: 5000 });
    await page.waitForSelector(".tile-slot");
    await page.waitForTimeout(400);

    // 1. preset spans have the exact size of the old grid
    let m = await measure(page);
    const layout = await saved();
    const span = (it) => (it.w ? [it.w, it.h] : it.size.split("x").map((v) => Number(v) * 3));
    for (const s of m.slots) {
      const it = layout.find((x) => `${x.module}.${x.widget}` === s.key);
      const [w, h] = span(it);
      // width is exact; a tile may be taller than saved when its content needs more rows (whole rows, checked in noClipping)
      if (!near(s.w, m.cell * w + m.gap * (w - 1)) || (!phone && s.h < m.row * h + m.gap * (h - 1) - 1.5))
        fail(tag, `${s.key} is ${s.w.toFixed(1)}x${s.h.toFixed(1)}px, expected ${w}x${h} units`);
    }
    if (m.n !== (phone ? 6 : 12)) fail(tag, `${m.n} columns`);
    if (!phone) await noClipping(page, tag, "at rest");
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    if (overflow > 0) fail(tag, `horizontal overflow ${overflow}px`);
    if (phone) {
      await page.screenshot({ path: join(out, `${theme.id}-phone.png`) });
      await ctx.close();
      return errors.forEach((e) => fail(tag, `js error: ${e}`));
    }

    // 2. edit mode: the helper grid is a background of hairlines in the gaps; its period is one grid unit + gap, so every
    //    tile starts on a period boundary. It must stay faint (line alpha <= 12%) and must not be made of cells.
    await page.getByRole("button", { name: "Dostosuj pulpit" }).click();
    await page.waitForSelector(".dash-guide");
    await page.waitForTimeout(400);
    m = await measure(page);
    // measure the real pixels: hide the tiles, grab a one-pixel strip across the guide and find where the lines are
    await page.addStyleTag({ content: // themes paint their own backdrop patterns (scanlines, grids): remove them so only the guide is measured
      ".tile-slot { visibility: hidden !important; } .notice, .dash-guide { animation: none !important; } *:not(.dash-guide), *::before, *::after { background-image: none !important; } body::before, body::after, html::before, html::after, #root::before, #root::after { display: none !important; }" });
    const gb = await page.locator(".dash").boundingBox();
    const scan = async (clip, axis) => {
      const png = (await page.screenshot({ clip })).toString("base64");
      return page.evaluate(async ({ png, axis }) => {
        const bmp = await createImageBitmap(await (await fetch(`data:image/png;base64,${png}`)).blob());
        const c = new OffscreenCanvas(bmp.width, bmp.height).getContext("2d");
        c.drawImage(bmp, 0, 0);
        const d = c.getImageData(0, 0, bmp.width, bmp.height).data;
        const n = axis === "x" ? bmp.width : bmp.height;
        const at = (i) => [0, 1, 2].map((k) => d[(axis === "x" ? i : i * bmp.width) * 4 + k]);
        const base = at(Math.floor(n * 0.5) - 20 >= 0 ? 1 : 0);
        const diff = Array.from({ length: n }, (_, i) => Math.max(...at(i).map((v, k) => Math.abs(v - base[k]))));
        return diff;
      }, { png, axis });
    };
    const clusters = (diff, min) => {
      const out = [];
      let run = [];
      diff.forEach((v, i) => (v >= min ? run.push([i, v]) : run.length && (out.push(run), (run = []))));
      if (run.length) out.push(run);
      return out.map((r) => ({ at: r.reduce((a, [i, v]) => a + i * v, 0) / r.reduce((a, [, v]) => a + v, 0) + 0.5, peak: Math.max(...r.map(([, v]) => v)) }));
    };
    const P = m.cell + m.gap, Q = m.row + m.gap;
    const xs = clusters(await scan({ x: gb.x, y: gb.y + Q / 2, width: gb.width, height: 1 }, "x"), 2);
    const ys = clusters(await scan({ x: gb.x + P / 2, y: gb.y, width: 1, height: Math.min(gb.height, Q * 6) }, "y"), 2);
    const g = { alpha: Math.max(...xs.map((c) => c.peak), ...ys.map((c) => c.peak)) / 255, children: await page.locator(".dash-guide > *").count() };
    const badX = xs.filter((c, i) => Math.abs(c.at - (P * (i + 1) - m.gap / 2)) > 1.2);
    const badY = ys.filter((c, i) => Math.abs(c.at - (Q * (i + 1) - m.gap / 2)) > 1.2);
    if (xs.length !== m.n - 1 || badX.length) fail(tag, `${xs.length} vertical guide lines (expected ${m.n - 1}), ${badX.length} off their gap centre`);
    if (ys.length < 3 || badY.length) fail(tag, `${ys.length} horizontal guide lines, ${badY.length} off their gap centre`);
    await page.addStyleTag({ content: ".tile-slot { visibility: visible !important; }" });
    const off = m.slots.filter((s) => {
      const fx = s.x % (m.cell + m.gap), fy = s.y % (m.row + m.gap);
      return Math.min(fx, m.cell + m.gap - fx) > 1.5 || Math.min(fy, m.row + m.gap - fy) > 1.5;
    });
    if (off.length) fail(tag, `${off.length} tile(s) do not start on a guide period`);
    if (g.alpha > 0.12) fail(tag, `guide lines too visible: contrast ${(g.alpha * 100).toFixed(1)}% of full range`);
    if (g.alpha < 0.01) fail(tag, "guide lines not visible at all");
    if (g.children > 0) fail(tag, `guide has ${g.children} child elements at rest (cells?)`);
    await page.screenshot({ path: join(out, `${theme.id}-edit.png`) });

    await noClipping(page, tag, "edit mode");

    // 3. corner resize: +1 unit each way (clamped), saved, animated, settled
    const target = m.slots.find((s) => {
      const b = bounds[s.key];
      const it = layout.find((x) => `${x.module}.${x.widget}` === s.key);
      return b && span(it)[0] < b.max[0];
    });
    if (!target) fail(tag, "no resizable tile to test");
    else {
      const it = layout.find((x) => `${x.module}.${x.widget}` === target.key);
      const [w0, h0] = span(it);
      const b = bounds[target.key];
      const grip = page.locator(`.tile-slot[data-key="${target.key}"] .resize-grip`);
      const box = await grip.boundingBox();
      const sx = box.x + box.width / 2, sy = box.y + box.height / 2;
      await page.mouse.move(sx, sy);
      await page.mouse.down();
      await page.mouse.move(sx + (m.cell + m.gap) * 1.1, sy + (m.row + m.gap) * 1.1, { steps: 6 });
      await page.waitForTimeout(500);
      const w1 = Math.min(w0 + 1, b.max[0]), h1 = Math.min(h0 + 1, b.max[1]);
      const live = await sample(page, target.key);
      if (!near(live.w, m.cell * w1 + m.gap * (w1 - 1), 2)) fail(tag, `resize preview width ${live.w.toFixed(1)}, expected ${w1} units`);
      const tb = await page.locator(".dash-target").boundingBox();
      if (!tb || !near(tb.width, m.cell * w1 + m.gap * (w1 - 1), 2) || !near(tb.height, m.row * h1 + m.gap * (h1 - 1), 2))
        fail(tag, `target outline ${tb ? `${tb.width.toFixed(1)}x${tb.height.toFixed(1)}` : "missing"}, expected ${w1}x${h1} units`);
      await page.screenshot({ path: join(out, `${theme.id}-resize.png`) });
      await page.mouse.up();
      await page.waitForTimeout(700);
      const after = (await saved()).find((x) => `${x.module}.${x.widget}` === target.key);
      if (after.w !== w1 || after.h !== h1) fail(tag, `saved span ${after.w}x${after.h}, expected ${w1}x${h1}`);
    }

    // 4. drag first tile onto the second one: order saved; motion is sampled mid-flight
    const before = (await saved()).map((x) => `${x.module}.${x.widget}`);
    const a = page.locator(".tile-slot").nth(0), c = page.locator(".tile-slot").nth(1);
    const ab = await a.locator(".tile-head").boundingBox();
    const cb = await c.boundingBox();
    const firstKey = before[0], secondKey = before[1];
    const rect0 = await sample(page, secondKey);
    // record the tile's position on every frame, so the animation is seen however fast the theme's motion is
    await page.evaluate((k) => {
      window.__trace = [];
      const tick = () => {
        const el = document.querySelector(`.tile-slot[data-key="${k}"]`);
        if (el) { const r = el.getBoundingClientRect(); window.__trace.push({ x: r.left, y: r.top, w: r.width, h: r.height }); }
        window.__raf = requestAnimationFrame(tick);
      };
      tick();
    }, secondKey);
    await page.mouse.move(ab.x + 40, ab.y + 10);
    await page.mouse.down();
    await page.mouse.move(ab.x + 60, ab.y + 20, { steps: 3 });
    await page.mouse.move(cb.x + cb.width / 2, cb.y + cb.height / 2, { steps: 12 });
    await page.screenshot({ path: join(out, `${theme.id}-drag.png`) });
    await page.waitForTimeout(500);
    const settledDuringDrag = await sample(page, secondKey);
    await page.mouse.up();
    await page.waitForTimeout(800);
    const now = (await saved()).map((x) => `${x.module}.${x.widget}`);
    if (now[0] !== secondKey || now[1] !== firstKey) fail(tag, `drag did not reorder: ${before.slice(0, 2)} -> ${now.slice(0, 2)}`);
    const domOrder = await page.$$eval(".tile-slot", (els) => els.map((e) => e.dataset.key));
    if (domOrder.join() !== now.join()) fail(tag, "DOM order differs from the saved order");
    if (!differs(rect0, settledDuringDrag)) fail(tag, "the other tile did not make room during the drag");
    const trace = await page.evaluate(() => (cancelAnimationFrame(window.__raf), window.__trace));
    const between = trace.filter((r) => differs(r, rect0) && differs(r, settledDuringDrag));
    if (!reduced && !between.length) fail(tag, "no animation: the tile never showed an in-between position while making room");
    if (reduced && between.length) fail(tag, "reduced motion: the tile was seen between its two places");
    const stable1 = await sample(page, firstKey);
    await page.waitForTimeout(300);
    if (differs(stable1, await sample(page, firstKey))) fail(tag, "layout is not settled after the drop");

    errors.forEach((e) => fail(tag, `js error: ${e}`));
    await ctx.close();
  };

  for (const theme of themes) {
    await runTheme(theme);
    await runTheme(theme, { phone: true });
  }
  await runTheme(themes[0], { reduced: true });
  await reset();
} finally {
  await browser.close();
}
if (problems.length) {
  console.error("Dashboard motion check failed:\n  " + problems.join("\n  "));
  process.exit(1);
}
console.log(`Dashboard grid, helper grid, resize and drag OK in ${themes.length} themes (+ phone, reduced motion).`);
