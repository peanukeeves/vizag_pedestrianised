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
const ago = ts => { const s = Math.max(0, Date.now() / 1000 - ts); return s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : `${(s / 3600).toFixed(1)} h ago`; };
const short = n => n >= 1e6 ? (n / 1e6).toFixed(1) + 'M' : n >= 1e4 ? (n / 1e3).toFixed(0) + 'k' : n >= 1e3 ? (n / 1e3).toFixed(1) + 'k' : String(n);
const titleCase = s => (s || '').toLowerCase().replace(/\b\w/g, c => c.toUpperCase());

async function getJSON(url) {
  const r = await fetch(url);
  const j = await r.json().catch(() => ({ error: `HTTP ${r.status}` }));
  if (!r.ok || j.error) throw new Error(j.error || `HTTP ${r.status}`);
  return j;
}

// ---------- colour (validated ramps; see README) ----------
const RAMP = {
  heat: { light: ['#f99c56', '#eb7532', '#d65016', '#b5360e', '#8e2915', '#681c12'],
          dark: ['#952f1b', '#bc3d17', '#dd571f', '#f37b3f', '#fda468', '#ffcb99'] },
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
const colorOf = (m, v, edges) => RAMP[M[m].ramp][isDark() ? 'dark' : 'light'][binOf(m, v, edges)];

function legend(box, m, edges, opts = {}) {
  box.replaceChildren();
  const ramp = RAMP[M[m].ramp][isDark() ? 'dark' : 'light'];
  box.append(el('span', null, opts.title || M[m].label + (M[m].ramp === 'heat' ? ', light to dark = more stressed:' : ':')));
  const u = M[m].unit, n = edges.length;
  ramp.forEach((c, ci) => {
    const i = M[m].ramp === 'heat' && !M[m].worseHigh ? n - ci : ci;
    const txt = i === 0 ? `under ${edges[0]}${u}` : i === n ? `${edges[n - 1]}${u} or more` : `${edges[i - 1]}–${edges[i]}${u}`;
    const sw = el('span', 'sw'); const sq = el('i', opts.dot ? 'dot' : null); sq.style.background = c; sw.append(sq, txt); box.append(sw);
  });
  if (opts.hatch !== false) { const sw = el('span', 'sw'); sw.append(el('i', 'hatch'), 'fewer than 3 fixes'); box.append(sw); }
  if (opts.extra) opts.extra.forEach(([cls, style, t]) => { const sw = el('span', 'sw'); const i = el('i', cls); Object.assign(i.style, style); sw.append(i, t); box.append(sw); });
}

// ---------- state & filters ----------
const state = { metric: 'stress', group: 'route', sel: null, coverage: null, corridorSegs: new Set(), showAll: false };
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
    lab.append(el('b', null, r.title), el('small', null, r.sub || ''));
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
               cells: r.cells, total: r.total, totSub: `${r.total.fixes}` };
    });
    rows = sortRows(rows, m);
    const all = rows.length;
    if (!state.showAll) rows = rows.slice(0, 25);
    const edges = edgesFor(m, rows.flatMap(r => Object.values(r.cells).map(c => m === 'buses' ? c.buses : c[m])));
    renderMatrix(box, rows, { metric: m, edges, rowHead: { route: 'Route', service: 'Bus type', bus: 'Bus', depot: 'Depot', direction: 'Heading towards' }[state.group],
      totHead: 'All day · fixes', selected: state.sel?.group === state.group ? state.sel.key : null,
      empty: 'No fixes in the corridor for these filters yet. Leave collector.py running; rows appear as buses pass through.',
      onRow: r => { state.sel = { group: state.group, key: r.key, label: r.title + (r.sub ? ' · ' + r.sub.split(' · ')[0] : '') }; loadBoard(); loadDays(); } });
    legend($('#board-legend'), m, edges);
    tableView($('#board-table'), rows, $('#group-tabs [aria-pressed=true]').textContent);
    $('#ff').textContent = `${d.free_flow} km/h, ${d.free_flow_basis}`;
    const note = $('#board-note'); note.replaceChildren(`${d.fixes.toLocaleString()} fixes in the corridor match these filters. Worst first, by ${M[m].label.toLowerCase()}. Click a row to see it day by day.`);
    if (all > 25) { const b = el('button', 'clear', state.showAll ? 'Show the top 25' : `Show all ${all}`); b.type = 'button'; b.style.marginLeft = '8px'; b.onclick = () => { state.showAll = !state.showAll; loadBoard(); }; note.append(b); }
    $('#csv-groups').href = '/api/export/groups.csv?' + params({ group: state.group });
  } catch (e) { box.replaceChildren(el('div', 'empty', 'Could not load: ' + e.message)); }
  box.style.opacity = 1;
}

// ---------- days ----------
async function loadDays() {
  const box = $('#days'); box.style.opacity = .5;
  const extra = state.sel ? { [SEL_PARAM[state.sel.group]]: state.sel.key } : {};
  $('#days-title').textContent = state.sel ? `Day by day: ${state.sel.label}` : 'Day by day, hour by hour: the whole corridor';
  $('#clear-sel').hidden = !state.sel;
  try {
    const d = await getJSON('/api/heat/days?' + params(extra));
    const m = state.metric;
    const rows = d.rows.map(r => {
      const dt = new Date(r.key + 'T00:00:00Z');
      return { key: r.key, title: `${WD[dt.getUTCDay()]} ${dt.getUTCDate()} ${MON[dt.getUTCMonth()]}`, sub: `${r.total.fixes} fixes, ${r.total.buses} buses`, cells: r.cells, total: r.total };
    });
    const edges = edgesFor(m, rows.flatMap(r => Object.values(r.cells).map(c => m === 'buses' ? c.buses : c[m])));
    renderMatrix(box, rows, { metric: m, edges, rowHead: 'Date (IST)', labelW: 180, empty: 'No days collected yet for these filters.' });
    legend($('#days-legend'), m, edges);
    $('#days-note').textContent = rows.length ? `${rows.length} day(s). Each row is one date; read across for the hours, down for the same hour on other days.` : '';
    $('#csv-days').href = '/api/export/days.csv?' + params(extra);
  } catch (e) { box.replaceChildren(el('div', 'empty', 'Could not load: ' + e.message)); }
  box.style.opacity = 1;
}
$('#clear-sel').onclick = () => { state.sel = null; loadBoard(); loadDays(); };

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
    legend($('#base-legend'), 'speed', edges, { title: 'Typical bus speed, darker = slower:', hatch: false });
    const ul = $('#routes'); ul.replaceChildren();
    for (const r of d.routes) { const li = el('li'); li.append(el('b', null, r.code), `${r.name} · ${r.trips} trips/day`); li.title = r.category; ul.append(li); }
    state.corridorSegs = new Set(d.segments.map(s => s.id));
  } catch (e) { $('#base').replaceChildren(el('div', 'empty', 'Could not load: ' + e.message)); }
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
      const running = Date.now() / 1000 - c.last_fix < 900;
      st.textContent = `${running ? 'Collecting' : 'Collector stopped?'}: last fix ${ago(c.last_fix)} · ${c.days} day(s) of data, ${istTime(c.first_fix)} to ${istTime(c.last_fix)} IST · ${c.buses} buses seen, ${c.corridor_fixes.toLocaleString()} fixes in the corridor`;
    }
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
  // OpenStreetMap tiles, greyed (or inverted in dark mode) by CSS so the data colours read.
  tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',
    { maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' }).addTo(map);
}
setTiles();
const layers = { corridor: L.layerGroup().addTo(map), roads: L.layerGroup().addTo(map), grid: L.layerGroup(), bus: L.layerGroup().addTo(map) };
map.createPane('gridPane').style.zIndex = 390;

async function loadCorridor() {
  try {
    const g = await getJSON('/api/corridor');
    layers.corridor.clearLayers();
    L.geoJSON(g, { style: { color: css('--ink'), weight: 22, opacity: .10, lineCap: 'round' }, interactive: false }).addTo(layers.corridor);
    L.geoJSON(g, { style: { color: css('--ink'), weight: 1.5, opacity: .7, dashArray: '4 4' }, interactive: false }).addTo(layers.corridor);
    if (g.axis) for (const k of ['from', 'to']) L.marker([g.axis[k][1], g.axis[k][0]], { icon: L.divIcon({ className: '', html: '', iconSize: [0, 0] }) })
      .bindTooltip(g.axis[k + '_name'], { permanent: true, direction: k === 'from' ? 'right' : 'left', offset: [k === 'from' ? 8 : -8, 0] }).addTo(layers.corridor);
  } catch (e) { /* corridor not set up yet */ }
}

function mapLegend() {
  legend($('#map-legend'), 'speed', M.speed.edges, { title: 'Bus speed (dots, roads):', hatch: false, dot: true,
    extra: [['dot', { background: 'transparent', border: `2px solid ${css('--ink')}` }, 'ring: in the corridor'], ['dot', { background: css('--axis') }, 'no speed yet']] });
}

function popupFor(b) {
  const d = el('div');
  d.append(el('b', null, `${b.route}${b.route_name ? ' · ' + b.route_name : ''}`), el('br'),
    `${titleCase(b.service)} · ${b.reg} · ${titleCase(b.depot)} depot`, el('br'),
    `Speed ${b.speed != null ? b.speed + ' km/h' : 'not known yet'} · ${b.delay_min != null ? b.delay_min + ' min late' : 'delay not known'}`, el('br'),
    `GPS fix ${ago(b.fix)}${b.in_corridor ? ' · in the corridor' + (b.towards ? ', heading to ' + b.towards : '') : ''}`);
  return d;
}

async function loadLive() {
  try {
    const d = await getJSON('/api/live');
    layers.bus.clearLayers();
    const ink = css('--ink'), bg = css('--bg'), axis = css('--axis');
    for (const b of d.buses) {
      const mk = L.circleMarker([b.lat, b.lon], { radius: b.in_corridor ? 8 : 5, weight: 2, color: b.in_corridor ? ink : bg,
        fillColor: b.speed != null ? colorOf('speed', b.speed, M.speed.edges) : axis, fillOpacity: 1 });
      mk.bindPopup(() => popupFor(b)); mk.addTo(layers.bus);
    }
    const inC = d.buses.filter(b => b.in_corridor).sort((a, b) => (a.speed ?? 1e9) - (b.speed ?? 1e9));
    $('#k-now').textContent = inC.length;
    const tb = $('#side-table tbody'); tb.replaceChildren();
    for (const b of inC) {
      const tr = el('tr'); tr.title = b.route_name || '';
      [['Route', b.route], ['Type', titleCase(b.service)], ['km/h', b.speed ?? '–'], ['Late', b.delay_min != null ? b.delay_min + ' min' : '–'], ['Heading', b.towards || '–']]
        .forEach(([l, v], i) => { const td = el('td', i === 2 || i === 3 ? 'num' : null, String(v)); td.dataset.l = l; tr.append(td); });
      tr.onclick = () => map.setView([b.lat, b.lon], 17);
      tb.append(tr);
    }
    if (!inC.length) { const tr = el('tr'), td = el('td', null, 'No bus in the corridor right now.'); td.colSpan = 5; tr.append(td); tb.append(tr); }
    $('#side-note').textContent = `${d.buses.length} buses in Visakhapatnam; feed ${ago(d.feed_ts)}. Speeds are distance between GPS fixes over time, stops included. Click a row to find the bus.`;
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
      L.geoJSON(f, { style: { color: colorOf('speed', p.speed_kmph_now, M.speed.edges), weight: 4, opacity: .9 } })
        .bindTooltip(() => `${titleCase(p.from_stop)} → ${titleCase(p.to_stop)}: ${p.speed_kmph_now} km/h over the last hour (${p.buses_last_hour} buses); typical ${p.speed_kmph_typical ?? '–'} km/h`, { sticky: true })
        .addTo(layers.roads);
    }
    if (corr.length) {
      const tot = corr.reduce((a, p) => a + p.buses_last_hour, 0);
      const w = corr.reduce((a, p) => a + p.speed_kmph_now * p.buses_last_hour, 0) / (tot || 1);
      $('#k-speed').textContent = `${w.toFixed(0)} km/h`;
    }
  } catch (e) { /* roads layer is optional */ }
}

async function loadGrid() {
  if (!map.hasLayer(layers.grid)) return;
  try {
    const b = map.getBounds();
    const d = await getJSON('/api/heat/grid?' + params({ bbox: [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()].map(x => x.toFixed(5)).join(',') }));
    layers.grid.clearLayers();
    const m = state.metric;
    const edges = edgesFor(m, d.cells.map(c => m === 'buses' ? c.buses : c[m]));
    for (const c of d.cells) {
      const v = m === 'buses' ? c.buses : c[m]; if (v == null) continue;
      L.rectangle(c.bounds, { pane: 'gridPane', weight: 0, fillColor: colorOf(m, v, edges), fillOpacity: .78 })
        .bindTooltip(() => `${fmt(m, v)} ${M[m].label.toLowerCase()}<br>mean speed ${c.speed} km/h · crawling ${c.crawl}% · ${c.fixes} fixes, ${c.buses} buses`, { sticky: true })
        .addTo(layers.grid);
    }
  } catch (e) { /* no data yet */ }
}

const toggle = (id, layer, after) => $(id).addEventListener('change', e => { e.target.checked ? layer.addTo(map) : layer.remove(); after && after(); });
toggle('#l-bus', layers.bus); toggle('#l-roads', layers.roads); toggle('#l-grid', layers.grid, loadGrid);
map.on('moveend', () => loadGrid());

// ---------- wiring ----------
function reloadData() { loadBoard(); loadDays(); loadGrid(); }
for (const id of ['#f-dates', '#f-days', '#f-h1', '#f-h2', '#f-dir', '#f-svc']) $(id).addEventListener('change', reloadData);
$('#f-metric').addEventListener('change', e => { state.metric = e.target.value; reloadData(); });
$('#group-tabs').addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  for (const x of $('#group-tabs').children) x.setAttribute('aria-pressed', x === b ? 'true' : 'false');
  state.group = b.dataset.g; state.showAll = false; $('#board-title').textContent = 'Which buses are most stressed in the corridor, by hour';
  loadBoard();
});
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { setTiles(); loadCorridor(); mapLegend(); loadLive(); loadRoads(); loadBaseline(); reloadData(); });

(async () => {
  mapLegend(); loadCorridor();
  await Promise.all([loadCoverage(), loadBaseline()]);
  loadLive(); loadRoads(); reloadData();
  setInterval(loadLive, 30000);
  setInterval(loadRoads, 60000);
  setInterval(() => { loadCoverage(); reloadData(); loadBaseline(); }, 300000);
})();
}
