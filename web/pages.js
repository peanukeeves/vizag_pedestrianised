// Runs the dashboard with no server of its own (GitHub Pages; see make_site.py).
// The page's /api/ calls are answered here instead:
//   live buses   -> APSRTC GTFS-Realtime vehicle positions and trip updates, read and decoded in the browser
//   road speeds  -> the reclaim.city traffic API, read in the browser
//   everything built from the collected data -> JSON files the GitHub Actions collector rebuilds about
//                   every 10 minutes and pushes to the site-data branch (window.PAGES.data)
// All three sources allow browsers on other sites to read them (CORS), so the page refreshes on its own.
(() => {
  const CFG = window.PAGES || {};
  const DATA = CFG.data || 'data/';
  const VP_URL = 'https://maps.reclaim.city/apsrtc/rt/vehicle_positions.pb';
  const TU_URL = 'https://maps.reclaim.city/apsrtc/rt/trip_updates.pb';
  const ROADS_URL = 'https://api.reclaim.city/traffic/v1/andhra-pradesh/speeds';
  window.STALE_AFTER_S = 1800;   // collected data arrives about every 10 min, then up to 5 min of CDN cache
  const real = window.fetch.bind(window);

  // ---------- collected data: JSON files, re-read at most once a minute ----------
  const store = {};
  async function data(name) {
    const hit = store[name];
    if (hit && Date.now() - hit.at < 60000) return hit.doc;
    const r = await real(`${DATA}${name}.json?t=${Math.floor(Date.now() / 60000)}`, { cache: 'no-cache' });
    if (!r.ok) throw new Error(`collected data not published yet (HTTP ${r.status})`);
    const doc = await r.json();
    store[name] = { at: Date.now(), doc };
    return doc;
  }

  // ---------- a small protobuf reader for the GTFS-Realtime fields used here ----------
  const td = new TextDecoder();
  function pb(u8) {
    const dv = new DataView(u8.buffer, u8.byteOffset, u8.byteLength);
    let p = 0, lo = 0;
    const uv = () => { let x = 0, m = 1, i = 0, b, l = 0; do { b = u8[p++]; x += (b & 0x7f) * m; m *= 128; if (i < 5) l |= (b & 0x7f) << (7 * i); i++; } while (b & 0x80); lo = l; return x; };
    const skip = wt => { if (wt === 0) uv(); else if (wt === 1) p += 8; else if (wt === 2) { const n = uv(); p += n; } else if (wt === 5) p += 4; else throw new Error('bad wire type'); };
    // Walks the fields between p and end, calling on(field, wireType, end-of-field for length-delimited).
    function each(end, on) {
      while (p < end) {
        const key = uv(), f = Math.floor(key / 8), wt = key & 7;
        if (wt === 2) { const n = uv(), stop = p + n; if (on(f, wt, stop) === false) p = stop; else p = stop; }
        else if (on(f, wt, null) === false) skip(wt);
      }
    }
    const str = stop => td.decode(u8.subarray(p, stop));
    const f32 = () => { const v = dv.getFloat32(p, true); p += 4; return v; };
    function descriptor(end) { const d = {}; each(end, (f, wt, stop) => { if (wt !== 2) return false; if (f === 1) d.id = str(stop); else if (f === 2) d.label = str(stop); else if (f === 3) d.plate = str(stop); }); return d; }
    function trip(end) { const t = {}; each(end, (f, wt, stop) => { if (wt !== 2) return false; if (f === 1) t.trip_id = str(stop); else if (f === 5) t.route_id = str(stop); }); return t; }
    function position(end) {
      const o = {};
      each(end, (f, wt) => {
        if (wt === 5) { const v = f32(); if (f === 1) o.lat = v; else if (f === 2) o.lon = v; else if (f === 3) o.brg = v; else if (f === 5) o.spd = v; return; }
        return false;
      });
      return o;
    }
    function vehicle(end) {
      const v = {};
      each(end, (f, wt, stop) => {
        if (f === 1 && wt === 2) v.trip = trip(stop);
        else if (f === 2 && wt === 2) v.pos = position(stop);
        else if (f === 5 && wt === 0) v.t = uv();
        else if (f === 8 && wt === 2) v.veh = descriptor(stop);
        else return false;
      });
      return v;
    }
    function stopEvent(end) { let d = null; each(end, (f, wt) => { if (f === 1 && wt === 0) { uv(); d = lo | 0; return; } return false; }); return d; }
    function tripUpdate(end) {
      const u = { first: null };
      each(end, (f, wt, stop) => {
        if (f === 1 && wt === 2) u.trip = trip(stop);
        else if (f === 3 && wt === 2) u.veh = descriptor(stop);
        else if (f === 2 && wt === 2) {
          if (u.first) return false;          // only the first stop-time update (the next stop) is used
          const s = {};
          each(stop, (g, w2, st2) => { if (g === 2 && w2 === 2) s.arr = stopEvent(st2); else if (g === 3 && w2 === 2) s.dep = stopEvent(st2); else return false; });
          u.first = s;
        } else return false;
      });
      return u;
    }
    function feed(want) {
      const out = { ts: 0, entities: [] };
      each(u8.length, (f, wt, stop) => {
        if (f === 1 && wt === 2) { each(stop, (g, w2) => { if (g === 3 && w2 === 0) { out.ts = uv(); return; } return false; }); }
        else if (f === 2 && wt === 2) {
          const e = {};
          each(stop, (g, w2, st2) => {
            if (g === 1 && w2 === 2) e.id = str(st2);
            else if (g === 4 && w2 === 2 && want === 'vehicle') e.vehicle = vehicle(st2);
            else if (g === 3 && w2 === 2 && want === 'trip_update') e.tu = tripUpdate(st2);
            else return false;
          });
          out.entities.push(e);
        } else return false;
      });
      return out;
    }
    return { feed };
  }
  async function readFeed(url, want) {
    // A feed that hangs is reported after 25 s rather than leaving the page waiting.
    const ctl = new AbortController(), timer = setTimeout(() => ctl.abort(), 25000);
    try {
      const r = await real(url, { cache: 'no-cache', signal: ctl.signal });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return pb(new Uint8Array(await r.arrayBuffer())).feed(want);
    } catch (e) {
      throw new Error(e.name === 'AbortError' ? 'the APSRTC feed did not answer within 25 s' : e.message);
    } finally { clearTimeout(timer); }
  }

  // ---------- the corridor, as in vizbus/geo.py ----------
  const R = 6371008.8, rad = Math.PI / 180;
  const xy = (lat, lon, lat0) => [lon * rad * R * Math.cos(lat0 * rad), lat * rad * R];
  const brgDeg = (la1, lo1, la2, lo2) => { const y = Math.sin((lo2 - lo1) * rad) * Math.cos(la2 * rad), x = Math.cos(la1 * rad) * Math.sin(la2 * rad) - Math.sin(la1 * rad) * Math.cos(la2 * rad) * Math.cos((lo2 - lo1) * rad); return (Math.atan2(y, x) / rad + 360) % 360; };
  const angleDiff = (a, b) => { const d = Math.abs(a - b) % 360; return d > 180 ? 360 - d : d; };
  function lineDist(lat, lon, coords) {
    const [px, py] = xy(lat, lon, lat); let best = Infinity;
    for (let i = 1; i < coords.length; i++) {
      const [ax, ay] = xy(coords[i - 1][1], coords[i - 1][0], lat), [bx, by] = xy(coords[i][1], coords[i][0], lat);
      const dx = bx - ax, dy = by - ay, s2 = dx * dx + dy * dy;
      const t = s2 ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / s2)) : 0;
      best = Math.min(best, Math.hypot(px - (ax + t * dx), py - (ay + t * dy)));
    }
    return best;
  }
  function inPoly(lat, lon, rings) {
    let inside = false;
    for (const ring of rings) for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [xi, yi] = ring[i], [xj, yj] = ring[j];
      if ((yi > lat) !== (yj > lat) && lon < (xj - xi) * (lat - yi) / ((yj - yi) || 1e-12) + xi) inside = !inside;
    }
    return inside;
  }
  function corridorOf(doc) {
    const lines = [], polys = [], buf0 = doc.buffer_m || 45;
    for (const f of doc.features || []) {
      const g = f.geometry || {}, buf = (f.properties || {}).buffer_m ?? buf0;
      if (g.type === 'LineString') lines.push([g.coordinates, buf]);
      else if (g.type === 'MultiLineString') g.coordinates.forEach(c => lines.push([c, buf]));
      else if (g.type === 'Polygon') polys.push(g.coordinates);
      else if (g.type === 'MultiPolygon') g.coordinates.forEach(c => polys.push(c));
    }
    const pts = [...lines.flatMap(([c]) => c), ...polys.flat(2)];
    const pad = 0.002, bbox = pts.length ? [Math.min(...pts.map(c => c[0])) - pad, Math.min(...pts.map(c => c[1])) - pad, Math.max(...pts.map(c => c[0])) + pad, Math.max(...pts.map(c => c[1])) + pad] : null;
    const ax = doc.axis;
    const along = (lat, lon) => {
      const [lo1, la1] = ax.from, [lo2, la2] = ax.to;
      const [x1, y1] = xy(la1, lo1, la1), [x2, y2] = xy(la2, lo2, la1), [px, py] = xy(lat, lon, la1);
      const dx = x2 - x1, dy = y2 - y1, L = Math.hypot(dx, dy) || 1;
      return ((px - x1) * dx + (py - y1) * dy) / L;
    };
    const axisBrg = ax ? brgDeg(ax.from[1], ax.from[0], ax.to[1], ax.to[0]) : null;
    return {
      contains(lat, lon) {
        if (!bbox || lon < bbox[0] || lat < bbox[1] || lon > bbox[2] || lat > bbox[3]) return false;
        return polys.some(r => inPoly(lat, lon, r)) || lines.some(([c, b]) => lineDist(lat, lon, c) <= b);
      },
      // Movement along the axis since the previous fix, as the collector does; on the first look at a bus,
      // its reported heading when it is moving.
      towards(lat, lon, prev, brg, kmph) {
        if (!ax) return null;
        if (prev) { const moved = along(lat, lon) - along(prev.lat, prev.lon); if (Math.abs(moved) >= 25) return moved > 0 ? ax.to_name : ax.from_name; }
        if (brg && kmph > 3) { const d = angleDiff(brg, axisBrg); if (d < 60) return ax.to_name; if (d > 120) return ax.from_name; }
        return null;
      },
    };
  }

  // ---------- live buses ----------
  const fixes = new Map();            // feed vehicle -> {last, prev}: two most recent distinct GPS fixes seen in this tab
  let delays = { at: 0, map: new Map() }, liveCache = null, corridor = null, keyN = 0;
  async function loadDelays() {
    if (Date.now() - delays.at < 150000) return;
    delays.at = Date.now();
    try {
      const f = await readFeed(TU_URL, 'trip_update'), m = new Map();
      for (const e of f.entities) {
        const s = e.tu?.first; if (!s) continue;
        const d = s.arr ?? s.dep; if (d == null) continue;
        m.set(e.tu.veh?.id || e.id, d);
      }
      delays.map = m;
    } catch (e) { /* delays are optional */ }
  }
  async function live() {
    if (document.hidden && liveCache && Date.now() - liveCache.at < 300000) return liveCache.doc;   // save data in a background tab
    const [lk, cdoc] = await Promise.all([data('lookup'), data('corridor')]);
    if (!corridor) corridor = corridorOf(cdoc);
    loadDelays();
    const f = await readFeed(VP_URL, 'vehicle');
    const [w, s, e, n] = lk.vizag_bbox, newest = new Map();
    for (const ent of f.entities) {
      const v = ent.vehicle; if (!v?.pos || v.pos.lat == null) continue;
      const { lat, lon } = v.pos; if (lat < s || lat > n || lon < w || lon > e) continue;
      const reg = v.veh?.label || v.veh?.plate || v.veh?.id || ent.id;
      const t = v.t || f.ts;
      if (!newest.has(reg) || t > newest.get(reg).t) newest.set(reg, { ent, v, reg, t });
    }
    const buses = [];
    for (const { ent, v, reg, t } of newest.values()) {
      const id = v.veh?.id || ent.id;
      const tripId = v.trip?.trip_id || (/^\d+_/.test(id) ? id.slice(id.indexOf('_') + 1) : id);
      if (!lk.routes[v.trip?.route_id]) continue;    // not on a route covered
      const [code, name] = lk.routes[v.trip.route_id];
      const h = fixes.get(reg) || {};
      if (!h.last || t > h.last.t) { h.prev = h.last; h.last = { lat: v.pos.lat, lon: v.pos.lon, t }; fixes.set(reg, h); }
      const prev = h.prev && t - h.prev.t <= 900 ? h.prev : null;
      // The feed gives 0 when it has no earlier fix to measure from. Count a 0 only if this tab has seen the bus here before.
      const raw = v.pos.spd != null ? Math.round(v.pos.spd * 36) / 10 : null;
      const still = prev && Math.hypot((prev.lat - v.pos.lat) * 110540, (prev.lon - v.pos.lon) * 111320 * Math.cos(v.pos.lat * Math.PI / 180)) <= 60;
      const kmph = raw === 0 && !still ? null : raw;
      const inside = corridor.contains(v.pos.lat, v.pos.lon);
      const d = delays.map.get(id);
      // No registration, depot or trip id: the page works by route. 'k' only tells readings of different buses apart.
      if (!h.k) h.k = `b${++keyN}`;
      buses.push({ k: h.k, route: code, route_name: name, route_id: v.trip.route_id,
        shape: (lk.trip_shapes || {})[tripId] || null, lat: v.pos.lat, lon: v.pos.lon, speed: kmph, fix: t,
        delay_min: d != null ? Math.round(d / 6) / 10 : null, in_corridor: inside,
        towards: inside ? corridor.towards(v.pos.lat, v.pos.lon, prev, v.pos.brg, kmph) : null });
    }
    const doc = { feed_ts: f.ts, fetched: Math.floor(Date.now() / 1000), buses };
    liveCache = { at: Date.now(), doc };
    return doc;
  }

  // ---------- live road speeds ----------
  const KEEP = ['id', 'from_stop', 'to_stop', 'speed_kmph_now', 'buses_last_hour', 'speed_kmph_typical', 'free_flow_kmph', 'congestion', 'length_m'];
  async function roads() {
    const lk = await data('lookup');
    const r = await real(`${ROADS_URL}?bbox=${lk.vizag_bbox.map(x => x.toFixed(5)).join(',')}&when=now`, { cache: 'no-cache' });
    if (!r.ok) throw new Error(`traffic API HTTP ${r.status}`);
    const doc = await r.json();
    const mine = new Set(lk.segments || []);    // roads used by the routes covered
    const features = (doc.features || []).filter(f => f.properties?.speed_kmph_now != null && (!mine.size || mine.has(f.properties.id)))
      .map(f => ({ type: 'Feature', geometry: f.geometry, properties: Object.fromEntries(KEEP.map(k => [k, f.properties[k] ?? null])) }));
    return { type: 'FeatureCollection', freshness: doc.freshness, features };
  }

  // ---------- answer the page's /api/ calls ----------
  const reply = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
  const SEL = ['route', 'direction'], AREA = q => q.get('area') === 'jagadamba' ? 'jagadamba|' : '';
  window.fetch = async (url, opts) => {
    const s = String(url);
    if (!s.startsWith('/api/')) return real(url, opts);
    const u = new URL(s, location.href), q = u.searchParams, p = u.pathname;
    try {
      if (p === '/api/live') return reply(await live());
      if (p === '/api/live/roads') return reply(await roads());
      if (p === '/api/routes/geo') return reply(await data('routes_geo'));
      if (p === '/api/heat/groups') {
        const d = (await data('groups'))[AREA(q) + (q.get('group') || 'route')];
        return reply(d || { columns: [...Array(24).keys()], rows: [], fixes: 0 });     // data published before the Jagadamba tables
      }
      if (p === '/api/heat/days') {
        const days = await data('days'), k = SEL.find(x => q.get(x));
        const d = days[AREA(q) + (k ? `${k}:${q.get(k)}` : 'all')];
        if (!d && (k === 'route' || AREA(q))) return reply({ columns: [...Array(24).keys()], rows: [], fixes: 0 });   // every route with fixes is kept: none yet
        return d ? reply(d) : reply({ error: 'no day-by-day view for that row on this site' }, 404);
      }
      const name = { '/api/coverage': 'coverage', '/api/corridor': 'corridor', '/api/baseline': 'baseline', '/api/heat/grid': 'grid' }[p];
      return name ? reply(await data(name)) : reply({ error: 'not available on this site' }, 404);
    } catch (e) { return reply({ error: e.message || 'not available' }, 503); }
  };

  addEventListener('DOMContentLoaded', () => {
    for (const id of ['f-dates', 'f-days', 'f-h1', 'f-h2', 'f-dir']) { const e = document.getElementById(id); if (e) { e.disabled = true; e.title = 'Needs the local version (python start.py)'; } }
    for (const id of ['csv-groups', 'csv-days']) { const e = document.getElementById(id); if (e) e.hidden = true; }
    const n = document.createElement('p');
    n.className = 'snapnote';
    n.textContent = 'Live: buses and road speeds refresh every 30 seconds straight from the APSRTC feeds. The heat tables use everything collected so far and refresh about every 10 minutes. The Route and Area filters work here; the date, day, hour and direction filters and the CSV downloads need the local version (python start.py).';
    document.getElementById('filters').after(n);
  });
})();
