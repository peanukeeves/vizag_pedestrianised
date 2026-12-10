// Makes the dashboard run from static JSON files (see make_snapshot.py): the page's /api/ calls are answered
// from data/*.json, filters that need a server are switched off, and a note says when the snapshot was taken.
(() => {
  window.SNAPSHOT = { ts: window.SNAPSHOT_TS };
  const real = window.fetch.bind(window), cache = {};
  const load = async n => cache[n] ??= await (await real(`data/${n}.json`)).json();
  const reply = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
  const SEL = ['route', 'service', 'bus', 'depot', 'direction'];
  window.fetch = async (url, opts) => {
    const s = String(url);
    if (!s.startsWith('/api/')) return real(url, opts);
    const u = new URL(s, 'http://x'), q = u.searchParams, p = u.pathname;
    try {
      if (p === '/api/heat/groups') return reply((await load('groups'))[q.get('group') || 'route']);
      if (p === '/api/heat/days') {
        const days = await load('days'), k = SEL.find(x => q.get(x));
        const d = k ? days[`${k}:${q.get(k)}`] : days.all;
        return d ? reply(d) : reply({ error: 'This snapshot has no day-by-day view for that row' }, 404);
      }
      const name = { '/api/coverage': 'coverage', '/api/corridor': 'corridor', '/api/baseline': 'baseline', '/api/live': 'live', '/api/live/roads': 'live_roads', '/api/routes/geo': 'routes_geo', '/api/heat/grid': 'grid' }[p];
      return name ? reply(await load(name)) : reply({ error: 'not in this snapshot' }, 404);
    } catch (e) { return reply({ error: 'snapshot data not available' }, 503); }
  };
  addEventListener('DOMContentLoaded', () => {
    for (const id of ['f-dates', 'f-days', 'f-h1', 'f-h2', 'f-dir', 'f-svc']) { const e = document.getElementById(id); if (e) { e.disabled = true; e.title = 'Fixed in this snapshot'; } }
    for (const id of ['csv-groups', 'csv-days']) { const e = document.getElementById(id); if (e) e.hidden = true; }
    const when = new Date(window.SNAPSHOT.ts * 1000).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false });
    const n = document.createElement('p');
    n.className = 'snapnote';
    n.textContent = `Snapshot taken ${when} IST. It does not update by itself. Buses and road speeds are as they were then, the collected data covers every day collected up to then, and the date, day, hour, direction and bus type filters are fixed to "all". The map has no street base map in this view; the coloured road lines show the network.`;
    document.getElementById('filters').after(n);
  });
})();
