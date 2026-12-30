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
// Title-case names the feeds give in capitals (CITY ORDINARY); names already in mixed case (RTC Complex VSP) stay as they are.
const titleCase = s => !s ? '' : s !== s.toUpperCase() ? s : s.toLowerCase().replace(/\b\w/g, c => c.toUpperCase());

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
  buses: { label: 'Bus trips seen', unit: '', dp: 0, ramp: 'count' },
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

// ---------- the routes covered, in colour sections ----------
// Only the routes Google Maps lists at the Old Head Post Office stop, and the others that call at Jagadamba or R.K. Beach, are shown, by their timetable route ids
// (kept in step with vizbus/routenames.py by tests/test_site.py). Anything else the data holds is ignored, and so is
// any line that neither starts nor ends at Old Head Post Office nor calls at Jagadamba or R.K. Beach.
const ROUTE_IDS = {"ao12-old-head-post-office-pendurthi": "5", "ao11-old-head-post-office-srama-shakti-nagar": "5S", "ao41-old-head-post-office-vuda-colony": "5V", "ao31-dabbanda-old-head-post-office": "6D", "km02-amaravathi-colony-old-head-post-office": "25E", "pp20-old-head-post-office-pothinamallayyapalem": "25P", "pp04-old-head-post-office-pothinamallayyapalem": "25P", "ch03-madhavadhara-vuda-colony-old-head-post-office": "48A", "a011-old-head-post-office-ravindranagar": "52D", "a024-old-head-post-office-sagarnagar": "52V/G", "h012-gollala-endada-old-head-post-office": "52V/G", "ao21-old-head-post-office-simhachalam": "60", "ds41-old-head-post-office-simhachalam-depot": "60", "a232-arilova-colony-old-head-post-office": "60C", "a221-arilova-colony-old-head-post-office": "60C", "ao22-old-head-post-office-simhachalam-hill": "60H", "gc21-old-head-post-office-venkojipalem": "APSRTC", "gc21-old-head-post-office-rtc-complex-vsp": "APSRTC", "ch01-old-head-post-office-waltair-depot": "Apsrtc", "or92-old-gajuwaka-r-k-beach": "99", "f017-r-k-beach-simhachalam-hill": "28H", "f091-r-k-beach-simhachalam": "28", "g035-kottavalasa-r-k-beach": "68K", "kg01-kailasagiri-railway-station-vsp": "10K", "mk05-boravanipalem-r-k-beach": "25M", "a024-gollala-endada-town-kotharoad": "A024", "pp18-pothinamallayyapalem-r-k-beach": "PP18", "gh04-r-k-beach-vudacol-ph2": "GH04", "kv03-pendurthi-r-k-beach": "28A", "ng02-town-koth-raod-vambay-colony": "25D/V", "bk03-amaravathi-colony-town-koth-raod": "BK03", "mk03-anandapuram-r-k-beach": "MK03", "jn02-r-k-beach-tungalam": "1T", "f016-r-k-beach-sabbavaram": "28P", "a091-collector-office-devarapalle": "A091", "f017-gulivindada-r-k-beach": "28A/D", "k092-devarapalle-r-k-beach": "K092", "a022-hill-no-2-r-k-beach": "A022", "a091-k-kotapadu-vsp-waltair-depot": "A091", "jn08-gangavaram-colony-r-k-beach": "JN08", "ng01-town-koth-raod-ysr-nagar": "NG01", "sk31-devarapalle-r-k-beach": "SK31", "a091-collector-office-k-kotapadu-vsp": "A091", "a091-devarapalle-waltair-depot": "A091", "gh13-appikonda-part-r-k-beach": "63C", "p031-vyachalam-waltair-depot": "P031", "jn15-old-gajuwaka-r-k-beach": "99", "a022-maddilapalem-r-k-beach": "A022", "gv99-kailasagiri-rtc-complex-vsp": "10K", "mk03-boravanipalem-collector-office": "25M", "mk03-anandapuram-collector-office": "MK03", "mk04-r-k-beach-vambay-colony": "MK04", "or92-r-k-beach-vangali": "66V", "p031-mvp-rythu-bajar-oldbusstand-vsp": "P031", "p041-ramayogi-agraharam-waltair-depot": "P041", "pp18-old-head-post-office-shambuvanipalem": "PP18", "sk31-r-k-beach-simhachalam-depot": "SK31", "zh11-simhachalam-zp-by-coffice": "28Z/H", "v027-gavaravaram-waltair-depot": "V027", "g035-r-k-beach-waltair-depot": "G035"};
// The first five sections: the way each route leaves Old Head Post Office. One hue per section (validated for colour-blind and normal
// vision, every pair, against the light map; reds are kept for stress); its routes are shades of that hue.
const SECTIONS = [
  { id: 'w', name: 'West, via NAD X Road to Pendurthi', color: '#295ab5', routes: [['5', '#083991'], ['5S', '#295ab5'], ['5V', '#4375d3']] },
  { id: 'nw', name: 'North-west, to Simhachalam, Dabbanda and Madhavadhara', color: '#3b9d61', routes: [['60', '#015d2d'], ['60H', '#08743a'], ['6D', '#24884b'], ['48A', '#3b9a5c']] },
  { id: 'n', name: 'North, via RTC Complex', color: '#98277d', routes: [['52D', '#70045a'], ['60C', '#98277d'], ['APSRTC', '#b64598']] },
  { id: 'fn', name: 'Far north, via Zoo Park to Madhurawada', color: '#776402', routes: [['25E', '#5d4e00'], ['25P', '#897621']] },
  { id: 'e', name: 'East, via Jagadamba and Maddilapalem', color: '#9d73bc', routes: [['52V/G', '#855ba2'], ['Apsrtc', '#b085d0']] },
  // the routes that call at Jagadamba or R.K. Beach but not at Old Head Post Office, by where they go from there
  { id: 'jw', name: 'Via Jagadamba, west to Simhachalam, Pendurthi and beyond', color: '#0d7f8c', routes: [['28', '#09565f'], ['28H', '#0a5d67'], ['68K', '#0a646e'], ['28A', '#0b6b76'], ['28P', '#0c717d'], ['28A/D', '#0c7885'], ['28Z/H', '#0d7f8c'], ['A091', '#0e8693'], ['K092', '#0e8d9b'], ['SK31', '#0f93a2'], ['P031', '#109aaa'], ['P041', '#10a1b1'], ['V027', '#11a8b9']] },
  { id: 'js', name: 'Via Jagadamba, south-west to Gajuwaka', color: '#8a5a2f', routes: [['99', '#5e3d20'], ['1T', '#704926'], ['GH04', '#81542c'], ['JN08', '#936032'], ['63C', '#a46b38'], ['66V', '#b6773e']] },
  { id: 'jn', name: 'Via Jagadamba or RK Beach, north and Kailasagiri', color: '#5b6676', routes: [['10K', '#3e4550'], ['25M', '#444d59'], ['25D/V', '#4b5461'], ['A024', '#515b69'], ['PP18', '#586272'], ['BK03', '#5e6a7a'], ['MK03', '#657183'], ['MK04', '#6b788b'], ['NG01', '#728093'], ['A022', '#7b8799'], ['G035', '#8490a2']] },
];
for (const sec of SECTIONS) sec.codes = sec.routes.map(r => r[0]);
const ROUTES = SECTIONS.flatMap(sec => sec.codes);
const SECTION_OF = new Map(SECTIONS.flatMap(sec => sec.codes.map(c => [c, sec])));
const ROUTE_COLOUR = new Map(SECTIONS.flatMap(sec => sec.routes));
const routeIndex = new Map(ROUTES.map((c, i) => [c, i]));
const OHPO_RE = /old head post office/i, OUR_STOPS = ['240929', '12361'];     // Jagadamba, R.K. Beach
// The areas around a stop (kept in step with config.AREAS in vizbus/config.py by tests/test_site.py).
const AREAS = {
  jagadamba: { name: 'Jagadamba', at: [17.71086, 83.30208], m: 500 },
  rkbeach: { name: 'R.K. Beach', at: [17.71128, 83.31771], m: 650 },
};
// Pandurangaswamy Temple Road, from Beach Road inland to its other end. No bus runs along it.
const TEMPLE_ROAD = [[17.71397, 83.32245], [17.71425, 83.32231], [17.71482, 83.32201], [17.71553, 83.32166], [17.71572, 83.32157], [17.71622, 83.32129], [17.71658, 83.32106], [17.71681, 83.32093], [17.71695, 83.32079], [17.71709, 83.32061], [17.71713, 83.32047], [17.71727, 83.32006], [17.71745, 83.31965], [17.71754, 83.31937], [17.71773, 83.3191], [17.71782, 83.31882], [17.718, 83.31846], [17.71807, 83.31841]];
// The stops a line must have to be shown.
const servesUs = (ids, stops) => OUR_STOPS.some(s => ids.includes(s)) || [ids[0], ids[ids.length - 1]].some(id => OHPO_RE.test(stops[id]?.[0] || ''));
// Where the collected tables look: the corridor (null), or the circle around a stop.
const area = () => AREAS[$('#f-area')?.value] || null;
const areaName = () => area() ? `within ${area().m} m of the ${area().name} stop` : 'in the corridor';
// The public number of a route row the data gives (older published data still uses CH01 and GC21), or null.
const publicCode = (routeId, code) => ROUTE_IDS[routeId] || null;
const routeColor = code => ROUTE_COLOUR.get(code) || null;
const lum = hex => { const v = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255).map(x => x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4); return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
const badgeInk = hex => (1.05 / (lum(hex) + 0.05) >= 4.5 ? '#ffffff' : '#131b26');
function badge(code, tag = 'b') {
  const b = el(tag, 'rb' + (code ? '' : ' none'), code || 'no route');
  const c = routeColor(code);
  if (c) { b.style.background = c; b.style.color = badgeInk(c); }
  return b;
}

// Every figure resting on fewer than 3 readings says so in words; heat cells, too small for words, are hatched.
const THIN = 'fewer than 3 readings';
const thinNote = () => el('small', 'few', THIN);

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
  if (opts.hatch !== false) { const sw = el('span', 'sw'); sw.append(el('i', 'hatch'), THIN); box.append(sw); }
  if (opts.extra) opts.extra.forEach(([cls, style, t]) => { const sw = el('span', 'sw'); const i = el('i', cls); Object.assign(i.style, style); sw.append(i, t); box.append(sw); });
}

// ---------- state & filters ----------
const state = { metric: 'stress', group: 'route', sel: null, coverage: null, showAll: false, freeFlow: null, routeColour: 'route', hiddenSecs: new Set() };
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
  if (area()) p.set('area', $('#f-area').value);
  if (+$('#f-h1').value > 0) p.set('hour_from', $('#f-h1').value);
  if (+$('#f-h2').value < 23) p.set('hour_to', $('#f-h2').value);
  if ($('#f-dir').value !== 'all') p.set('direction', $('#f-dir').value);
  for (const [k, v] of Object.entries(extra)) if (v != null) p.set(k, v);
  return p;
}
const SEL_PARAM = { route: 'route', direction: 'direction' };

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
  const rows = [['Stress', s.stress, ''], ['Median speed', s.speed, ' km/h'], ['Crawling', s.crawl, '%'], ['Median delay', s.delay, ' min'], ['Fixes', s.fixes, ''], ['Bus trips', s.buses, '']];
  for (const [k, val, u] of rows) { if (val === undefined) continue; const r = el('div', 'r'); r.append(el('span', 'm', k), el('span', null, val == null ? '–' : val + u)); out.push(r); }
  if (s.enough === false) out.push(el('div', 'm', `Based on ${THIN}: do not rely on it`));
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
    if (r.total?.enough === false) t.append(thinNote());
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
  [firstHead, 'Stress', 'Median km/h', 'Crawling %', 'Median delay min', 'Fixes', 'Bus trips', 'Most stressed hour'].forEach((h, i) => tr.append(el('th', i ? 'num' : null, h)));
  th.append(tr); tbl.append(th);
  const tb = el('tbody');
  for (const r of rows) {
    const s = r.total, worst = Object.entries(r.cells).filter(([, c]) => c.enough && c.stress != null).sort((a, b) => b[1].stress - a[1].stress)[0];
    const row = el('tr');
    [r.title + (r.sub ? ' · ' + r.sub : ''), s.stress, s.speed, s.crawl, s.delay, s.fixes, s.buses, worst ? `${pad(worst[0])}:00 (${worst[1].stress})` : '–']
      .forEach((v, i) => row.append(el('td', i ? 'num' : null, v == null ? '–' : String(v))));
    if (s.enough === false) row.cells[1].append(thinNote());
    tb.append(row);
  }
  tbl.append(tb);
}

// ---------- board: which routes (or directions) are most stressed ----------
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
    if (state.group === 'route') rows = rows.filter(r => ROUTES.includes(r.key));
    rows = sortRows(rows, m);
    const all = rows.length;
    if (!state.showAll) {
      // The chosen route always stays on the board, even when it is not among the 25 most stressed.
      const keep = state.sel?.group === state.group ? rows.find(r => r.key === state.sel.key) : null;
      rows = rows.slice(0, 25);
      if (keep && !rows.includes(keep)) rows.push(keep);
    }
    const edges = edgesFor(m, rows.flatMap(r => Object.values(r.cells).map(c => m === 'buses' ? c.buses : c[m])));
    renderMatrix(box, rows, { metric: m, edges, rowHead: { route: 'Route', direction: 'Heading towards' }[state.group],
      totHead: 'All day · fixes', selected: state.sel?.group === state.group ? state.sel.key : null,
      empty: 'No fixes ' + areaName() + ' for these filters yet. Leave collector.py running; rows appear as the routes\' buses pass through.',
      onRow: r => {
        if (state.group === 'route') { if (r.key) showRoute({ code: r.key }, { fit: true }); return; }
        state.sel = { group: state.group, key: r.key, label: r.title + (r.sub ? ' · ' + r.sub.split(' · ')[0] : '') }; loadBoard(); loadDays();
      } });
    legend($('#board-legend'), m, edges);
    tableView($('#board-table'), rows, $('#group-tabs [aria-pressed=true]').textContent);
    $('#ff').textContent = `${d.free_flow} km/h, ${d.free_flow_basis}`;
    const note = $('#board-note'); note.replaceChildren(`${d.fixes.toLocaleString()} fixes ${areaName()} match these filters. Worst first, by ${M[m].label.toLowerCase()}. ` +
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
  $('#days-title').textContent = state.sel ? `Day by day: ${state.sel.group === 'route' ? 'route ' : ''}${state.sel.label}` : `Day by day, hour by hour: ${area() ? area().name : 'the whole corridor'}`;
  $('#clear-sel').hidden = !state.sel;
  try {
    const d = await getJSON('/api/heat/days?' + params(extra));
    const m = state.metric;
    const rows = d.rows.map(r => {
      const dt = new Date(r.key + 'T00:00:00Z');
      return { key: r.key, title: `${WD[dt.getUTCDay()]} ${dt.getUTCDate()} ${MON[dt.getUTCMonth()]}`, sub: `${r.total.fixes} fixes, ${r.total.buses} bus trips`, cells: r.cells, total: r.total };
    });
    const edges = edgesFor(m, rows.flatMap(r => Object.values(r.cells).map(c => m === 'buses' ? c.buses : c[m])));
    renderMatrix(box, rows, { metric: m, edges, rowHead: 'Date (IST)', labelW: 180,
      empty: state.sel?.group === 'route' ? `No fixes from route ${state.sel.key} ${areaName()} collected yet.${area() ? '' : ' Try another Area at the top.'}` : 'No days collected yet for these filters.' });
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
    // Older published data names the unnumbered routes CH01 and GC21, and lists other routes too.
    const alias = { CH01: 'Apsrtc', GC21: 'APSRTC' };
    state.routes = d.routes.map(r => ({ ...r, code: alias[r.code] || r.code }))
      .filter(r => ROUTES.includes(r.code));
    renderRoutes(); syncRouteOptions();
  } catch (e) { $('#base').replaceChildren(el('div', 'empty', 'Could not load: ' + e.message)); }
}

// ---------- routes table ----------
async function loadRouteFixes() {
  try {
    const d = await getJSON('/api/heat/groups?group=route' + (area() ? '&area=' + $('#f-area').value : ''));
    state.routeFixes = new Map(d.rows.map(r => [r.key, r.total.fixes]));
    state.routeTotals = new Map(d.rows.map(r => [r.key, r.total]));
    if (d.free_flow && !area()) { state.freeFlow = d.free_flow; buildLiveRoutes(); renderLiveRoutes(); }   // live stress keeps the corridor's yardstick
    routeCard();
    $('#col-stress').textContent = area() ? `Stress at ${area().name}, collected` : 'Stress in the corridor, collected';
    $('#col-n').textContent = area() ? `Readings at ${area().name}` : 'Readings in the corridor';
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
  const rows = [...groups.values()];
  let lastSec = null;
  for (const g of SECTIONS.flatMap(sec => rows.filter(r => SECTION_OF.get(r.code) === sec).sort((a, b) => b.trips - a.trips))) {
    const sec = SECTION_OF.get(g.code);
    if (sec !== lastSec) { lastSec = sec; tb.append(sectionRow(sec, 9)); }
    const tr = el('tr', 'insec'); tr.tabIndex = 0; tr.title = `Show route ${g.code} on the map`; tr.style.setProperty('--sec', sec.color);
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
    tr.append(ls, cs, el('td', 'num', String(g.trips)), el('td', 'cat', lineKinds(g.code) || '–'), el('td', 'num', fx.has(g.code) ? fx.get(g.code).toLocaleString() : '–'));
    tb.append(tr);
  }
  if (!rows.length) { const tr = el('tr'), td = el('td', 'empty', 'Run setup_static.py to load the timetable.'); td.colSpan = 9; tr.append(td); tb.append(tr); }
  $('#routes-note').textContent = `${rows.length} routes: the 14 listed at the Old Head Post Office stop, and every other route that calls at Jagadamba or R.K. Beach, in colour sections by where they go, busiest first within each, with their APSRTC timetable end points; a route with more than one pair of end points lists each. ` +
    'Live stress is from the last 15 minutes of each route\'s buses across the city; the collected stress is from every fix ' + areaName() + ' so far (change it with Area at the top). ' +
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
// The speed box: the Jagadamba area's median speed on the latest day with 3 or more readings there, always dated.
async function loadJagSpeed() {
  try {
    const d = await getJSON('/api/heat/days?area=jagadamba');
    const row = d.rows.filter(r => r.total.enough && r.total.speed != null).sort((a, b) => a.key < b.key ? -1 : 1).at(-1);
    if (!row) return;
    const t = new Date(row.key + 'T00:00:00Z'), today = new Date(nowSec() * 1000 + 19800000).toISOString().slice(0, 10) === row.key;
    $('#k-speed').replaceChildren(row.total.speed.toFixed(0), el('small', null, 'km/h'));
    $('#k-speed-lab').textContent = `Average speed around Jagadamba, ${today ? 'today so far' : `${WD[t.getUTCDay()]} ${t.getUTCDate()} ${MON[t.getUTCMonth()]} (latest)`}`;
    $('#k-speed').closest('.kpi').title = `Median of ${row.total.fixes} bus speed readings within ${AREAS.jagadamba.m} m of the Jagadamba stop that day, parked buses left out`;
  } catch (e) { /* no collected data yet */ }
}
// The source can go on reporting buses elsewhere but none in one of our areas (the whole city centre, from 28 Dec 2026):
// say which area has gone quiet and since when. It clears itself on the first day with readings there.
async function checkQuietAreas() {
  const box = $('#quiet'), now = state.coverage?.dates?.at(-1);
  if (!box || !now) return;
  try {
    const last = await Promise.all([null, ...Object.keys(AREAS)].map(async a => {
      const d = await getJSON('/api/heat/days' + (a ? `?area=${a}` : ''));
      return [a ? AREAS[a].name : 'the Poorna Market – Old Post Office corridor', d.rows.map(r => r.key).sort().at(-1)];
    }));
    const quiet = last.filter(([, day]) => day && Date.parse(now) - Date.parse(day) >= 2 * 86400000);
    box.hidden = !quiet.length;
    if (!quiet.length) return;
    const say = day => { const t = new Date(day + 'T00:00:00Z'); return `${WD[t.getUTCDay()]} ${t.getUTCDate()} ${MON[t.getUTCMonth()]}`; };
    box.textContent = `The source feed has shown no buses on these routes ${[...new Set(quiet.map(q => q[1]))].map(day => `since ${say(day)} in: ${quiet.filter(q => q[1] === day).map(q => q[0]).join('; ')}`).join('. And ')}. ` +
      'Buses elsewhere are still reported. The figures for these places stop there, and their live figures are blank.';
  } catch (e) { /* no collected data yet */ }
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
    if (c.parking) Object.assign(PARK, c.parking);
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
      st.textContent = `${state}: last fix ${ago(c.last_fix)} · ${c.days} day(s) of data, ${istTime(c.first_fix)} to ${istTime(c.last_fix)} IST · ${c.buses} bus trips seen on these routes, ${c.corridor_fixes.toLocaleString()} fixes in the corridor`;
    }
    renderStalls(c.stalls || []);
    const sel = $('#f-dates'), cur = sel.value;
    sel.replaceChildren(new Option('All collected', 'all'), new Option('Last 7 days', 'last7'));
    for (const d of (c.dates || []).slice().reverse()) { const dt = new Date(d + 'T00:00:00Z'); sel.append(new Option(`${WD[dt.getUTCDay()]} ${dt.getUTCDate()} ${MON[dt.getUTCMonth()]}`, d)); }
    sel.value = [...sel.options].some(o => o.value === cur) ? cur : 'all';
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
// Drawing order, bottom to top: boundaries, heat grid, corridor, road speeds, route lines, the chosen route.
for (const [name, z] of [['seatPane', 386], ['wardPane', 387], ['limitPane', 388], ['gridPane', 390], ['corPane', 391], ['roadPane', 392], ['haloPane', 394], ['routePane', 395], ['selHaloPane', 397], ['selPane', 398]]) map.createPane(name).style.zIndex = z;
const layers = { corridor: L.layerGroup().addTo(map), roads: L.layerGroup(), grid: L.layerGroup(), routes: L.layerGroup().addTo(map),
  sel: L.layerGroup().addTo(map),
  limit: L.layerGroup(), wards: L.layerGroup(), seats: L.layerGroup() };

const MAP_INK = '#131b26', MAP_BG = '#ffffff', MAP_AXIS = '#9aa1ab';

async function loadCorridor() {
  try {
    const g = await getJSON('/api/corridor');
    layers.corridor.clearLayers();
    for (const a of Object.values(AREAS)) {
      L.circle(a.at, { pane: 'corPane', radius: a.m, color: MAP_INK, weight: 1.5, opacity: .7, dashArray: '4 4', fillColor: MAP_INK, fillOpacity: .06, interactive: false }).addTo(layers.corridor);
      L.marker(a.at, { opacity: 0, interactive: false }).bindTooltip(a.name, { permanent: true, direction: 'right', offset: [8, 0] }).addTo(layers.corridor);
    }
    L.polyline(TEMPLE_ROAD, { pane: 'corPane', color: MAP_INK, weight: 7, interactive: false }).addTo(layers.corridor);
    L.polyline(TEMPLE_ROAD, { pane: 'corPane', color: MAP_BG, weight: 2.5, interactive: false }).addTo(layers.corridor);
    L.marker(TEMPLE_ROAD[7], { icon: L.divIcon({ className: '', html: '', iconSize: [0, 0] }), interactive: false }).bindTooltip('Pandurangaswamy Temple Road', { permanent: true, direction: 'right', offset: [8, 0] }).addTo(layers.corridor);
    L.geoJSON(g, { pane: 'corPane', style: { color: MAP_INK, weight: 22, opacity: .10, lineCap: 'round' }, interactive: false }).addTo(layers.corridor);
    L.geoJSON(g, { pane: 'corPane', style: { color: MAP_INK, weight: 1.5, opacity: .7, dashArray: '4 4' }, interactive: false }).addTo(layers.corridor);
    if (g.axis) for (const k of ['from', 'to']) L.marker([g.axis[k][1], g.axis[k][0]], { icon: L.divIcon({ className: '', html: '', iconSize: [0, 0] }) })
      .bindTooltip(g.axis[k + '_name'], { permanent: true, direction: k === 'from' ? 'right' : 'left', offset: [k === 'from' ? 8 : -8, 0] }).addTo(layers.corridor);
  } catch (e) { /* corridor not set up yet */ }
}

// ---------- boundaries: GVMC's wards, the city limit, the Assembly constituencies ----------
// For reference only: outlines, with the ward's number under the cursor. web/boundaries.json is built by
// make_boundaries.py. Lines are in the map's ink, told apart by weight, because the hues belong to the routes and
// the reds to stress.
const BOUNDS_URL = window.PAGES || SNAP ? 'boundaries.json' : '/web/boundaries.json';
const BOUND_STYLE = {
  limit: { pane: 'limitPane', color: MAP_INK, weight: 4, opacity: .85, dashArray: '12 7', fill: false, interactive: false },
  wards: { pane: 'wardPane', color: MAP_INK, weight: 1.3, opacity: .65, fillColor: MAP_INK, fillOpacity: 0 },
  seats: { pane: 'seatPane', color: MAP_INK, weight: 2.8, opacity: .8, fillColor: MAP_INK, fillOpacity: 0 },
};
let boundsData = null, boundsWait = null;

function loadBounds() {
  return boundsWait ??= getJSON(BOUNDS_URL).then(d => {
    boundsData = d;
    L.geoJSON(d.limit, { style: BOUND_STYLE.limit, interactive: false }).addTo(layers.limit);
    for (const [kind, tip] of [['wards', f => `Ward ${f.properties.no}`], ['seats', f => f.properties.name]])
      L.geoJSON(d[kind], { style: BOUND_STYLE[kind], onEachFeature: (f, l) => {
        l.bindTooltip(tip(f), { sticky: true });
        l.on('mouseover', () => l.setStyle({ fillOpacity: .07 })).on('mouseout', () => l.setStyle({ fillOpacity: 0 }));
      } }).addTo(layers[kind]);
    // On the map "Visakhapatnam South" is just "South": the four city names would run into each other.
    for (const f of d.seats.features) L.marker(f.properties.at, { interactive: false, keyboard: false,
      icon: L.divIcon({ className: 'seatname', html: el('span', null, f.properties.name.replace('Visakhapatnam ', '')), iconSize: [0, 0] }) }).addTo(layers.seats);
  }).catch(e => { boundsWait = null; throw e; });
}
// The ward at a point, for the route lines' own tooltip (they lie over the wards), while the wards are shown.
function wardAt({ lat, lng }) {
  if (!boundsData || !map.hasLayer(layers.wards)) return null;
  const hit = f => {
    let inside = false;
    for (const ring of f.geometry.coordinates) for (let i = 1; i < ring.length; i++) {
      const [x1, y1] = ring[i - 1], [x2, y2] = ring[i];
      if ((y1 > lat) !== (y2 > lat) && lng < (x2 - x1) * (lat - y1) / (y2 - y1) + x1) inside = !inside;
    }
    return inside;
  };
  return boundsData.wards.features.find(hit)?.properties.no ?? null;
}
async function showBound(kind) {
  const box = $(`#l-${kind}`);
  if (!box.checked) { layers[kind].remove(); mapLegend(); return; }
  try { await loadBounds(); } catch (e) { box.checked = false; return; }      // tick it again to retry
  if (!box.checked) return;
  layers[kind].addTo(map); mapLegend();
}
for (const kind of ['limit', 'wards', 'seats']) $(`#l-${kind}`).addEventListener('change', async () => {
  await showBound(kind);
  // At street level only a scrap of the city limit or of a constituency's edge is in view: show the city.
  if (kind !== 'wards' && map.hasLayer(layers[kind]) && map.getZoom() > 12) map.fitBounds(L.geoJSON(boundsData.limit).getBounds(), { padding: [10, 10] });
});

// The map legend sits under the map: one row for the route lines, one for the roads, one for the heat grid when shown.
function mapLegend() {
  const box = $('#map-legend'); box.replaceChildren();
  const ramp = RAMP.heat.light, e = M.speed.edges, n = e.length;
  const speedSwatches = (row, shape) => ramp.forEach((c, ci) => {
    const i = n - ci, txt = i === 0 ? `under ${e[0]} km/h` : i === n ? `${e[n - 1]} km/h or more` : `${e[i - 1]}–${e[i]} km/h`;
    const sw = el('span', 'sw'); const sq = el('i', shape); sq.style.background = c; sw.append(sq, txt); row.append(sw);
  });
  if (map.hasLayer(layers.routes) && state.geo) {
    const row = el('div', 'legend');
    if (state.routeColour === 'stress') {
      row.append(el('span', null, 'Route lines by live stress, darker = more stressed:'));
      const e = M.stress.edges, n = e.length;
      RAMP.heat.light.forEach((c, i) => { const sw = el('span', 'sw'), b = el('i', 'bar'); b.style.background = c;
        sw.append(b, i === 0 ? `under ${e[0]}` : i === n ? `${e[n - 1]} or more` : `${e[i - 1]}–${e[i]}`); row.append(sw); });
      const thin = el('span', 'sw'), ti = el('i', 'bar'); Object.assign(ti.style, { background: RAMP.heat.light[2], opacity: .45 }); thin.append(ti, THIN);
      const none = el('span', 'sw'), ni = el('i', 'bar'); ni.style.background = MAP_AXIS; none.append(ni, 'no live readings');
      row.append(thin, none);
    } else {
      row.append(el('span', null, 'The routes in sections, by where they go from Old Head Post Office, Jagadamba or R.K. Beach; untick a section to hide it:'));
    }
    box.append(row);
    const secs = el('div', 'secs');
    for (const sec of SECTIONS) {
      const lab = el('label', 'secrow'); lab.style.setProperty('--sec', sec.color);
      const cb = el('input'); cb.type = 'checkbox'; cb.checked = !state.hiddenSecs.has(sec.id);
      cb.onchange = () => { cb.checked ? state.hiddenSecs.delete(sec.id) : state.hiddenSecs.add(sec.id); drawRoutes(); renderLiveRoutes(); };
      const sw = el('i', 'secsw'); const nm = el('span', 'secname', sec.name);
      const bs = el('span', 'rbs'); for (const c of sec.codes) bs.append(badge(c, 'span'));
      lab.append(cb, sw, nm, bs); secs.append(lab);
    }
    box.append(secs);
    {
      const row = el('div', 'legend');
    const dash = el('span', 'sw'), di = el('i', 'bar'); Object.assign(di.style, { background: `repeating-linear-gradient(90deg, ${MAP_AXIS} 0 6px, transparent 6px 10px)` }); dash.append(di, 'dashed: timetable stop-to-stop line');
    const st = el('span', 'sw'), si = el('i', 'dot'); Object.assign(si.style, { background: MAP_BG, border: `2px solid ${MAP_INK}` }); st.append(si, 'bus stop (zoom in)');
    row.append(dash, st, el('span', null, 'Point at a line to see every route on that road; click a line or a route in the tables to show that route with all its stops.'));
    box.append(row);
    }
  }
  if (['limit', 'wards', 'seats'].some(k => map.hasLayer(layers[k]))) {
    const row = el('div', 'legend'); row.append(el('span', null, 'Boundaries:'));
    for (const [k, h, t] of [['limit', 4, 'city limit (GVMC)'], ['seats', 3, 'Assembly constituency'], ['wards', 1, 'ward (point at one for its number)']]) if (map.hasLayer(layers[k])) {
      const sw = el('span', 'sw'), b = el('i', 'bar'); b.style.height = h + 'px';
      b.style.background = k === 'limit' ? 'repeating-linear-gradient(90deg, currentColor 0 7px, transparent 7px 11px)' : 'currentColor'; sw.append(b, t); row.append(sw);
    }
    const a = el('a', null, 'Sources and limits'); a.href = '#about-bounds';
    row.append(a); box.append(row);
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
// --- parked buses: begin (the same rule as vizbus/parking.py; tests/test_parking.py runs both on the same tracks) ---
// A reading is left out as parked when it is in a known bus yard, or when it touches a stay of 10 minutes or more
// within 60 m of one spot. The settings come with the published data (coverage.parking); these are the defaults.
const PARK = { radius_m: 60, after_s: 600, max_gap_s: 900, layovers: [['Old Head Post Office bus bay', 17.69369, 83.29216, 80], ['Waltair Depot', 17.73057, 83.34235, 80]], open_stays: [] };
const metres = (a, b) => { const r = Math.PI / 180, s = Math.sin((b[0] - a[0]) * r / 2) ** 2 + Math.cos(a[0] * r) * Math.cos(b[0] * r) * Math.sin((b[1] - a[1]) * r / 2) ** 2; return 2 * 6371008.8 * Math.asin(Math.min(1, Math.sqrt(s))); };
// Give a bus's new fix its stay. prev is its last known fix, {t, at, stay}. A stay grows as fixes join it, so once it
// reaches 10 minutes, the readings already taken from it stop counting too.
function placeFix(f, prev, park = PARK) {
  const joined = prev && f.t - prev.t <= park.max_gap_s;
  if (joined && metres(prev.stay.at, f.at) <= park.radius_m) { f.stay = prev.stay; f.stay.last = f.t; }
  else { f.stay = { at: f.at, since: f.t, last: f.t }; if (joined) f.left = prev.stay; }   // its speed spans time in the stay it left
  return f;
}
// First sight of a bus in this tab: has the collector already seen a bus of this route standing here?
function openStay(f, park = PARK) {
  const s = (park.open_stays || []).find(o => o.route === f.code && f.t >= o.last && f.t - o.last <= park.max_gap_s && metres([o.lat, o.lon], f.at) <= park.radius_m);
  return s ? { t: s.last, at: [s.lat, s.lon], stay: { at: [s.lat, s.lon], since: s.since, last: s.last } } : null;
}
const longStay = (s, park = PARK) => !!s && s.last - s.since >= park.after_s;
const isParked = (f, park = PARK) => longStay(f.stay, park) || longStay(f.left, park) || (park.layovers || []).some(p => metres([p[1], p[2]], f.at) <= p[3]);
// --- parked buses: end ---

// Fixes seen in this tab for the last 15 minutes, kept per (anonymous) bus only so a reading is not counted twice.
const hist = new Map();
function remember(buses) {
  const newest = Math.max(0, ...buses.map(b => b.fix || 0));
  for (const b of buses) {
    if (!b.fix) continue;
    const k = b.k, h = hist.get(k) || [];
    if (!h.length || b.fix > h[h.length - 1].t) {
      const f = { t: b.fix, code: b.route || NO_ROUTE, speed: b.speed, delay: b.delay_min, inC: b.in_corridor, at: [b.lat, b.lon] };
      h.push(placeFix(f, h[h.length - 1] || openStay(f)));
    }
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
  // Every route covered gets a row, running or not; a bus on any other route is not in the feed we use.
  const by = new Map(routeCodes().map(code => [code, { code, buses: [], inC: 0 }]));
  for (const b of d.buses) {
    if (!b.fix || b.fix < newest - LIVE_WINDOW_S || !by.has(b.route)) continue;   // quiet for 15 minutes: not running now
    const g = by.get(b.route); g.buses.push(b); if (b.in_corridor) g.inC++;
  }
  const nowParked = b => { const h = hist.get(b.k); return !!h?.length && isParked({ ...h[h.length - 1], left: null }); };
  const fixesBy = new Map();
  for (const h of hist.values()) for (const f of h) { if (!fixesBy.has(f.code)) fixesBy.set(f.code, []); fixesBy.get(f.code).push(f); }
  for (const g of by.values()) {
    const ends = routeEnds(g.code);
    const fx = (fixesBy.get(g.code) || []).filter(f => !isParked(f) && !ends.some(e => metres(f.at, e) <= TERM_M));
    g.parked = g.buses.filter(nowParked).length;
    g.live = stressOf(fx, ff);
    g.liveCorr = stressOf(fx.filter(f => f.inC), ff);
    g.info = routeInfo(g.code, g.buses.find(b => b.route_name));
  }
  const rank = g => g.live.stress == null ? -1 : g.live.stress;
  state.liveRoutes = [...by.values()].sort((a, b) => (b.live.enough - a.live.enough) || rank(b) - rank(a) || b.buses.length - a.buses.length ||
    (routeIndex.get(a.code) ?? 1e6) - (routeIndex.get(b.code) ?? 1e6));
  state.liveByCode = by;
  // Each section's live stress pools the readings of all its routes' buses.
  state.liveBySec = new Map(SECTIONS.map(sec => {
    const fx = sec.codes.flatMap(c => { const ends = routeEnds(c); return (fixesBy.get(c) || []).filter(f => !isParked(f) && !ends.some(e => metres(f.at, e) <= TERM_M)); });
    const gs = sec.codes.map(c => by.get(c)).filter(Boolean);
    return [sec.id, { live: stressOf(fx, ff), running: gs.filter(g => g.buses.length).length, buses: gs.reduce((a, g) => a + g.buses.length, 0) }];
  }));
}

// A stress figure with its red swatch; hatched and labelled when it rests on fewer than 3 readings.
function stressChip(s, opts = {}) {
  const w = el('span', 'sx');
  if (!s || s.stress == null) { w.append(el('span', 'm', opts.none || 'no speed yet')); return w; }
  const i = el('i'); i.style.background = colorOf('stress', s.stress, M.stress.edges); if (!s.enough) i.classList.add('thin');
  w.append(i, el('b', null, String(s.stress)));
  if (opts.parts) w.append(el('span', 'm', ` ${s.speed ?? '–'} km/h median · ${s.crawl ?? '–'}% crawling${s.delay != null ? ` · ${s.delay} min late` : ''} · ${s.n} reading${s.n === 1 ? '' : 's'}`));
  if (!s.enough) w.append(thinNote());
  w.title = `Live stress ${s.stress}: from ${s.n} speed reading(s) over the last 15 minutes`;
  return w;
}
const routeLine = (g, cls = 'od') => {
  const s = el('span', cls);
  if (g.info.origin && g.info.terminal) s.append(titleCase(g.info.origin), el('span', 'arr', ' → '), titleCase(g.info.terminal));
  else s.append(g.info.origin ? titleCase(g.info.origin) : 'Not in the timetable');
  return s;
};

// A section's header row in a table: its colour, name, and (live) how many of its routes are running and their pooled stress.
function sectionRow(sec, span, live) {
  const tr = el('tr', 'sechead'); tr.style.setProperty('--sec', sec.color);
  const td = el('td'); td.colSpan = span;
  const t = el('span', 'sect'); t.append(el('i', 'secsw'), el('b', null, sec.name)); td.append(t);
  if (live) {
    const sum = el('span', 'secsum', `${live.running} of ${sec.codes.length} running · ${live.buses} bus${live.buses === 1 ? '' : 'es'} · stress `);
    sum.append(stressChip(live.live, { none: live.buses ? 'no speed yet' : '–' })); td.append(sum);
  }
  if (state.hiddenSecs.has(sec.id)) td.append(el('span', 'secsum', ' · hidden on the map'));
  tr.append(td);
  return tr;
}

function renderLiveRoutes() {
  const list = state.liveRoutes || [];
  const tbl = $('#side-table'); [...tbl.tBodies].forEach(b => b.remove());
  const tb = el('tbody'); tbl.append(tb);
  const order = SECTIONS.flatMap(sec => list.filter(g => SECTION_OF.get(g.code) === sec));
  let lastSec = null;
  for (const g of order) {
    const sec = SECTION_OF.get(g.code);
    if (sec !== lastSec) { lastSec = sec; tb.append(sectionRow(sec, 3, state.liveBySec?.get(sec.id))); }
    const tr = el('tr', 'insec'); tr.tabIndex = 0; tr.title = `Show route ${g.code} on the map`; tr.style.setProperty('--sec', sec.color);
    if (state.selRoute?.code === g.code) tr.classList.add('on');
    const c0 = el('td', 'rt'); c0.dataset.l = 'Route'; c0.append(badge(g.code, 'span'), routeLine(g));
    const c1 = el('td', 'num', String(g.buses.length)); c1.dataset.l = 'Buses';
    if (g.inC) c1.append(el('small', null, `${g.inC} in corridor`));
    if (g.parked) c1.append(el('small', null, `${g.parked} parked`));
    const c2 = el('td', 'num'); c2.dataset.l = 'Live stress'; c2.append(stressChip(g.live, { none: g.buses.length ? (g.parked === g.buses.length ? 'parked' : 'no speed yet') : 'not running' }));
    tr.append(c0, c1, c2);
    const go = () => showRoute({ code: g.code }, { fit: true });
    tr.onclick = go; tr.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } };
    tb.append(tr);
  }
  if (!list.length) { const tr = el('tr'), td = el('td', null, 'Waiting for the live feed…'); td.colSpan = 3; tr.append(td); tb.append(tr); }
}

async function loadLive() {
  try {
    const d = await getJSON('/api/live');
    // Only buses on the routes covered, by their public number (whatever older published data calls them).
    d.buses = d.buses.filter(b => { const c = publicCode(b.route_id, b.route); if (c) b.route = c; return !!c; });
    state.live = d;
    state.liveNewest = remember(d.buses);
    buildLiveRoutes();
    if (state.routeColour === 'stress') drawRoutes();
    const lr = state.liveRoutes || [], nb = lr.reduce((a, g) => a + g.buses.length, 0), inC = lr.reduce((a, g) => a + g.inC, 0);
    const kr = $('#k-routes'); kr.replaceChildren(String(lr.filter(g => g.buses.length).length), el('small', null, `of ${lr.length}`));
    const kn = $('#k-now'); kn.textContent = String(nb);
    kn.parentElement.title = `Buses running on these routes right now, anywhere in Visakhapatnam; ${inC} of them in the corridor`;
    renderLiveRoutes(); renderRoutes(); routeCard(); syncRouteOptions(); mapLegend();
    const stalled = !SNAP && d.buses.length && nowSec() - state.liveNewest > 600
      ? ` The newest GPS fix is ${ago(state.liveNewest)}: the bus feed itself has stalled, so these positions are old.` : '';
    $('#side-note').textContent = `${lr.filter(g => g.buses.length).length} of the ${lr.length} routes running now, ${nb} buses between them; feed ${ago(d.feed_ts)}.${stalled} ` +
      'Live stress pools the last 15 minutes of readings from all of a route\'s buses (and, in each section heading, all of the section\'s); parked buses are left out; it firms up the longer this page is open. Most stressed first within each section. Click a route to show it.';
  } catch (e) { $('#side-note').textContent = 'Live feed unavailable: ' + e.message; }
}

async function loadRoads() {
  try {
    const d = await getJSON('/api/live/roads');
    layers.roads.clearLayers();
    for (const f of d.features) {
      const p = f.properties;
      L.geoJSON(f, { pane: 'roadPane', style: { color: mapColor('speed', p.speed_kmph_now, M.speed.edges), weight: 4, opacity: .9 } })
        .bindTooltip(() => `${titleCase(p.from_stop)} → ${titleCase(p.to_stop)}: ${p.speed_kmph_now} km/h over the last hour (${p.buses_last_hour} buses${p.buses_last_hour < 3 ? ', fewer than 3: do not rely on it' : ''}); typical ${p.speed_kmph_typical ?? '–'} km/h`, { sticky: true })
        .addTo(layers.roads);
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
// Route lines come from OpenStreetMap route relations where OSM has the route, else from the routes' own buses'
// GPS traces snapped to OSM roads, else from the timetable; clipped to the city and stored as encoded polylines.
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
      const code = publicCode(s.route_id), name = (g.routes[s.route_id] || [])[1] || null;
      if (!code) continue;                                    // not a route covered
      const stops = s.stops.filter(id => g.stops[id]);
      if (!stops.length || !servesUs(stops, g.stops)) continue;
      // A trip without a shape in the timetable is drawn stop to stop, dashed.
      const lines = s.line.length ? s.line.map(decodeLine) : [stops.map(id => [g.stops[id][1], g.stops[id][2]])];
      const sh = { sid, code, name, route_id: s.route_id, lines, exact: s.line.length > 0, stops, tpd: s.trips_per_day || 0, corridor: !!s.corridor,
                   src: s.line.length ? s.source : { source: 'stops' } };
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

// The route numbers, section by section.
const routeCodes = () => ROUTES;
// Where a route's lines come from, in words: for the routes table ("OpenStreetMap, bus GPS") and the route card.
const SRC_WORD = { osm: 'OpenStreetMap', bus: 'Bus GPS traces', timetable: 'Timetable', stops: 'Stop to stop' };
function lineKinds(code) {
  const kinds = new Set((state.geo?.byCode.get(code) || []).map(sh => SRC_WORD[sh.src?.source] || 'Timetable'));
  return [...kinds].join(', ');
}
function lineSource(sh) {
  const s = sh.src || {};
  if (s.source === 'osm') {
    const a = el('a', null, `OpenStreetMap relation ${s.relation}${s.name ? ` (${s.name})` : ''}`);
    a.href = `https://www.openstreetmap.org/relation/${s.relation}`; a.target = '_blank'; a.rel = 'noopener';
    const w = el('span'); w.append(a, (s.reversed ? ', the other direction drawn reversed' : '') + (s.pieces > 1 ? `, in ${s.pieces} pieces where OSM's mapping breaks off` : ''));
    return w;
  }
  return el('span', null, s.source === 'bus' ? 'traced from the route\'s own buses\' GPS, along the roads buses were seen on'
    : s.source === 'stops' ? 'stop to stop (no line known)' : 'the APSRTC timetable\'s shape (no OSM relation, too few bus traces)');
}
function selShapes(r) {
  if (!state.geo || !r) return [];
  if (r.sid) return [state.geo.shapes.get(r.sid)];
  return state.geo.byCode.get(r.code) || [];
}

// Every route on the road under the pointer: lines overlap where routes share a road, so list them all.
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
  const d = el('div'), ward = wardAt(e.latlng);
  if (ward) d.append(el('div', 'm', `Ward ${ward}`));
  d.append(el('div', 'tt', near.length === 1 ? 'Route on this road' : `${near.length} routes on this road`));
  for (const sh of near.slice(0, 12)) { const r = el('div'); r.append(badge(sh.code, 'span'), ' ', sh.name || ''); d.append(r); }
  if (near.length > 12) d.append(el('div', null, `and ${near.length - 12} more`));
  hoverTip.setLatLng(e.latlng).setContent(d);
  if (!map.hasLayer(hoverTip)) hoverTip.addTo(map);
}

function drawRoutes() {
  if (!state.geo) return;
  layers.routes.clearLayers();
  // Sections hidden in the legend are left out; the chosen route is always drawn (on its own layer).
  const drawn = [...state.geo.shapes.values()].filter(sh => !state.hiddenSecs.has(SECTION_OF.get(sh.code)?.id));
  drawn.sort((a, b) => (routeIndex.get(b.code) ?? 1e6) - (routeIndex.get(a.code) ?? 1e6));
  state.routeDrawn = drawn;
  const faded = selShapes(state.selRoute).length > 0;
  // All the white outlines go underneath every colour line, so one route's outline never covers another route.
  for (const sh of drawn) for (const line of sh.lines)
    L.polyline(line, { pane: 'haloPane', color: MAP_BG, weight: 7, opacity: faded ? .35 : .9, interactive: false, lineJoin: 'round' }).addTo(layers.routes);
  const byStress = state.routeColour === 'stress';
  for (const sh of drawn) {
    const lv = byStress ? state.liveByCode?.get(sh.code)?.live : null;
    const c = byStress ? (lv?.stress != null ? mapColor('stress', lv.stress, M.stress.edges) : MAP_AXIS) : routeColor(sh.code);
    const op = (faded ? .3 : 1) * (byStress && lv?.stress != null && !lv.enough ? .45 : 1);
    for (const line of sh.lines) {
      const pl = L.polyline(line, { pane: 'routePane', color: c, weight: 4, opacity: op, dashArray: sh.exact ? null : '6 6',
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

// One route shown on its own: its line(s) on top, every stop marked and named, other routes faded.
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
// then what has been collected for it, where its line comes from, and its stops.
function routeCard() {
  const box = $('#route-card'), r = state.selRoute;
  box.replaceChildren();
  if (!r) { box.hidden = true; return; }
  box.hidden = false;
  const list = selShapes(r);
  const g = state.liveByCode?.get(r.code) || { code: r.code, buses: [], inC: 0, live: null, liveCorr: null, info: routeInfo(r.code) };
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
  const sec = SECTION_OF.get(r.code);
  if (sec) { const sp = el('span', 'sect'); sp.style.setProperty('--sec', sec.color); sp.append(el('i', 'secsw'), sec.name); row('Section', sp); }
  const nb = el('span'); nb.append(el('b', 'big', String(g.buses.length)), ` running now${g.inC ? `, ${g.inC} in the corridor` : ''}${g.parked ? `, ${g.parked} parked (left out of the stress)` : ''}`);
  row('Buses', nb);
  const sx = el('span', 'stk'); sx.append(stressChip(g.live, { parts: true, none: !state.live ? 'waiting for the live feed' : g.buses.length ? (g.parked === g.buses.length ? 'all its buses are parked' : 'no speed readings from its buses yet') : 'no bus running on it now' }));
  if (g.liveCorr?.n) { const c = el('span', 'm'); c.append('In the corridor: ', stressChip(g.liveCorr)); sx.append(c); }
  row('Live stress', sx);
  box.append(dl);

  const tot = state.routeTotals?.get(r.code);
  if (tot) {
    const p = el('p', 'note'); p.append(`Collected so far ${areaName()}: stress ${tot.stress != null ? Math.round(tot.stress) : '–'} from ${tot.fixes.toLocaleString()} fixes${tot.enough ? '' : ` (${THIN}: do not rely on it)`}, median ${tot.speed ?? '–'} km/h. `);
    const a = el('a', null, 'Day by day ↓'); a.href = '#days-sec'; p.append(a); box.append(p);
  }
  if (!list.length) { box.append(el('p', 'note', `No line is known for ${r.code}, so its route cannot be drawn.`)); return; }
  // Where each line comes from, once per distinct source, labelled by the direction it is drawn for.
  const srcs = new Map();
  for (const sh of list) {
    const k = JSON.stringify(sh.src || {}); if (!srcs.has(k)) srcs.set(k, { sh, dirs: new Set() });
    if (sh.stops.length > 1) srcs.get(k).dirs.add(`${stopName(sh.stops[0])} → ${stopName(sh.stops[sh.stops.length - 1])}`);
  }
  const ls = el('div', 'rc-sec'); ls.append(el('span', 'rc-n', 'Line on the map:'));
  for (const { sh, dirs } of srcs.values()) {
    const p = el('p', 'note');
    if (srcs.size > 1 && dirs.size) p.append(el('b', null, [...dirs].join('; ') + ': '));
    p.append(lineSource(sh)); ls.append(p);
  }
  box.append(ls);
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

// Choosing a route anywhere (a line, a table row, the Route filter) shows it on the map and makes every
// section below about that route; clearing it goes back to the whole corridor.
function showRoute(r, opts = {}) {
  state.selRoute = r && r.code ? { code: r.code, sid: r.sid || null } : null;
  drawSelRoute(); drawRoutes(); routeCard(); mapLegend();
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

// The Route filter: the routes covered, busiest first.
let routeOptKey = '';
function syncRouteOptions() {
  const sel = $('#f-route'); if (!sel) return;
  const codes = routeCodes(), want = state.selRoute?.code || 'all';
  const key = codes.join();
  if (key !== routeOptKey) {
    routeOptKey = key;
    const label = c => { const i = routeInfo(c); return i.origin && i.terminal ? `${c} · ${titleCase(i.origin)} – ${titleCase(i.terminal)}` : c; };
    sel.replaceChildren(new Option(`All ${codes.length} routes`, 'all'), ...SECTIONS.map(sec => {
      const og = document.createElement('optgroup'); og.label = sec.name; sec.codes.forEach(c => og.append(new Option(label(c), c))); return og;
    }));
  }
  sel.value = codes.includes(want) ? want : 'all';
}
$('#f-route').addEventListener('change', e => showRoute(e.target.value === 'all' ? null : { code: e.target.value }, { fit: true }));

const toggle = (id, layer, after) => $(id).addEventListener('change', e => { e.target.checked ? layer.addTo(map) : layer.remove(); after && after(); });
toggle('#l-routes', layers.routes, mapLegend); toggle('#l-roads', layers.roads, mapLegend); toggle('#l-grid', layers.grid, loadGrid);
map.on('moveend', () => loadGrid());
map.on('zoomend', () => { drawRoutes(); drawSelRoute(); });
map.on('click', () => { if (state.selRoute) showRoute(null); });
document.addEventListener('keydown', e => { if (e.key === 'Escape' && state.selRoute) showRoute(null); });
$('#route-colour').addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  for (const x of $('#route-colour').children) x.setAttribute('aria-pressed', x === b ? 'true' : 'false');
  state.routeColour = b.dataset.c; drawRoutes(); mapLegend();
});

// ---------- wiring ----------
function reloadData() { loadBoard(); loadDays(); loadGrid(); }
for (const id of ['#f-dates', '#f-days', '#f-h1', '#f-h2', '#f-dir']) $(id).addEventListener('change', reloadData);
// The area changes every collected table; its directions differ too.
const dirs = () => area() ? [`Towards ${area().name}`, `Away from ${area().name}`] : ['Old Post Office', 'Poorna Market'];
$('#f-area').addEventListener('change', () => {
  $('#f-dir').replaceChildren(new Option('Both ways', 'all'), ...dirs().map(d => new Option(d, d)));
  if (state.sel?.group === 'direction') state.sel = null;
  boardTitle(); reloadData(); loadRouteFixes();
  map.setView(area()?.at || [17.7012, 83.2955], 15);
});
const boardTitle = () => {
  $('#board-title').textContent = `Which ${{ route: 'routes', direction: 'directions' }[state.group]} are most stressed ${areaName()}, by hour`;
};
$('#f-metric').addEventListener('change', e => { state.metric = e.target.value; reloadData(); });
$('#group-tabs').addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  for (const x of $('#group-tabs').children) x.setAttribute('aria-pressed', x === b ? 'true' : 'false');
  state.group = b.dataset.g; state.showAll = false;
  boardTitle();
  loadBoard();
});
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { setTiles(); loadCorridor(); mapLegend(); loadLive(); loadRoads(); loadBaseline(); reloadData(); });

(async () => {
  mapLegend(); loadCorridor(); for (const k of ['limit', 'wards', 'seats']) showBound(k);
  await Promise.all([loadCoverage(), loadBaseline()]);
  loadGeo().then(loadLive); loadRoads(); reloadData(); loadRouteFixes(); checkUpstream(); checkQuietAreas(); loadJagSpeed();
  setInterval(loadLive, 30000);
  setInterval(checkUpstream, 30000);
  setInterval(loadRoads, 60000);
  setInterval(() => { loadCoverage(); reloadData(); loadBaseline(); loadRouteFixes(); checkQuietAreas(); loadJagSpeed(); }, 300000);
})();
}
