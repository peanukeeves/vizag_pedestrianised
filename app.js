{
// ---------- helpers ----------
const $ = s => document.querySelector(s);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
// Resolve a CSS variable (which may hold light-dark()) to a concrete colour for SVG attributes.
const probe = document.createElement('span'); probe.style.display = 'none'; document.body.append(probe);
const css = v => { probe.style.color = `var(${v})`; return getComputedStyle(probe).color || '#191919'; };
const isDark = () => {
  const t = document.documentElement.dataset.theme;
  return t === 'dark' ? true : t === 'light' ? false : matchMedia('(prefers-color-scheme: dark)').matches;
};
const pad = h => String(h).padStart(2, '0');
const WD = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const istTime = ts => new Date(ts * 1000).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false });
// A published snapshot (snapshot.js sets window.SNAPSHOT) measures "ago" from when it was taken.
const SNAP = window.SNAPSHOT || null;
const nowSec = () => SNAP ? SNAP.ts : Date.now() / 1000;
const ago = ts => { const s = Math.max(0, nowSec() - ts); return s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : `${(s / 3600).toFixed(1)} h ago`; };
const short = n => n >= 1e6 ? (n / 1e6).toFixed(1) + 'M' : n >= 1e4 ? (n / 1e3).toFixed(0) + 'k' : n >= 1e3 ? (n / 1e3).toFixed(1) + 'k' : String(n);
const istClock = ts => new Date(ts * 1000).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hour12: false });
const mins = s => s < 5400 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1)} h`;
const titleCase = s => (s || '').toLowerCase().replace(/\b\w/g, c => c.toUpperCase());

async function getJSON(url) {
  const r = await fetch(url);
  const j = await r.json().catch(() => ({ error: `HTTP ${r.status}` }));
  if (!r.ok || j.error) throw new Error(j.error || `HTTP ${r.status}`);
  return j;
}

// ---------- colour (validated ramps; see README) ----------
const RAMP = {
  // One red ramp for stress and slowness; light to dark = worse in light mode, dark to bright on the dark surface.
  heat: { light: ['#ef958e', '#ea6b62', '#de3c37', '#be2323', '#971a1d', '#6f191a'],
          dark: ['#942222', '#ba2b28', '#de463f', '#ed756c', '#f69b94', '#fcc0bb'] },
  count: { light: ['#84b9f3', '#519ced', '#2370cd', '#1757ac', '#0e3d7e'],
           dark: ['#1757ac', '#2370cd', '#338ced', '#6aabf1', '#b6d5f8'] },
};
const M = {
  stress: { label: 'Stress index', unit: '', dp: 0, edges: [15, 30, 45, 60, 75], worseHigh: true, ramp: 'heat' },
  speed: { label: 'Median speed', unit: ' km/h', dp: 1, edges: [6, 9, 12, 15, 20], worseHigh: false, ramp: 'heat' },
  crawl: { label: 'Crawling share', unit: '%', dp: 0, edges: [10, 20, 30, 45, 60], worseHigh: true, ramp: 'heat' },
  delay: { label: 'Median delay', unit: ' min', dp: 1, edges: [2, 5, 10, 20, 30], worseHigh: true, ramp: 'heat' },
  buses: { label: 'Buses seen', unit: '', dp: 0, ramp: 'count' },
};
const fmt = (m, v) => v == null ? '–' : Number(v).toFixed(M[m].dp) + M[m].unit;
function edgesFor(m, values) {
  if (M[m].edges) return M[m].edges;
  const v = values.filter(x => x != null).sort((a, b) => a - b);
  if (!v.length) return [2, 3, 4, 5];
  const q = p => v[Math.min(v.length - 1, Math.floor(p * v.length))];
  const e = [q(.2), q(.4), q(.6), q(.8)];
  for (let i = 1; i < e.length; i++) if (e[i] <= e[i - 1]) e[i] = e[i - 1] + 1;
  return e;
}
function binOf(m, v, edges) {
  let i = edges.findIndex(e => v < e);
  if (i < 0) i = edges.length;
  return M[m].ramp === 'heat' && !M[m].worseHigh ? edges.length - i : i;
}
const colorOf = (m, v, edges, mode) => RAMP[M[m].ramp][mode || (isDark() ? 'dark' : 'light')][binOf(m, v, edges)];
// The map is always drawn on a light base, so map marks always use the light steps: darker = slower / worse.
const mapColor = (m, v, edges) => colorOf(m, v, edges, 'light');

// ---------- route colours: one stable colour per route, everywhere ----------
// Hues are spread by the golden angle over 80°-330° (reds and oranges are kept for stress and slowness), with three
// lightness steps, so the busiest corridor routes (first in the order) are the furthest apart.
function oklchHex(L, C, h) {
  for (let c = C; c >= 0; c -= 0.004) {
    const a = c * Math.cos(h * Math.PI / 180), b = c * Math.sin(h * Math.PI / 180);
    const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3, m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3, q = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3;
    const rgb = [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * q, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * q, -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * q];
    if (rgb.every(v => v >= -1e-4 && v <= 1.0001)) return '#' + rgb.map(v => { v = Math.min(1, Math.max(0, v)); v = v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055; return Math.round(v * 255).toString(16).padStart(2, '0'); }).join('');
  }
  return '#888888';
}
const ROUTE_L = [0.58, 0.46, 0.70], ROUTE_C = [0.15, 0.14, 0.13];
const routeIndex = new Map();   // filled from the timetable, busiest corridor routes first
const routeCache = new Map();
function routeColor(code) {
  if (!code) return null;
  if (routeCache.has(code)) return routeCache.get(code);
  let i = routeIndex.get(code);
  if (i == null) { let h = 0; for (const ch of code) h = (h * 31 + ch.charCodeAt(0)) >>> 0; i = 60 + (h % 997); }
  const c = oklchHex(ROUTE_L[i % 3], ROUTE_C[i % 3], 80 + (i * 137.508) % 250);
  routeCache.set(code, c);
  return c;
}
function setRouteOrder(codes) {
  routeIndex.clear(); routeCache.clear();
  for (const c of codes) if (!routeIndex.has(c)) routeIndex.set(c, routeIndex.size);
}
const lum = hex => { const v = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255).map(x => x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4); return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
const badgeInk = hex => (1.05 / (lum(hex) + 0.05) >= 4.5 ? '#ffffff' : '#131b26');
function badge(code, tag = 'b') {
  const b = el(tag, 'rb' + (code ? '' : ' none'), code || 'no route');
  const c = routeColor(code);
  if (c) { b.style.background = c; b.style.color = badgeInk(c); }
  return b;
}

function legend(box, m, edges, opts = {}) {
  box.replaceChildren();
  const ramp = RAMP[opts.ramp || M[m].ramp][opts.mode || (isDark() ? 'dark' : 'light')];
  const worse = isDark() && !opts.mode ? 'brighter' : 'darker';
  box.append(el('span', null, opts.title || M[m].label + (M[m].ramp === 'heat' ? `, ${worse} = more stressed:` : ':')));
  const u = M[m].unit, n = edges.length;
  ramp.slice(0, n + 1).forEach((c, ci) => {
    const i = M[m].ramp === 'heat' && !M[m].worseHigh ? n - ci : ci;
    const txt = i === 0 ? `under ${edges[0]}${u}` : i === n ? `${edges[n - 1]}${u} or more` : `${edges[i - 1]}–${edges[i]}${u}`;
    const sw = el('span', 'sw'); const sq = el('i', opts.dot ? 'dot' : null); sq.style.background = c; sw.append(sq, txt); box.append(sw);
  });
  if (opts.hatch !== false) { const sw = el('span', 'sw'); sw.append(el('i', 'hatch'), 'fewer than 3 fixes'); box.append(sw); }
  if (opts.extra) opts.extra.forEach(([cls, style, t]) => { const sw = el('span', 'sw'); const i = el('i', cls); Object.assign(i.style, style); sw.append(i, t); box.append(sw); });
}

// ---------- state & filters ----------
const state = { metric: 'stress', group: 'route', sel: null, coverage: null, corridorSegs: new Set(), showAll: false, scope: 'corridor', freeFlow: null };
for (const id of ['#f-h1', '#f-h2']) for (let h = 0; h < 24; h++) $(id).append(new Option(`${pad(h)}:00`, h));
$('#f-h2').value = 23;

function params(extra = {}) {
  const p = new URLSearchParams();
  const d = $('#f-dates').value;
  if (d === 'last7' && state.coverage?.dates?.length) {
    const last = new Date(state.coverage.dates.at(-1) + 'T00:00:00Z');
    last.setUTCDate(last.getUTCDate() - 6);
    p.set('from', last.toISOString().slice(0, 10));
  } else if (d !== 'all' && d !== 'last7') { p.set('from', d); p.set('to', d); }
  if ($('#f-days').value !== 'all') p.set('days', $('#f-days').value);
  if (+$('#f-h1').value > 0) p.set('hour_from', $('#f-h1').value);
  if (+$('#f-h2').value < 23) p.set('hour_to', $('#f-h2').value);
  if ($('#f-dir').value !== 'all') p.set('direction', $('#f-dir').value);
  if ($('#f-svc').value !== 'all') p.set('service', $('#f-svc').value);
  for (const [k, v] of Object.entries(extra)) if (v != null) p.set(k, v);
  return p;
}
const SEL_PARAM = { route: 'route', service: 'service', bus: 'bus', depot: 'depot', direction: 'direction' };

// ---------- tooltip ----------
const tip = $('#tip');
function showTip(ev, lines) {
  tip.replaceChildren(...lines);
  tip.hidden = false;
  const r = tip.getBoundingClientRect();
  let x = ev.clientX + 14, y = ev.clientY + 14;
  if (x + r.width > innerWidth - 8) x = ev.clientX - r.width - 14;
  if (y + r.height > innerHeight - 8) y = ev.clientY - r.height - 14;
  tip.style.left = Math.max(8, x) + 'px'; tip.style.top = Math.max(8, y) + 'px';
}
const hideTip = () => { tip.hidden = true; };
function tipLines(m, s, title, sub) {
  const out = [];
  const v = el('div', 'v', fmt(m, m === 'buses' ? s.buses : s[m])); v.append(el('span', 'm', ' ' + M[m].label.toLowerCase())); out.push(v);
  out.push(el('div', null, title)); if (sub) out.push(el('div', 'm', sub));
  const rows = [['Stress', s.stress, ''], ['Median speed', s.speed, ' km/h'], ['Crawling', s.crawl, '%'], ['Median delay', s.delay, ' min'], ['Fixes', s.fixes, ''], ['Buses', s.buses, '']];
  for (const [k, val, u] of rows) { if (val === undefined) continue; const r = el('div', 'r'); r.append(el('span', 'm', k), el('span', null, val == null ? '–' : val + u)); out.push(r); }
  if (s.enough === false) out.push(el('div', 'm', 'Too few fixes to rely on'));
  return out;
}

// ---------- matrix (board, days, baseline) ----------
function renderMatrix(box, rows, opt) {
  box.replaceChildren();
  box.style.gridTemplateColumns = `minmax(130px,${opt.labelW || 240}px) repeat(24,minmax(16px,1fr)) minmax(58px,auto)`;
  if (!rows.length) { const e = el('div', 'empty', opt.empty); e.style.gridColumn = '1 / -1'; box.append(e); return; }
  box.append(el('div', 'hd l', opt.rowHead || ''));
  for (let h = 0; h < 24; h++) box.append(el('div', 'hd', h % 3 === 0 ? pad(h) : ''));
  box.append(el('div', 'hd', opt.totHead || 'All day'));
  const m = opt.metric;
  rows.forEach((r, ri) => {
    const lab = el('div', 'rl' + (opt.selected === r.key ? ' sel' : ''));
    lab.append(r.badge !== undefined ? badge(r.badge) : el('b', null, r.title), el('small', null, r.sub || ''));
    lab.title = r.title + (r.sub ? ' · ' + r.sub : '');
    if (opt.onRow) { lab.tabIndex = 0; lab.setAttribute('role', 'button'); lab.onclick = () => opt.onRow(r); lab.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); opt.onRow(r); } }; }
    box.append(lab);
    for (let h = 0; h < 24; h++) {
      const s = r.cells[h], c = el('div', 'cell');
      const v = s && (m === 'buses' ? s.buses : s[m]);
      if (v != null) { c.style.backgroundColor = colorOf(m, v, opt.edges); if (s.enough === false) c.classList.add('thin'); }
      c.dataset.r = ri; c.dataset.h = h; box.append(c);
    }
    const t = el('div', 'tot', r.totText ?? fmt(m, r.total && (m === 'buses' ? r.total.buses : r.total[m])));
    if (r.totSub) t.append(el('small', null, r.totSub));
    box.append(t);
  });
  box.onpointermove = ev => {
    const c = ev.target.closest('.cell'); if (!c) return hideTip();
    const r = rows[c.dataset.r], h = +c.dataset.h, s = r.cells[h];
    if (!s) return showTip(ev, [el('div', null, r.title), el('div', 'm', `${pad(h)}:00–${pad(h + 1)}:00 IST · no data`)]);
    showTip(ev, (opt.tip || tipLines)(m, s, r.title, `${pad(h)}:00–${pad(h + 1)}:00 IST`));
  };
  box.onpointerleave = hideTip;
}

function sortRows(rows, m) {
  const val = r => r.total ? (m === 'buses' ? r.total.buses : r.total[m]) : null;
  const sign = M[m].ramp === 'heat' && !M[m].worseHigh ? 1 : -1;
  return rows.slice().sort((a, b) => (a.total.enough === b.total.enough ? 0 : a.total.enough ? -1 : 1) ||
    ((val(a) ?? (sign > 0 ? 1e9 : -1e9)) - (val(b) ?? (sign > 0 ? 1e9 : -1e9))) * sign);
}

function tableView(tbl, rows, firstHead) {
  tbl.replaceChildren();
  const th = el('thead'), tr = el('tr');
  [firstHead, 'Stress', 'Median km/h', 'Crawling %', 'Median delay min', 'Fixes', 'Buses', 'Most stressed hour'].forEach((h, i) => tr.append(el('th', i ? 'num' : null, h)));
  th.append(tr); tbl.append(th);
  const tb = el('tbody');
  for (const r of rows) {
    const s = r.total, worst = Object.entries(r.cells).filter(([, c]) => c.enough && c.stress != null).sort((a, b) => b[1].stress - a[1].stress)[0];
    const row = el('tr');
    [r.title + (r.sub ? ' · ' + r.sub : ''), s.stress, s.speed, s.crawl, s.delay, s.fixes, s.buses, worst ? `${pad(worst[0])}:00 (${worst[1].stress})` : '–']
      .forEach((v, i) => row.append(el('td', i ? 'num' : null, v == null ? '–' : String(v))));
    tb.append(row);
  }
  tbl.append(tb);
}

// ---------- board: which buses are most stressed ----------
async function loadBoard() {
  const box = $('#board'); box.style.opacity = .5;
  try {
    const d = await getJSON('/api/heat/groups?' + params({ group: state.group }));
    const m = state.metric;
    let rows = d.rows.map(r => {
      const [code, ...rest] = String(r.label).split(' · ');
      const isRoute = state.group === 'route';
      return { key: r.key, title: isRoute ? code : titleCase(r.label), sub: isRoute ? rest.join(' · ') + (r.service ? ` · ${titleCase(r.service)}` : '') : '',
               badge: isRoute ? (r.key || null) : undefined, cells: r.cells, total: r.total, totSub: `${r.total.fixes}` };
    });
    rows = sortRows(rows, m);
    const all = rows.length;
    if (!state.showAll) {
      // The chosen route always stays on the board, even when it is not among the 25 most stressed.
      const keep = state.sel?.group === state.group ? rows.find(r => r.key === state.sel.key) : null;
      rows = rows.slice(0, 25);
      if (keep && !rows.includes(keep)) rows.push(keep);
    }
    const edges = edgesFor(m, rows.flatMap(r => Object.values(r.cells).map(c => m === 'buses' ? c.buses : c[m])));
    renderMatrix(box, rows, { metric: m, edges, rowHead: { route: 'Route', service: 'Bus type', bus: 'Bus', depot: 'Depot', direction: 'Heading towards' }[state.group],
      totHead: 'All day · fixes', selected: state.sel?.group === state.group ? state.sel.key : null,
      empty: 'No fixes in the corridor for these filters yet. Leave collector.py running; rows appear as buses pass through.',
      onRow: r => {
        if (state.group === 'route') { if (r.key) showRoute({ code: r.key }, { fit: true }); return; }
        state.sel = { group: state.group, key: r.key, label: r.title + (r.sub ? ' · ' + r.sub.split(' · ')[0] : '') }; loadBoard(); loadDays();
      } });
    legend($('#board-legend'), m, edges);
    tableView($('#board-table'), rows, $('#group-tabs [aria-pressed=true]').textContent);
    $('#ff').textContent = `${d.free_flow} km/h, ${d.free_flow_basis}`;
    const note = $('#board-note'); note.replaceChildren(`${d.fixes.toLocaleString()} fixes in the corridor match these filters. Worst first, by ${M[m].label.toLowerCase()}. ` +
      (state.group === 'route' ? 'Click a route to show it on the map and day by day below.' : 'Click a row to see it day by day.'));
    if (all > 25) { const b = el('button', 'clear', state.showAll ? 'Show the top 25' : `Show all ${all}`); b.type = 'button'; b.style.marginLeft = '8px'; b.onclick = () => { state.showAll = !state.showAll; loadBoard(); }; note.append(b); }
    $('#csv-groups').href = '/api/export/groups.csv?' + params({ group: state.group });
  } catch (e) { box.replaceChildren(el('div', 'empty', 'Could not load: ' + e.message)); }
  box.style.opacity = 1;
}

// ---------- days ----------
async function loadDays() {
  const box = $('#days'); box.style.opacity = .5;
  const extra = state.sel ? { [SEL_PARAM[state.sel.group]]: state.sel.key } : {};
  $('#days-title').textContent = state.sel ? `Day by day: ${state.sel.group === 'route' ? 'route ' : ''}${state.sel.label}` : 'Day by day, hour by hour: the whole corridor';
  $('#clear-sel').hidden = !state.sel;
  try {
    const d = await getJSON('/api/heat/days?' + params(extra));
    const m = state.metric;
    const rows = d.rows.map(r => {
      const dt = new Date(r.key + 'T00:00:00Z');
      return { key: r.key, title: `${WD[dt.getUTCDay()]} ${dt.getUTCDate()} ${MON[dt.getUTCMonth()]}`, sub: `${r.total.fixes} fixes, ${r.total.buses} buses`, cells: r.cells, total: r.total };
    });
    const edges = edgesFor(m, rows.flatMap(r => Object.values(r.cells).map(c => m === 'buses' ? c.buses : c[m])));
    renderMatrix(box, rows, { metric: m, edges, rowHead: 'Date (IST)', labelW: 180,
      empty: state.sel?.group === 'route' ? `No fixes from route ${state.sel.key} in the corridor collected yet.` : 'No days collected yet for these filters.' });
    legend($('#days-legend'), m, edges);
    $('#days-note').textContent = rows.length ? `${rows.length} day(s). Each row is one date; read across for the hours, down for the same hour on other days.` : '';
    $('#csv-days').href = '/api/export/days.csv?' + params(extra);
  } catch (e) { box.replaceChildren(el('div', 'empty', 'Could not load: ' + e.message)); }
  box.style.opacity = 1;
}
$('#clear-sel').onclick = () => { if (state.sel?.group === 'route') showRoute(null); else { state.sel = null; loadBoard(); loadDays(); } };

// ---------- baseline ----------
async function loadBaseline() {
  try {
    const d = await getJSON('/api/baseline');
    const rows = d.segments.map(s => {
      const cells = {};
      s.typical_by_hour.forEach((v, h) => { if (v != null) cells[h] = { speed: v, congestion: s.congestion_by_hour[h] }; });
      const now = s.latest?.speed_now;
      return { key: s.id, title: s.label, sub: `${(s.length_m / 1000).toFixed(2)} km · free flow ${s.free_flow ?? '–'} km/h`, cells,
               totText: now != null ? `${now} km/h` : '–', totSub: s.latest ? `${s.latest.buses_last_hour} buses` : '' };
    });
    const edges = M.speed.edges;
    renderMatrix($('#base'), rows, { metric: 'speed', edges, rowHead: 'Road (stop to stop)', totHead: 'Last hour', labelW: 280,
      empty: 'Run setup_static.py to load the corridor roads.',
      tip: (m, s, title, sub) => [el('div', 'v', `${s.speed} km/h typical`), el('div', null, title), el('div', 'm', sub),
        el('div', 'm', s.congestion != null ? `${Math.round(s.congestion * 100)}% below this road's free-flow speed` : '')] });
    legend($('#base-legend'), 'speed', edges, { title: `Typical bus speed, ${isDark() ? 'brighter' : 'darker'} = slower:`, hatch: false });
    state.routes = d.routes;
    setRouteOrder(d.routes.map(r => r.code));
    renderRoutes(); syncRouteOptions();
    state.corridorSegs = new Set(d.segments.map(s => s.id));
  } catch (e) { $('#base').replaceChildren(el('div', 'empty', 'Could not load: ' + e.message)); }
}

// ---------- routes table ----------
async function loadRouteFixes() {
  try {
    const d = await getJSON('/api/heat/groups?group=route');
    state.routeFixes = new Map(d.rows.map(r => [r.key, r.total.fixes]));
    state.routeTotals = new Map(d.rows.map(r => [r.key, r.total]));
    if (d.free_flow) { state.freeFlow = d.free_flow; buildLiveRoutes(); renderLiveRoutes(); routeCard(); }
    renderRoutes();
  } catch (e) { /* no collected data yet */ }
}
// One row per route number; its timetable variants (different end points) are listed together.
function renderRoutes() {
  const tb = $('#routes tbody'); tb.replaceChildren();
  const fx = state.routeFixes || new Map();
  const groups = new Map();
  for (const r of state.routes || []) {
    const g = groups.get(r.code) || { code: r.code, trips: 0, variants: [], cats: new Set() };
    g.trips += r.trips; g.variants.push(r); if (r.category) g.cats.add(titleCase(r.category));
    groups.set(r.code, g);
  }
  const rows = [...groups.values()].sort((a, b) => b.trips - a.trips);
  for (const g of rows) {
    const tr = el('tr'); tr.tabIndex = 0; tr.title = `Show route ${g.code} on the map`;
    const pick = () => { showRoute({ code: g.code }, { fit: true }); $('#live').scrollIntoView({ behavior: 'smooth', block: 'start' }); };
    tr.onclick = pick; tr.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(); } };
    const c0 = el('td'); c0.append(badge(g.code, 'span'));
    const nm = el('td', 'name');
    g.variants.forEach((v, i) => { if (i) nm.append(el('br')); nm.append(v.name || '–'); if (g.variants.length > 1) nm.append(el('span', 'cat', ` · ${v.trips}/day`)); });
    if (state.selRoute?.code === g.code) tr.classList.add('on');
    tr.append(c0, nm, el('td', 'cat', [...g.cats].join(', ') || '–'),
      el('td', 'num', String(state.liveByCode?.get(g.code)?.buses.length ?? 0)));
    const ls = el('td', 'num'); ls.append(stressChip(state.liveByCode?.get(g.code)?.live, { none: '–' }));
    const tot = state.routeTotals?.get(g.code), cs = el('td', 'num');
    cs.append(tot && tot.stress != null ? stressChip({ stress: Math.round(tot.stress), enough: tot.enough, n: tot.fixes }) : '–');
    tr.append(ls, cs, el('td', 'num', String(g.trips)), el('td', 'num', fx.has(g.code) ? fx.get(g.code).toLocaleString() : '–'));
    tb.append(tr);
  }
  if (!rows.length) { const tr = el('tr'), td = el('td', 'empty', 'Run setup_static.py to load the timetable.'); td.colSpan = 8; tr.append(td); tb.append(tr); }
  $('#routes-note').textContent = `${rows.length} routes from the APSRTC timetable, busiest first; a route with more than one pair of end points lists each. ` +
    'Live stress is from the last 15 minutes of each route\'s buses across the city; the collected stress is from every fix in the corridor so far. ' +
    'Each route keeps the same colour on the map and in every table; click a route to show it on the map with all its stops.';
}

// ---------- upstream feed health ----------
// reclaim.city publishes how old its own input from APSRTC is. When that stalls, every number built on the
// feed goes quiet: say so, instead of letting it look like the dashboard or the collector broke.
const UPSTREAM_URL = 'https://maps.reclaim.city/apsrtc/rt/status.json', STALL_S = 300;
async function checkUpstream() {
  const box = $('#upstream');
  if (SNAP || !box) return;
  try {
    const r = await fetch(UPSTREAM_URL, { cache: 'no-cache' });
    if (!r.ok) return;
    const d = await r.json();
    const age = d.input_age_s;
    if (d.ok === false || (age != null && age > STALL_S)) {
      const since = d.input_time ? ` since ${istClock(d.input_time)} IST` : '';
      box.textContent = `No new bus positions from APSRTC${since} (${age != null ? mins(age) + ' ago' : 'unknown'}). ` +
        'The source feed has stopped, so buses on the map are old and nothing new can be collected until it resumes.';
      box.hidden = false;
    } else box.hidden = true;
  } catch (e) { /* health page unreachable: say nothing rather than raise a false alarm */ }
}
// Past stalls, recorded by the collector, so a hole in the heat maps is explained.
function renderStalls(list) {
  const p = $('#stalls');
  if (!p) return;
  if (!list.length) { p.hidden = true; return; }
  const day = ts => new Date(ts * 1000 + 19800000).toISOString().slice(0, 10);
  const fmtRange = s => {
    const end = s.until || nowSec();
    return `${istTime(s.since)}–${day(s.since) === day(end) ? istClock(end) : istTime(end)} (${mins(end - s.since)}${s.until ? '' : ', still stalled'})`;
  };
  const recent = list.slice(-3).reverse();
  const total = list.reduce((a, s) => a + ((s.until || nowSec()) - s.since), 0);
  p.textContent = `Gaps in the data, when the source feed stopped updating (IST): ${recent.map(fmtRange).join('; ')}` +
    (list.length > recent.length ? `; ${list.length - recent.length} earlier` : '') + `. Total ${mins(total)}.`;
  p.hidden = false;
}

// ---------- coverage ----------
async function loadCoverage() {
  try {
    const c = await getJSON('/api/coverage');
    state.coverage = c;
    $('#k-data').textContent = short(c.fixes || 0);
    const st = $('#status');
    if (!c.fixes) st.textContent = 'No data collected yet: start collector.py. The live map and the 7-day baseline work without it.';
    else {
      const stale = nowSec() - c.last_fix >= (window.STALE_AFTER_S || 900);
      // The collector polls the feeds every minute even when they have nothing new. If it polled recently and the
      // bus feed answered, a long gap in fixes means the feed itself has stalled, not the collector.
      const pv = c.polls_last_hour?.['vehicles.json'];
      const polling = !!pv && pv.ok > 0 && nowSec() - pv.last < 1200;
      const state = SNAP ? 'Snapshot' : !stale ? 'Collecting' : polling ? 'Collector running, but the bus feed has stalled' : 'Collector stopped?';
      st.textContent = `${state}: last fix ${ago(c.last_fix)} · ${c.days} day(s) of data, ${istTime(c.first_fix)} to ${istTime(c.last_fix)} IST · ${c.buses} buses seen, ${c.corridor_fixes.toLocaleString()} fixes in the corridor`;
    }
    renderStalls(c.stalls || []);
    const sel = $('#f-dates'), cur = sel.value;
    sel.replaceChildren(new Option('All collected', 'all'), new Option('Last 7 days', 'last7'));
    for (const d of (c.dates || []).slice().reverse()) { const dt = new Date(d + 'T00:00:00Z'); sel.append(new Option(`${WD[dt.getUTCDay()]} ${dt.getUTCDate()} ${MON[dt.getUTCMonth()]}`, d)); }
    sel.value = [...sel.options].some(o => o.value === cur) ? cur : 'all';
    const svc = $('#f-svc'), cs = svc.value;
    svc.replaceChildren(new Option('All types', 'all'));
    for (const s of c.services || []) svc.append(new Option(titleCase(s), s));
    svc.value = [...svc.options].some(o => o.value === cs) ? cs : 'all';
  } catch (e) { $('#status').textContent = 'Database not available: ' + e.message; }
}

// ---------- map ----------
const map = L.map('map', { scrollWheelZoom: false }).setView([17.7012, 83.2955], 15);
let tiles;
function setTiles() {
  if (tiles) tiles.remove();
  if (SNAP) return;   // a published snapshot may not load remote map tiles
  // OpenStreetMap tiles, greyed (or inverted in dark mode) by CSS so the data colours read.
  tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',
    { maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' }).addTo(map);
}
setTiles();
// Drawing order, bottom to top: heat grid, corridor, road speeds, route lines, the chosen route, buses.
for (const [name, z] of [['gridPane', 390], ['corPane', 391], ['roadPane', 392], ['haloPane', 394], ['routePane', 395], ['selHaloPane', 397], ['selPane', 398]]) map.createPane(name).style.zIndex = z;
const layers = { corridor: L.layerGroup().addTo(map), roads: L.layerGroup(), grid: L.layerGroup(), routes: L.layerGroup().addTo(map),
  sel: L.layerGroup().addTo(map), bus: L.layerGroup().addTo(map) };

const MAP_INK = '#131b26', MAP_BG = '#ffffff', MAP_AXIS = '#9aa1ab';
state.busColour = 'route';

async function loadCorridor() {
  try {
    const g = await getJSON('/api/corridor');
    layers.corridor.clearLayers();
    L.geoJSON(g, { pane: 'corPane', style: { color: MAP_INK, weight: 22, opacity: .10, lineCap: 'round' }, interactive: false }).addTo(layers.corridor);
    L.geoJSON(g, { pane: 'corPane', style: { color: MAP_INK, weight: 1.5, opacity: .7, dashArray: '4 4' }, interactive: false }).addTo(layers.corridor);
    if (g.axis) for (const k of ['from', 'to']) L.marker([g.axis[k][1], g.axis[k][0]], { icon: L.divIcon({ className: '', html: '', iconSize: [0, 0] }) })
      .bindTooltip(g.axis[k + '_name'], { permanent: true, direction: k === 'from' ? 'right' : 'left', offset: [k === 'from' ? 8 : -8, 0] }).addTo(layers.corridor);
  } catch (e) { /* corridor not set up yet */ }
}

// The map legend sits under the map: one row for the buses, one for the roads, one for the heat grid when shown.
function mapLegend() {
  const box = $('#map-legend'); box.replaceChildren();
  const ramp = RAMP.heat.light, e = M.speed.edges, n = e.length;
  const speedSwatches = (row, shape) => ramp.forEach((c, ci) => {
    const i = n - ci, txt = i === 0 ? `under ${e[0]} km/h` : i === n ? `${e[n - 1]} km/h or more` : `${e[i - 1]}–${e[i]} km/h`;
    const sw = el('span', 'sw'); const sq = el('i', shape); sq.style.background = c; sw.append(sq, txt); row.append(sw);
  });
  if (map.hasLayer(layers.bus)) {
    const row = el('div', 'legend');
    if (state.busColour === 'route') {
      row.append(el('span', null, 'Buses, in their route\'s colour:'));
      const inC = (state.live?.buses || []).filter(b => b.in_corridor);
      const codes = [...new Set(inC.map(b => b.route).filter(Boolean))].sort((a, b) => (routeIndex.get(a) ?? 1e6) - (routeIndex.get(b) ?? 1e6));
      for (const c of codes) row.append(badge(c, 'span'));
      row.append(el('span', null, codes.length ? 'in the corridor now (large dots, black ring); smaller dots are buses elsewhere. Click a bus or a line for its route.' : 'no bus in the corridor right now; dots show buses elsewhere'));
    } else {
      row.append(el('span', null, 'Bus speed, darker = slower:'));
      speedSwatches(row, 'dot');
      const ring = el('span', 'sw'), ri = el('i', 'dot'); Object.assign(ri.style, { background: 'transparent', border: `2px solid ${css('--ink')}` }); ring.append(ri, 'ring: in the corridor');
      const ns = el('span', 'sw'), ni = el('i', 'dot'); ni.style.background = MAP_AXIS; ns.append(ni, 'no speed yet');
      row.append(ring, ns);
    }
    box.append(row);
  }
  if (map.hasLayer(layers.routes) && state.geo) {
    const row = el('div', 'legend');
    row.append(el('span', null, 'Bus routes through the corridor:'));
    const ln = el('span', 'sw'), li = el('i', 'bar'); li.style.background = MAP_AXIS; ln.append(li, "solid line in each route's colour");
    const st = el('span', 'sw'), si = el('i', 'dot'); Object.assign(si.style, { background: MAP_BG, border: `2px solid ${MAP_INK}` }); st.append(si, 'bus stop (zoom in)');
    row.append(ln, st, el('span', null, 'Point at a line to see every route on that road; click a line, a bus or a route in the tables to show that route with all its stops.'));
    box.append(row);
  }
  if (map.hasLayer(layers.roads)) {
    const row = el('div', 'legend'); row.append(el('span', null, 'Road speed, last hour, darker = slower:')); speedSwatches(row, 'bar'); box.append(row);
  }
  if (map.hasLayer(layers.grid) && state.gridEdges) {
    const row = el('div', 'legend');
    legend(row, state.metric, state.gridEdges, { title: `Heat grid${state.gridRoute ? `, route ${state.gridRoute} only` : ', all routes'}, ${M[state.metric].label.toLowerCase()}, darker = worse:`, hatch: false, mode: 'light', ramp: 'heat' });
    box.append(row);
  }
}

// A bus dot: big with a dark ring in the corridor; the bus whose route is shown is ringed larger; others fade while a route is shown.
function busStyle(b) {
  const byRoute = state.busColour === 'route', r = state.selRoute;
  const fill = byRoute ? (routeColor(b.route) || MAP_AXIS) : b.speed != null ? mapColor('speed', b.speed, M.speed.edges) : MAP_AXIS;
  const dim = r && !onSelRoute(b), me = r?.bus && r.bus.reg === b.reg;
  return { radius: me ? 10 : b.in_corridor ? 8 : byRoute ? 4.5 : 5, weight: me ? 3.5 : b.in_corridor ? 2.5 : 1.5,
    color: me || b.in_corridor ? MAP_INK : MAP_BG, fillColor: fill, fillOpacity: dim ? .3 : b.in_corridor || !byRoute ? 1 : .85, opacity: dim ? .4 : 1 };
}
function restyleBuses() {
  layers.bus.eachLayer(mk => { if (mk._bus) { mk.setStyle(busStyle(mk._bus)); if (state.selRoute?.bus?.reg === mk._bus.reg) mk.bringToFront(); } });
}
function drawBuses() {
  const d = state.live; if (!d) return;
  layers.bus.clearLayers();
  // Buses elsewhere first, so the corridor buses sit on top. Buses quiet for 15 minutes are not drawn.
  const order = d.buses.filter(b => b.fix >= state.liveNewest - LIVE_WINDOW_S).sort((a, b) => a.in_corridor - b.in_corridor);
  for (const b of order) {
    const mk = L.circleMarker([b.lat, b.lon], { ...busStyle(b), bubblingMouseEvents: false });
    mk._bus = b;
    mk.bindTooltip(() => { const t = el('div'); const h = el('div'); h.append(badge(b.route, 'span'), ' ', el('b', null, b.reg || b.id)); t.append(h);
      t.append(el('div', null, `${b.speed != null ? b.speed + ' km/h' : 'speed not known'}${busTowards(b) ? ' · to ' + busTowards(b) : ''}`), el('div', 'm', 'Click to show its route')); return t; },
      { direction: 'top', offset: [0, -6], className: 'routetip' });
    mk.on('click', () => showRoute(busRoute(b), { bus: b }));
    mk.addTo(layers.bus);
  }
  restyleBuses();
  mapLegend();
}

// ---------- live, by route ----------
// Every bus in the live feed is sorted into its route. A route's live stress uses the same formula as the heat maps
// (see the footer), over the last 15 minutes of fixes from all of that route's buses, wherever they are in the city;
// fixes near the route's end stops are left out (layovers), as the collector does.
const LIVE_WINDOW_S = 900, SW = { slowdown: .5, crawl: .3, late: .2 }, CRAWL_KMPH = 5, LATE_CAP_MIN = 30, MIN_N = 3, TERM_M = 150;
const NO_ROUTE = '—';
const median = a => { if (!a.length) return null; const s = a.slice().sort((x, y) => x - y), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
function stressOf(fixes, ff) {
  const f = fixes.filter(x => x.speed != null);
  const sp = f.map(x => x.speed), dl = f.map(x => x.delay).filter(v => v != null);
  const med = median(sp), crawl = sp.length ? sp.filter(v => v < CRAWL_KMPH).length / sp.length : null, dmed = median(dl);
  const parts = {};
  if (med != null && ff) parts.slowdown = Math.min(1, Math.max(0, 1 - med / ff));
  if (crawl != null) parts.crawl = crawl;
  if (dmed != null) parts.late = Math.min(1, Math.max(0, dmed) / LATE_CAP_MIN);
  const ws = Object.keys(parts).reduce((a, k) => a + SW[k], 0);
  return { n: sp.length, speed: med == null ? null : Math.round(med * 10) / 10, crawl: crawl == null ? null : Math.round(crawl * 100),
    delay: dmed == null ? null : Math.round(dmed * 10) / 10, enough: sp.length >= MIN_N,
    stress: ws ? Math.round(100 * Object.entries(parts).reduce((a, [k, v]) => a + SW[k] * v, 0) / ws) : null };
}
const metres = (a, b) => { const k = Math.cos(a[0] * Math.PI / 180); return Math.hypot((a[1] - b[1]) * 111320 * k, (a[0] - b[0]) * 110540); };

// Fixes seen in this tab, per bus, for the last 15 minutes.
const hist = new Map();
function remember(buses) {
  const newest = Math.max(0, ...buses.map(b => b.fix || 0));
  for (const b of buses) {
    if (!b.fix) continue;
    const k = b.reg || b.id, h = hist.get(k) || [];
    if (!h.length || b.fix > h[h.length - 1].t) h.push({ t: b.fix, code: b.route || NO_ROUTE, speed: b.speed, delay: b.delay_min, inC: b.in_corridor, at: [b.lat, b.lon] });
    hist.set(k, h);
  }
  for (const [k, h] of hist) { while (h.length && h[0].t < newest - LIVE_WINDOW_S) h.shift(); if (!h.length) hist.delete(k); }
  return newest;
}

// A route number's end stops (every variant), and its names: the busiest variant first.
const endsCache = new Map();
function routeEnds(code) {
  if (endsCache.has(code)) return endsCache.get(code);
  const pts = [];
  for (const sh of state.geo?.byCode.get(code) || []) for (const id of [sh.stops[0], sh.stops[sh.stops.length - 1]]) {
    const s = id && state.geo.stops[id]; if (s) pts.push([s[1], s[2]]);
  }
  if (state.geo) endsCache.set(code, pts);
  return pts;
}
const splitName = n => { const p = String(n || '').split(/\s+[–-]\s+/); return p.length >= 2 ? [p[0], p.slice(1).join(' – ')] : [n || null, null]; };
function routeInfo(code, bus) {
  const tpd = new Map();
  for (const sh of state.geo?.byCode.get(code) || []) if (sh.name) tpd.set(sh.name, (tpd.get(sh.name) || 0) + sh.tpd);
  for (const r of state.routes || []) if (r.code === code && r.name && !tpd.has(r.name)) tpd.set(r.name, r.trips || 0);
  if (!tpd.size && bus?.route_name) tpd.set(bus.route_name, 0);
  const names = [...tpd.entries()].sort((a, b) => b[1] - a[1]).map(e => e[0]);
  const [origin, terminal] = splitName(names[0]);
  return { names, origin, terminal, timetabled: names.length > 0 };
}
const busTowards = b => {
  const sh = b.shape && state.geo?.shapes.get(b.shape);
  return sh && sh.stops.length ? stopName(sh.stops[sh.stops.length - 1]) : b.towards || null;
};

function buildLiveRoutes() {
  const d = state.live; if (!d) return;
  const newest = state.liveNewest, ff = state.freeFlow || 17;
  const corrCodes = new Set((state.routes || []).map(r => r.code));
  const by = new Map();
  for (const b of d.buses) {
    if (!b.fix || b.fix < newest - LIVE_WINDOW_S) continue;   // quiet for 15 minutes: not running now
    const code = b.route || NO_ROUTE;
    if (!by.has(code)) by.set(code, { code, buses: [], inC: 0 });
    const g = by.get(code); g.buses.push(b); if (b.in_corridor) g.inC++;
  }
  const fixesBy = new Map();
  for (const h of hist.values()) for (const f of h) { if (!fixesBy.has(f.code)) fixesBy.set(f.code, []); fixesBy.get(f.code).push(f); }
  for (const g of by.values()) {
    const ends = g.code === NO_ROUTE ? [] : routeEnds(g.code);
    const fx = (fixesBy.get(g.code) || []).filter(f => !ends.some(e => metres(f.at, e) <= TERM_M));
    g.live = stressOf(fx, ff);
    g.liveCorr = stressOf(fx.filter(f => f.inC), ff);
    g.info = g.code === NO_ROUTE ? { names: [], origin: null, terminal: null, timetabled: false } : routeInfo(g.code, g.buses.find(b => b.route_name));
    g.corridor = g.inC > 0 || corrCodes.has(g.code);
    g.buses.sort((a, b) => b.in_corridor - a.in_corridor || String(a.reg).localeCompare(String(b.reg)));
  }
  const rank = g => g.live.stress == null ? -1 : g.live.stress;
  state.liveRoutes = [...by.values()].sort((a, b) => (a.code === NO_ROUTE) - (b.code === NO_ROUTE) || (b.live.enough - a.live.enough) || rank(b) - rank(a) || b.buses.length - a.buses.length);
  state.liveByCode = by;
}

// A stress figure with its red swatch; hatched when it rests on fewer than 3 readings.
function stressChip(s, opts = {}) {
  const w = el('span', 'sx');
  if (!s || s.stress == null) { w.append(el('span', 'm', opts.none || 'no speed yet')); return w; }
  const i = el('i'); i.style.background = colorOf('stress', s.stress, M.stress.edges); if (!s.enough) i.classList.add('thin');
  w.append(i, el('b', null, String(s.stress)));
  if (opts.parts) w.append(el('span', 'm', ` ${s.speed ?? '–'} km/h median · ${s.crawl ?? '–'}% crawling${s.delay != null ? ` · ${s.delay} min late` : ''} · ${s.n} reading${s.n === 1 ? '' : 's'}${s.enough ? '' : ', too few to rely on'}`));
  w.title = `Live stress ${s.stress}: from ${s.n} speed reading(s) over the last 15 minutes`;
  return w;
}
const routeLine = (g, cls = 'od') => {
  const s = el('span', cls);
  if (g.info.origin && g.info.terminal) s.append(titleCase(g.info.origin), el('span', 'arr', ' → '), titleCase(g.info.terminal));
  else s.append(g.code === NO_ROUTE ? 'No route in the feed' : g.info.origin ? titleCase(g.info.origin) : 'Duty code, not in the timetable');
  return s;
};
const inScope = g => state.scope === 'all' || g.corridor;

function renderLiveRoutes() {
  const list = (state.liveRoutes || []).filter(inScope);
  const tb = $('#side-table tbody'); tb.replaceChildren();
  for (const g of list) {
    const tr = el('tr'); tr.tabIndex = 0; tr.title = `Show route ${g.code} on the map`;
    if (state.selRoute?.code === g.code) tr.classList.add('on');
    const c0 = el('td', 'rt'); c0.dataset.l = 'Route'; c0.append(badge(g.code === NO_ROUTE ? null : g.code, 'span'), routeLine(g));
    const c1 = el('td', 'num', String(g.buses.length)); c1.dataset.l = 'Buses';
    if (g.inC) c1.append(el('small', null, `${g.inC} in corridor`));
    const c2 = el('td', 'num'); c2.dataset.l = 'Live stress'; c2.append(stressChip(g.live));
    tr.append(c0, c1, c2);
    if (g.code !== NO_ROUTE) {
      const go = () => showRoute({ code: g.code }, { fit: true });
      tr.onclick = go; tr.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } };
    }
    tb.append(tr);
  }
  if (!list.length) { const tr = el('tr'), td = el('td', null, state.live ? 'No bus on these routes right now.' : 'Waiting for the live feed…'); td.colSpan = 3; tr.append(td); tb.append(tr); }
  renderFleet();
}

function renderFleet() {
  const t = $('#fleet'); if (!t) return;
  [...t.tBodies].forEach(b => b.remove());
  const list = (state.liveRoutes || []).filter(inScope);
  for (const g of list) {
    const tb = el('tbody', 'grp'), h = el('tr', 'gh');
    const td = el('td'); td.colSpan = 8;
    const sum = el('span', 'gsum', `${g.buses.length} bus${g.buses.length === 1 ? '' : 'es'}${g.inC ? `, ${g.inC} in the corridor` : ''} · live stress `);
    sum.append(stressChip(g.live));
    td.append(badge(g.code === NO_ROUTE ? null : g.code, 'span'), routeLine(g), sum);
    h.append(td);
    if (g.code !== NO_ROUTE) {
      h.tabIndex = 0; h.title = `Show route ${g.code} on the map`;
      const go = () => { showRoute({ code: g.code }, { fit: true }); $('#live').scrollIntoView({ behavior: 'smooth', block: 'start' }); };
      h.onclick = go; h.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } };
    }
    tb.append(h);
    for (const b of g.buses) {
      const tr = el('tr', 'bus'); tr.tabIndex = 0; tr.title = `Find bus ${b.reg || b.id} on the map`;
      if (state.selRoute?.bus?.reg === b.reg) tr.classList.add('on');
      [['Bus ID', b.reg || b.id], ['Type', titleCase(b.service) || '–'], ['Depot', titleCase(b.depot) || '–'], ['km/h', b.speed ?? '–'],
       ['Late', b.delay_min != null ? b.delay_min + ' min' : '–'], ['Running towards', busTowards(b) || '–'],
       ['Where', b.in_corridor ? 'In the corridor' : 'Elsewhere in the city'], ['GPS fix', ago(b.fix)]]
        .forEach(([l, v], i) => { const c = el('td', i === 3 || i === 4 || i === 7 ? 'num' : i === 0 ? 'id' : null, String(v)); c.dataset.l = l; tr.append(c); });
      const go = () => { showRoute(busRoute(b), { bus: b }); map.setView([b.lat, b.lon], 16); $('#live').scrollIntoView({ behavior: 'smooth', block: 'start' }); };
      tr.onclick = go; tr.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } };
      tb.append(tr);
    }
    t.append(tb);
  }
  if (!list.length) { const tb = el('tbody'), tr = el('tr'), td = el('td', 'empty', state.live ? 'No bus on these routes right now.' : 'Waiting for the live feed…'); td.colSpan = 8; tr.append(td); tb.append(tr); t.append(tb); }
  const nb = list.reduce((a, g) => a + g.buses.length, 0);
  $('#fleet-note').textContent = `${nb} buses on ${list.filter(g => g.code !== NO_ROUTE).length} routes${state.scope === 'all' ? ' across Visakhapatnam' : ' that run through the corridor (timetabled, or with a bus in it now)'}, most stressed route first. ` +
    'The bus ID is the registration number the feed reports. Click a route to show it on the map, or a bus to find it.';
}

async function loadLive() {
  try {
    const d = await getJSON('/api/live');
    state.live = d;
    state.liveNewest = remember(d.buses);
    buildLiveRoutes();
    drawBuses();
    const inC = d.buses.filter(b => b.in_corridor && b.fix >= state.liveNewest - LIVE_WINDOW_S);
    $('#k-now').textContent = inC.length;
    $('#k-routes').textContent = new Set(inC.map(b => b.route).filter(Boolean)).size;
    renderLiveRoutes(); renderRoutes(); routeCard(); syncRouteOptions();
    const stalled = !SNAP && d.buses.length && nowSec() - state.liveNewest > 600
      ? ` The newest GPS fix is ${ago(state.liveNewest)}: the bus feed itself has stalled, so these positions are old.` : '';
    const n = (state.liveRoutes || []).filter(g => g.code !== NO_ROUTE).length;
    $('#side-note').textContent = `${n} routes with ${d.buses.length} buses running in Visakhapatnam; feed ${ago(d.feed_ts)}.${stalled} ` +
      'Live stress uses the last 15 minutes of readings from each route\'s buses; it firms up the longer this page is open. Click a route to show it.';
  } catch (e) { $('#side-note').textContent = 'Live feed unavailable: ' + e.message; }
}

async function loadRoads() {
  try {
    const d = await getJSON('/api/live/roads');
    layers.roads.clearLayers();
    const corr = [];
    for (const f of d.features) {
      const p = f.properties;
      if (state.corridorSegs.has(p.id)) corr.push(p);
      L.geoJSON(f, { pane: 'roadPane', style: { color: mapColor('speed', p.speed_kmph_now, M.speed.edges), weight: 4, opacity: .9 } })
        .bindTooltip(() => `${titleCase(p.from_stop)} → ${titleCase(p.to_stop)}: ${p.speed_kmph_now} km/h over the last hour (${p.buses_last_hour} buses); typical ${p.speed_kmph_typical ?? '–'} km/h`, { sticky: true })
        .addTo(layers.roads);
    }
    if (corr.length) {
      const tot = corr.reduce((a, p) => a + p.buses_last_hour, 0);
      const w = corr.reduce((a, p) => a + p.speed_kmph_now * p.buses_last_hour, 0) / (tot || 1);
      const k = $('#k-speed'); k.replaceChildren(w.toFixed(0), el('small', null, 'km/h'));
    }
  } catch (e) { /* roads layer is optional */ }
}

// The heat grid is always red, whatever the metric: darker = worse.
async function loadGrid() {
  if (!map.hasLayer(layers.grid)) { mapLegend(); return; }
  try {
    const b = map.getBounds();
    const route = !window.PAGES && state.selRoute?.code ? state.selRoute.code : null;
    const d = await getJSON('/api/heat/grid?' + params({ bbox: [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()].map(x => x.toFixed(5)).join(','), route }));
    state.gridRoute = route;
    layers.grid.clearLayers();
    const m = state.metric;
    const edges = edgesFor(m, d.cells.map(c => m === 'buses' ? c.buses : c[m]));
    state.gridEdges = edges;
    const red = v => RAMP.heat.light[binOf(m, v, edges)];
    for (const c of d.cells) {
      const v = m === 'buses' ? c.buses : c[m]; if (v == null) continue;
      L.rectangle(c.bounds, { pane: 'gridPane', weight: 0, fillColor: red(v), fillOpacity: .8 })
        .bindTooltip(() => `${fmt(m, v)} ${M[m].label.toLowerCase()}<br>mean speed ${c.speed} km/h · crawling ${c.crawl}% · ${c.fixes} fixes, ${c.buses} buses`, { sticky: true })
        .addTo(layers.grid);
    }
  } catch (e) { /* no data yet */ }
  mapLegend();
}


// ---------- bus routes: lines along the roads, with their stops ----------
// Route lines come from the timetable's shapes (GTFS shapes.txt), clipped to the city and stored as encoded polylines.
function decodeLine(s) {
  const out = []; let i = 0, lat = 0, lon = 0;
  while (i < s.length) {
    for (let k = 0; k < 2; k++) {
      let sh = 0, r = 0, b;
      do { b = s.charCodeAt(i++) - 63; r |= (b & 31) << sh; sh += 5; } while (b >= 32);
      const d = r & 1 ? ~(r >> 1) : r >> 1;
      if (k) lon += d; else lat += d;
    }
    out.push([lat / 1e5, lon / 1e5]);
  }
  return out;
}
async function loadGeo() {
  try {
    const g = await getJSON('/api/routes/geo');
    const shapes = new Map(), byCode = new Map();
    for (const [sid, s] of Object.entries(g.shapes)) {
      const [code, name] = g.routes[s.route_id] || [null, null];
      if (!code) continue;
      const stops = s.stops.filter(id => g.stops[id]);
      // A trip without a shape in the timetable is drawn stop to stop, dashed.
      const lines = s.line.length ? s.line.map(decodeLine) : [stops.map(id => [g.stops[id][1], g.stops[id][2]])];
      const sh = { sid, code, name, route_id: s.route_id, lines, exact: s.line.length > 0, stops, tpd: s.trips_per_day || 0, corridor: !!s.corridor };
      shapes.set(sid, sh);
      if (!byCode.has(code)) byCode.set(code, []);
      byCode.get(code).push(sh);
    }
    for (const l of byCode.values()) l.sort((a, b) => b.tpd - a.tpd);
    state.geo = { shapes, byCode, stops: g.stops };
    endsCache.clear();
    drawRoutes(); mapLegend();
  } catch (e) { /* route lines need setup_static.py (or the site data) */ }
}
const stopName = id => titleCase(state.geo.stops[id]?.[0] || id);

// Which route a live bus is on: its trip's own line when the timetable knows the trip, else every line of its route number.
const busRoute = b => ({ code: b.route, sid: b.shape && state.geo?.shapes.has(b.shape) ? b.shape : null });
const onSelRoute = b => b.route === state.selRoute.code;
function selShapes(r) {
  if (!state.geo || !r) return [];
  if (r.sid) return [state.geo.shapes.get(r.sid)];
  return state.geo.byCode.get(r.code) || [];
}

// Every corridor route on the road under the pointer: lines overlap where routes share a road, so list them all.
function routesNear(pt, px = 8) {
  const found = new Map();
  for (const sh of state.routeDrawn || []) {
    if (found.has(sh.code)) continue;
    hit: for (const line of sh.lines) {
      let a = map.latLngToContainerPoint(line[0]);
      for (let i = 1; i < line.length; i++) {
        const b = map.latLngToContainerPoint(line[i]);
        if (L.LineUtil.pointToSegmentDistance(pt, a, b) <= px) { found.set(sh.code, sh); break hit; }
        a = b;
      }
    }
  }
  return [...found.values()].sort((a, b) => (routeIndex.get(a.code) ?? 1e6) - (routeIndex.get(b.code) ?? 1e6));
}
const hoverTip = L.tooltip({ sticky: true, direction: 'top', offset: [0, -6], className: 'routetip' });
function routeTip(e) {
  const near = routesNear(e.containerPoint);
  if (!near.length) { map.closeTooltip(hoverTip); return; }
  const d = el('div');
  d.append(el('div', 'tt', near.length === 1 ? 'Route on this road' : `${near.length} routes on this road`));
  for (const sh of near.slice(0, 12)) { const r = el('div'); r.append(badge(sh.code, 'span'), ' ', sh.name || ''); d.append(r); }
  if (near.length > 12) d.append(el('div', null, `and ${near.length - 12} more`));
  hoverTip.setLatLng(e.latlng).setContent(d);
  if (!map.hasLayer(hoverTip)) hoverTip.addTo(map);
}

function drawRoutes() {
  if (!state.geo) return;
  layers.routes.clearLayers();
  const drawn = [...state.geo.shapes.values()].filter(s => s.corridor);
  // Busiest routes on top where lines share a road.
  drawn.sort((a, b) => (routeIndex.get(b.code) ?? 1e6) - (routeIndex.get(a.code) ?? 1e6));
  state.routeDrawn = drawn;
  const faded = selShapes(state.selRoute).length > 0;
  // All the white outlines go underneath every colour line, so one route's outline never covers another route.
  for (const sh of drawn) for (const line of sh.lines)
    L.polyline(line, { pane: 'haloPane', color: MAP_BG, weight: 7, opacity: faded ? .35 : .9, interactive: false, lineJoin: 'round' }).addTo(layers.routes);
  for (const sh of drawn) {
    const c = routeColor(sh.code);
    for (const line of sh.lines) {
      const pl = L.polyline(line, { pane: 'routePane', color: c, weight: 4, opacity: faded ? .3 : 1, dashArray: sh.exact ? null : '6 6',
        lineJoin: 'round', bubblingMouseEvents: false });
      pl.on('mousemove', routeTip).on('mouseout', () => map.closeTooltip(hoverTip));
      pl.on('click', e => { const near = routesNear(e.containerPoint); showRoute({ code: (near[0] || sh).code }); });
      pl.addTo(layers.routes);
    }
  }
  // Stops of these routes, once each, when zoomed in far enough to tell them apart.
  if (map.getZoom() < 14 || faded) return;
  const seen = new Map();
  for (const sh of drawn) for (const id of sh.stops) { if (!seen.has(id)) seen.set(id, new Set()); seen.get(id).add(sh.code); }
  for (const [id, codes] of seen) {
    const s = state.geo.stops[id];
    L.circleMarker([s[1], s[2]], { pane: 'routePane', radius: 4, weight: 2, color: MAP_INK, fillColor: MAP_BG, fillOpacity: 1, bubblingMouseEvents: false })
      .bindTooltip(() => { const d = el('div'); d.append(el('div', 'tt', stopName(id))); const r = el('div', 'rbs'); [...codes].forEach(c => r.append(badge(c, 'span'))); d.append(r); return d; }, { direction: 'top', offset: [0, -4], className: 'routetip' })
      .addTo(layers.routes);
  }
}

// One route shown on its own: its line(s) on top, every stop marked and named, other routes and buses faded.
function drawSelRoute() {
  layers.sel.clearLayers();
  const r = state.selRoute, list = selShapes(r);
  if (!list.length) return;
  const c = routeColor(r.code), labels = map.getZoom() >= 14;
  for (const sh of list) for (const line of sh.lines) {
    L.polyline(line, { pane: 'selHaloPane', color: MAP_BG, weight: 10, opacity: 1, interactive: false, lineJoin: 'round' }).addTo(layers.sel);
    L.polyline(line, { pane: 'selPane', color: c, weight: 6, opacity: 1, dashArray: sh.exact ? null : '8 6', lineJoin: 'round', interactive: false }).addTo(layers.sel);
  }
  const ends = new Set(list.flatMap(sh => [sh.stops[0], sh.stops[sh.stops.length - 1]]));
  const one = list.length === 1 ? list[0] : null, done = new Set();
  for (const sh of list) sh.stops.forEach((id, i) => {
    if (done.has(id)) return; done.add(id);
    const s = state.geo.stops[id], end = ends.has(id);
    const label = (one ? `${i + 1}. ` : '') + stopName(id);
    L.circleMarker([s[1], s[2]], { pane: 'selPane', radius: end ? 7 : 5.5, weight: end ? 3.5 : 3, color: end ? MAP_INK : c, fillColor: MAP_BG, fillOpacity: 1, bubblingMouseEvents: false })
      .bindTooltip(label, { permanent: labels, direction: 'right', offset: [8, 0], className: 'stoplab' + (end ? ' end' : '') })
      .addTo(layers.sel);
  });
}

// The route card, in this order: the route (number, origin, terminal), its buses running now, its live stress;
// then the bus IDs, what has been collected for it, and its stops.
function routeCard() {
  const box = $('#route-card'), r = state.selRoute;
  box.replaceChildren();
  if (!r) { box.hidden = true; return; }
  box.hidden = false;
  const list = selShapes(r);
  const g = state.liveByCode?.get(r.code) || { code: r.code, buses: [], inC: 0, live: null, liveCorr: null, info: routeInfo(r.code, r.bus) };
  const head = el('div', 'rc-head'), title = el('div', 'rc-title');
  title.append(badge(r.code, 'span'), el('b', null, `Route ${r.code}`));
  const zoom = el('button', 'clear', 'Zoom to route'); zoom.type = 'button'; zoom.onclick = () => fitRoute(selShapes(state.selRoute));
  const close = el('button', 'clear', 'Hide route'); close.type = 'button'; close.onclick = () => showRoute(null);
  const acts = el('div', 'rc-acts'); if (list.length) acts.append(zoom); acts.append(close);
  head.append(title, acts); box.append(head);

  const dl = el('dl', 'rc-grid');
  const row = (k, ...v) => { const dd = el('dd'); dd.append(...v); dl.append(el('dt', null, k), dd); };
  const od = el('span'); od.append(routeLine(g, 'od big'));
  if (g.info.names.length > 1) od.append(el('small', 'm', ` Also runs ${g.info.names.slice(1).map(n => { const [o, t] = splitName(n); return t ? `${titleCase(o)} → ${titleCase(t)}` : titleCase(o); }).join('; ')}.`));
  row('Route', od);
  const nb = el('span'); nb.append(el('b', 'big', String(g.buses.length)), ` running now${g.inC ? `, ${g.inC} in the corridor` : ''}`);
  row('Buses', nb);
  const sx = el('span', 'stk'); sx.append(stressChip(g.live, { parts: true, none: state.live ? 'no speed readings from its buses yet' : 'waiting for the live feed' }));
  if (g.liveCorr?.n) { const c = el('span', 'm'); c.append('In the corridor: ', stressChip(g.liveCorr)); sx.append(c); }
  row('Live stress', sx);
  box.append(dl);

  if (g.buses.length) {
    const ids = el('div', 'busids');
    for (const b of g.buses) {
      const k = el('button', 'busid' + (r.bus?.reg === b.reg ? ' me' : '') + (b.in_corridor ? ' inc' : ''), b.reg || b.id); k.type = 'button';
      k.title = `${b.speed != null ? b.speed + ' km/h' : 'speed not known'}${busTowards(b) ? ', to ' + busTowards(b) : ''}${b.in_corridor ? ', in the corridor' : ''} · GPS fix ${ago(b.fix)}`;
      k.onclick = e => { e.stopPropagation(); showRoute(busRoute(b), { bus: b }); map.setView([b.lat, b.lon], Math.max(map.getZoom(), 15)); };
      ids.append(k);
    }
    const p = el('div', 'rc-sec'); p.append(el('span', 'rc-n', 'Bus IDs (bold = in the corridor):'), ids); box.append(p);
  }
  if (r.bus) box.append(el('p', 'note', `Bus ${r.bus.reg || r.bus.id}: ${r.bus.speed != null ? r.bus.speed + ' km/h' : 'speed not known'}` +
    `${r.bus.delay_min != null ? `, ${r.bus.delay_min} min late` : ''}${busTowards(r.bus) ? `, running towards ${busTowards(r.bus)}` : ''}.` +
    (list.length === 1 ? ' Its line and stops are on the map, numbered in order.' : list.length ? ' The feed does not say which trip it is on, so every line of the route is shown.' : '')));
  const tot = state.routeTotals?.get(r.code);
  if (tot) {
    const p = el('p', 'note'); p.append(`Collected so far in the corridor: stress ${tot.stress != null ? Math.round(tot.stress) : '–'} from ${tot.fixes.toLocaleString()} fixes, median ${tot.speed ?? '–'} km/h. `);
    const a = el('a', null, 'Day by day ↓'); a.href = '#days-sec'; p.append(a); box.append(p);
  }
  if (!list.length) { box.append(el('p', 'note', `The timetable has no line for ${r.code}, so its route cannot be drawn.`)); return; }
  // One row of stops per variant (different end points or direction), busiest first; the reverse direction is not repeated.
  const shown = [], ol = el('details', 'rc-stops'); ol.append(el('summary', null, 'Stops'));
  for (const sh of list) {
    const key = sh.stops.join(' '), rev = sh.stops.slice().reverse().join(' ');
    if (shown.includes(key) || shown.includes(rev) || !sh.stops.length) continue;
    shown.push(key);
    const rw = el('p');
    rw.append(el('span', 'rc-n', `${sh.stops.length} stops${list.length > 1 ? `, ${sh.tpd} trips a day` : ''}:`), ' ', sh.stops.map(stopName).join(' → '));
    ol.append(rw);
  }
  if (state.stopsOpen) ol.open = true;
  ol.addEventListener('toggle', () => { state.stopsOpen = ol.open; });
  box.append(ol);
}

function fitRoute(list) {
  const pts = list.flatMap(sh => sh.lines.flat());
  if (pts.length) map.fitBounds(L.latLngBounds(pts), { padding: [30, 30], maxZoom: 16 });
}

// Choosing a route anywhere (a line, a bus, a table row, the Route filter) shows it on the map and makes every
// section below about that route; clearing it goes back to the whole corridor.
function showRoute(r, opts = {}) {
  state.selRoute = r && r.code && r.code !== NO_ROUTE ? { code: r.code, sid: r.sid || null, bus: opts.bus || null } : null;
  drawSelRoute(); drawRoutes(); restyleBuses(); routeCard(); mapLegend();
  if (opts.fit && state.selRoute) fitRoute(selShapes(state.selRoute));
  const code = state.selRoute?.code || null;
  renderLiveRoutes(); renderRoutes();
  if (code === state.analysisRoute) return;
  state.analysisRoute = code;
  if (code) state.sel = { group: 'route', key: code, label: code };
  else if (state.sel?.group === 'route') state.sel = null;
  syncRouteOptions();
  loadBoard(); loadDays(); if (map.hasLayer(layers.grid)) loadGrid();
}

// The Route filter: corridor routes first (busiest first), then other routes running now.
let routeOptKey = '';
function syncRouteOptions() {
  const sel = $('#f-route'); if (!sel) return;
  const corr = [], seen = new Set();
  for (const r of state.routes || []) if (!seen.has(r.code)) { seen.add(r.code); corr.push(r.code); }
  const other = (state.liveRoutes || []).map(g => g.code).filter(c => c !== NO_ROUTE && !seen.has(c)).sort();
  const want = state.selRoute?.code || 'all';
  if (want !== 'all' && !seen.has(want) && !other.includes(want)) other.push(want);
  const key = corr.join() + '|' + other.join();
  if (key !== routeOptKey) {
    routeOptKey = key;
    const label = c => { const i = routeInfo(c); return i.origin && i.terminal ? `${c} · ${titleCase(i.origin)} – ${titleCase(i.terminal)}` : c; };
    const g1 = document.createElement('optgroup'); g1.label = 'Through the corridor'; corr.forEach(c => g1.append(new Option(label(c), c)));
    const g2 = document.createElement('optgroup'); g2.label = 'Other routes running now'; other.forEach(c => g2.append(new Option(label(c), c)));
    sel.replaceChildren(new Option('All routes', 'all'), ...(corr.length ? [g1] : []), ...(other.length ? [g2] : []));
  }
  sel.value = want;
}
$('#f-route').addEventListener('change', e => showRoute(e.target.value === 'all' ? null : { code: e.target.value }, { fit: true }));
for (const box of document.querySelectorAll('.scope')) box.addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  state.scope = b.dataset.s;
  for (const x of document.querySelectorAll('.scope button')) x.setAttribute('aria-pressed', x.dataset.s === state.scope ? 'true' : 'false');
  renderLiveRoutes();
});

const toggle = (id, layer, after) => $(id).addEventListener('change', e => { e.target.checked ? layer.addTo(map) : layer.remove(); after && after(); });
toggle('#l-bus', layers.bus, mapLegend); toggle('#l-routes', layers.routes, mapLegend); toggle('#l-roads', layers.roads, mapLegend); toggle('#l-grid', layers.grid, loadGrid);
map.on('moveend', () => loadGrid());
map.on('zoomend', () => { drawRoutes(); drawSelRoute(); });
map.on('click', () => { if (state.selRoute) showRoute(null); });
document.addEventListener('keydown', e => { if (e.key === 'Escape' && state.selRoute) showRoute(null); });
$('#bus-colour').addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  for (const x of $('#bus-colour').children) x.setAttribute('aria-pressed', x === b ? 'true' : 'false');
  state.busColour = b.dataset.c; drawBuses();
});

// ---------- wiring ----------
function reloadData() { loadBoard(); loadDays(); loadGrid(); }
for (const id of ['#f-dates', '#f-days', '#f-h1', '#f-h2', '#f-dir', '#f-svc']) $(id).addEventListener('change', reloadData);
$('#f-metric').addEventListener('change', e => { state.metric = e.target.value; reloadData(); });
$('#group-tabs').addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  for (const x of $('#group-tabs').children) x.setAttribute('aria-pressed', x === b ? 'true' : 'false');
  state.group = b.dataset.g; state.showAll = false;
  $('#board-title').textContent = `Which ${{ route: 'routes', service: 'bus types', depot: 'depots', direction: 'directions' }[state.group]} are most stressed in the corridor, by hour`;
  loadBoard();
});
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { setTiles(); loadCorridor(); mapLegend(); loadLive(); loadRoads(); loadBaseline(); reloadData(); });

(async () => {
  mapLegend(); loadCorridor();
  await Promise.all([loadCoverage(), loadBaseline()]);
  loadGeo().then(loadLive); loadRoads(); reloadData(); loadRouteFixes(); checkUpstream();
  setInterval(loadLive, 30000);
  setInterval(checkUpstream, 30000);
  setInterval(loadRoads, 60000);
  setInterval(() => { loadCoverage(); reloadData(); loadBaseline(); loadRouteFixes(); }, 300000);
})();
}
