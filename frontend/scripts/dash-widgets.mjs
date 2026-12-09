// Every dashboard widget at its presets and at in-between sizes, in EVERY theme (desktop) and at presets on a phone:
// nothing clipped, no sideways overflow, tiles are whole grid rows tall. A tile that grows past its saved height is only
// reported: list widgets return a preset's worth of rows that needs more than the preset's height (rows used to grow the same way).
//
//   JARVIS_URL=http://localhost:5173 JARVIS_USER=owner JARVIS_PASSWORD=... node scripts/dash-widgets.mjs [out-dir]
//
// Seeds a few notes/tasks/events with long titles (so lists are full and titles are wide) and REPLACES the account's saved
// dashboard layout. Widgets that need an outside service (mail, news, weather) are checked in their empty state only.
import { readFileSync, mkdirSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const { chromium } = createRequire(import.meta.url)("playwright");
const here = dirname(fileURLToPath(import.meta.url));
const themes = JSON.parse(readFileSync(join(here, "..", "public", "themes", "index.json"), "utf8"));
const base = (process.env.JARVIS_URL ?? "http://localhost:5173").replace(/\/$/, "");
const { JARVIS_USER: user, JARVIS_PASSWORD: password } = process.env;
const out = process.argv[2] ?? "dash-widgets";
if (!user || !password) {
  console.error("Set JARVIS_USER and JARVIS_PASSWORD (an account without 2FA).");
  process.exit(2);
}
mkdirSync(out, { recursive: true });
const H = { "X-Jarvis": "1" };
const UNIT = 3;
const CUSTOM = new Set(["brief.today", "assistant.chat", "ssh.console"]); // own React components: they may scroll inside the tile
let widgetCount = 0;
let badgeCount = 0;
const problems = [];
const report = new Map(); // "module.widget WxH" -> notes
const note = (k, v) => report.set(k, [...(report.get(k) ?? []), v]);

const presetSpan = (z) => z.split("x").map((n) => Number(n) * UNIT);
// mirror of bucketOf in src/dashGrid.ts: the largest preset that fits in the span, else the smallest
const bucketOf = (w, h, sizes) => {
  const area = (z) => presetSpan(z)[0] * presetSpan(z)[1];
  const fits = sizes.filter((z) => presetSpan(z)[0] <= w && presetSpan(z)[1] <= h);
  const pool = fits.length ? fits : [sizes.reduce((a, z) => (area(z) < area(a) ? z : a))];
  return pool.reduce((a, z) => (area(z) > area(a) ? z : a));
};
const samples = (c) => {
  const { min, max } = c.bounds;
  const mid = [Math.round((min[0] + max[0]) / 2), Math.round((min[1] + max[1]) / 2)];
  const all = [...c.sizes.map(presetSpan), min, [min[0], max[1]], [max[0], min[1]], mid, max];
  return all.filter((s, i) => all.findIndex((t) => t[0] === s[0] && t[1] === s[1]) === i);
};

const browser = await chromium.launch();
try {
  const login = await browser.newContext();
  const res = await login.request.post(`${base}/api/auth/login`, { headers: H, data: { username: user, password } });
  if (!res.ok()) throw new Error(`login failed: HTTP ${res.status()}`);
  const state = await login.storageState();
  const post = (path, data) => login.request.post(`${base}${path}`, { headers: H, data });

  const long = "Bardzo długi tytuł, który na pewno nie zmieści się w wąskim kafelku w jednej linii";
  const soon = (d) => new Date(Date.now() + d * 3600_000).toISOString();
  for (let i = 0; i < 9; i++) {
    await post("/api/m/notes", { content: `${long} ${i}\nTreść notatki numer ${i}, trochę dłuższa, żeby był podtytuł.`, pinned: i < 2 });
    await post("/api/m/tasks", { title: `${long} ${i}`, due: soon(i + 1), priority: i % 3 === 0 ? "high" : "normal" });
    await post("/api/m/calendar", { title: `${long} ${i}`, start: soon(i * 5 + 2) });
    await post("/api/hub/actions/shopping.add_item", { input: { name: `Pozycja zakupowa z długą nazwą numer ${i}` } });
  }

  const catalog = await (await login.request.get(`${base}/api/hub/widgets`)).json();
  widgetCount = catalog.length;
  const items = catalog.map((c) => ({ c, key: `${c.module}.${c.widget}`, list: samples(c) }));
  const cases = Math.max(...items.map((x) => x.list.length));

  const check = async (page, tag, layout, phone) => {
    await page.goto(`${base}/#/dashboard`, { waitUntil: "networkidle" });
    await page.waitForSelector(".tile-slot");
    await page.waitForTimeout(700);
    const r = await page.evaluate(() => {
      const grid = document.querySelector(".dash");
      const cs = getComputedStyle(grid);
      const gap = parseFloat(cs.columnGap);
      const row = parseFloat(cs.gridAutoRows);
      return {
        gap, row, overflowX: document.documentElement.scrollWidth - innerWidth,
        tiles: [...document.querySelectorAll(".tile-slot")].map((s) => {
          const b = s.querySelector(".tile-body");
          const r = s.getBoundingClientRect();
          // badges: whole inside their row, vertically centred, flush with the row's right edge, title not squeezed
          const badges = [...s.querySelectorAll(".list li .tag")].map((g) => {
            const lie = g.closest("li");
            const lc = getComputedStyle(lie);
            const lr = lie.getBoundingClientRect();
            // content box: the first row has no top padding, so its box centre is not the text centre
            const li = { top: lr.top + parseFloat(lc.paddingTop), height: lr.height - parseFloat(lc.paddingTop) - parseFloat(lc.paddingBottom), right: lr.right, width: lr.width };
            const gr = g.getBoundingClientRect();
            const t = g.closest("li").querySelector(".grow")?.getBoundingClientRect();
            return { dy: Math.abs(gr.top + gr.height / 2 - (li.top + li.height / 2)), dx: li.right - gr.right, w: gr.width, titleW: t ? t.width : 999, liW: li.width };
          });
          return { key: s.dataset.key, h: r.height, w: r.width, clipY: b.scrollHeight - b.clientHeight, clipX: b.scrollWidth - b.clientWidth, badges };
        }),
      };
    });
    if (r.overflowX > 0) problems.push(`${tag}: page overflows sideways by ${r.overflowX}px`);
    for (const t of r.tiles) {
      const it = layout.find((x) => `${x.module}.${x.widget}` === t.key);
      const [, hSaved] = it.w ? [it.w, it.h] : presetSpan(it.size);
      const n = Math.round((t.h + r.gap) / (r.row + r.gap));
      const where = `${t.key} ${it.w ?? presetSpan(it.size)[0]}x${hSaved}`;
      if (!phone) {
        if (Math.abs(t.h - (r.row * n + r.gap * (n - 1))) > 1.5) problems.push(`${tag}: ${where} is ${t.h.toFixed(1)}px tall, not whole rows`);
        if (n > hSaved) note(where, `grew to ${n} rows (${tag})`);
      }
      for (const g of t.badges) {
        badgeCount++;
        if (g.dy > 2) problems.push(`${tag}: ${where} badge off-centre by ${g.dy.toFixed(1)}px`);
        if (g.dx < -1 || g.dx > 2) problems.push(`${tag}: ${where} badge ${g.dx.toFixed(1)}px from the row's right edge`);
        if (g.w > g.liW * 0.46) problems.push(`${tag}: ${where} badge ${g.w.toFixed(0)}px wide in a ${g.liW.toFixed(0)}px row`);
        if (g.titleW < g.liW * 0.3) problems.push(`${tag}: ${where} title squeezed to ${g.titleW.toFixed(0)}px by the badge`);
      }
      if (t.clipX > 1) problems.push(`${tag}: ${where} content wider than the tile by ${t.clipX}px`);
      if (t.clipY > 1) {
        if (CUSTOM.has(t.key)) note(where, `scrolls inside (${tag})`);
        else problems.push(`${tag}: ${where} content clipped by ${t.clipY}px`);
      }
    }
    return r;
  };

  for (const theme of themes) {
    for (const phone of [false, true]) {
      const ctx = await browser.newContext({ viewport: phone ? { width: 390, height: 844 } : { width: 1280, height: 860 }, storageState: state });
      await ctx.addInitScript((id) => localStorage.setItem("jarvis.theme", id), theme.id);
      const page = await ctx.newPage();
      // every list gets one row with a long badge (a calendar source label can be any length), so the badge rules are really exercised
      await page.route(/\/api\/hub\/widgets\/[^/]+\/[^/?]+/, async (route) => {
        const resp = await route.fetch();
        const data = await resp.json().catch(() => null);
        if (data?.blocks) for (const b of data.blocks) if (b.type === "list" && b.items?.length) b.items[0].badge = "Bardzo długa nazwa kalendarza zewnętrznego";
        await route.fulfill({ response: resp, json: data ?? {} });
      });
      const errors = [];
      page.on("pageerror", (e) => errors.push(e.message));
      for (let k = 0; k < (phone ? 1 : cases); k++) {
        const layout = items.map(({ c, list }) => {
          const [w, h] = phone ? presetSpan(c.default) : list[k % list.length];
          return { module: c.module, widget: c.widget, size: bucketOf(w, h, c.sizes), view: c.views[0]?.id ?? null, w, h };
        });
        const body = layout.map((x) => (presetSpan(x.size)[0] === x.w && presetSpan(x.size)[1] === x.h ? { ...x, w: undefined, h: undefined } : x));
        const put = await login.request.put(`${base}/api/hub/layout`, { headers: H, data: body });
        if (!put.ok()) throw new Error(`PUT layout failed: ${put.status()} ${await put.text()}`);
        await check(page, `${theme.id}${phone ? "/phone" : ""}/case${k}`, body, phone);
        if (theme.id === "default" || theme.id === "terminal") if (k === 0 || k === cases - 1) await page.screenshot({ path: join(out, `${theme.id}${phone ? "-phone" : ""}-case${k}.png`), fullPage: true });
      }
      errors.forEach((e) => problems.push(`${theme.id}: js error: ${e}`));
      await ctx.close();
    }
  }
  await login.request.delete(`${base}/api/hub/layout`, { headers: H });
} finally {
  await browser.close();
}
const info = [...report].map(([k, v]) => `  ${k}: ${[...new Set(v.map((s) => s.replace(/ \(.*\)/, "")))].join(", ")} (${v.length}x)`);
if (info.length) console.log("Noted (not failures):\n" + info.join("\n"));
if (problems.length) {
  const uniq = [...new Set(problems)];
  console.error(`Widget check failed (${uniq.length}):\n  ` + uniq.slice(0, 60).join("\n  "));
  process.exit(1);
}
console.log(`All ${widgetCount} widgets OK at presets and in-between sizes in ${themes.length} themes (+ phone); ${badgeCount} badges checked.`);
