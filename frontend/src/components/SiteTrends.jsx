import React, { useEffect, useState } from 'react';
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

function label(date, period) {
  if (period === 'daily') return `${date.slice(11, 13)}:00`;
  const d = new Date(`${date}T00:00:00Z`);
  return d.toLocaleDateString(undefined, { timeZone:'UTC', ...(period === 'weekly' ? {weekday:'short'} : {day:'numeric',month:'short'}) });
}

// Older backends provide only the most recent 500 violation rows.
function legacyTrends(records, sites, period, siteId) {
  const end = new Date(); end.setUTCHours(0,0,0,0);
  const days = period === 'weekly' ? 7 : 30;
  const dates = Array.from({length:days}, (_, i) => new Date(end.getTime() - (days - 1 - i) * 86400000).toISOString().slice(0,10));
  const index = new Map(sites.map(site => [String(site.id), {site_id:site.id, site_name:site.name, archived:false}]));
  const points = new Map();
  for (const row of records) {
    if (!row.occurred_at || row.site_id == null) continue;
    // SQLite date() interprets timezone-less timestamps as UTC.
    const raw = String(row.occurred_at);
    const stamp = new Date(/[zZ]$|[+-]\d{2}:\d{2}$/.test(raw) ? raw : `${raw.replace(' ', 'T')}Z`);
    if (Number.isNaN(stamp.getTime())) continue;
    const day=stamp.toISOString().slice(0,10), id=String(row.site_id);
    if (!dates.includes(day) || (siteId && id !== String(siteId))) continue;
    if (!index.has(id)) index.set(id,{site_id:row.site_id,site_name:row.site_name || `Site #${id}`,archived:true});
    const key=`${id}:${day}`, value=points.get(key) || {count:0,test_count:0};
    value.count += 1;
    if (['simulated','api_test'].includes(row.source)) value.test_count += 1;
    points.set(key,value);
  }
  const result=[...index.values()].filter(site => !siteId || String(site.site_id) === String(siteId)).map(site => {
    const entries=dates.map(date => ({date,...(points.get(`${site.site_id}:${date}`) || {count:0,test_count:0})}));
    return {...site,total_events:entries.reduce((n,p)=>n+p.count,0),test_events:entries.reduce((n,p)=>n+p.test_count,0),days:entries};
  });
  return {period,timezone:'UTC',start_date:dates[0],end_date:dates[dates.length-1],sites:result,legacy:true};
}

export default function SiteTrends({apiBase, period, siteId}) {
  const [state, setState] = useState({loading:true, data:null, error:''});
  useEffect(() => {
    let alive = true, timer = null, controller = null;
    setState({loading:true,data:null,error:''});
    const load = async () => {
      controller = new AbortController();
      try {
        const params = new URLSearchParams({period});
        if (siteId) params.set('site_id', siteId);
        const response = await fetch(`${apiBase}/reports/site-trends?${params}`, {signal:controller.signal});
        let data = await response.json().catch(() => ({}));
        if (response.status === 404 && (!data.error || data.error === 'Endpoint not found.')) {
          if (period === 'daily') throw new Error('Daily trends require the latest backend. Pull the latest code and restart it.');
          const [violationsResponse, sitesResponse] = await Promise.all([
            fetch(`${apiBase}/violations`, {signal:controller.signal}), fetch(`${apiBase}/sites`, {signal:controller.signal}),
          ]);
          if (!violationsResponse.ok || !sitesResponse.ok) throw new Error('Site trends are unavailable. Pull the latest code and restart the correct backend.');
          const [records, sites] = await Promise.all([violationsResponse.json(), sitesResponse.json()]);
          if (!Array.isArray(records) || !Array.isArray(sites)) throw new Error('The backend returned an invalid response.');
          data = legacyTrends(records, sites, period, siteId);
        } else if (!response.ok) throw new Error(data.error || 'Could not load site trends.');
        if (!Array.isArray(data.sites)) throw new Error('The backend returned an invalid site trends response.');
        if (alive) setState({loading:false,data,error:''});
      } catch(e) {
        if (alive && e.name !== 'AbortError') setState({loading:false,data:null,error:e.message || 'Could not load site trends.'});
      } finally {
        if (alive) timer = setTimeout(load,5000);
      }
    };
    load();
    return () => {alive=false; clearTimeout(timer); controller?.abort();};
  }, [apiBase, period, siteId]);
  return <section className="site-trends-section" aria-labelledby="site-trends-title">
    <div className="site-trends-header"><div><span className="eyebrow">SITE ACTIVITY</span><h2 id="site-trends-title">Violation trends by site</h2><p>Recorded events by UTC {period === 'daily' ? 'hour' : 'day'} · updates every 5 seconds while this page is open</p></div><span className="chip">{state.error ? 'OFFLINE' : state.loading ? 'LOADING' : 'LIVE · 5s'}</span></div>
    {state.data?.legacy && <div className="roi-warning" role="status"><b>Backend update needed.</b> Charts use up to the latest 500 records and may be incomplete. Pull the latest code and restart Flask for complete site trends.</div>}
    {state.error && <div className="model-error" role="alert">{state.error}</div>}
    {state.loading && <p className="site-trends-empty" role="status">Loading site activity…</p>}
    {!state.loading && !state.error && !state.data?.sites?.length && <p className="site-trends-empty">No sites are available for this period.</p>}
    <div className="site-trends-grid">{state.data?.sites?.map(site => {
      const chart = site.days.map(point => ({...point, label:label(point.date, period)}));
      const gradientId = `site-trend-fill-${site.site_id}`;
      return <article className="panel site-trend-card" key={site.site_id}>
        <div className="site-trend-top"><div><span className="site-trend-kicker">WORKSITE {site.archived && '· ARCHIVED'}</span><h3>{site.site_name}</h3><p>{state.data.start_date} – {state.data.end_date} · UTC</p></div><span className="site-trend-total"><strong>{site.total_events}</strong><small>recorded events<br/>{site.test_events} simulated / test</small></span></div>
        <div className="site-trend-chart"><ResponsiveContainer width="100%" height="100%"><AreaChart data={chart} margin={{top:10,right:10,left:-20,bottom:0}}>
          <defs><linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#e65353" stopOpacity=".24"/><stop offset="100%" stopColor="#e65353" stopOpacity="0"/></linearGradient></defs>
          <CartesianGrid strokeDasharray="3 5" vertical={false} stroke="#e9edf3"/><XAxis dataKey="label" axisLine={false} tickLine={false} minTickGap={period === 'monthly' ? 28 : 0} tick={{fontSize:10,fill:'#8793a5'}}/><YAxis allowDecimals={false} axisLine={false} tickLine={false} tick={{fontSize:10,fill:'#8793a5'}}/><Tooltip labelFormatter={(_, values) => values?.[0]?.payload?.date || ''}/>
          <Area name="All recorded events" dataKey="count" type="monotone" stroke="#e65353" strokeWidth={2.5} fill={`url(#${gradientId})`} isAnimationActive={false}/><Area name="Simulated / test" dataKey="test_count" type="monotone" stroke="#9477c7" strokeWidth={2} fill="transparent" isAnimationActive={false}/>
        </AreaChart></ResponsiveContainer></div>
        <div className="site-trend-legend"><span><i className="all"/> All recorded events, including tests</span><span><i className="test"/> Simulated / test</span></div>
        <details className="site-trend-table"><summary>View {period === 'daily' ? 'hourly' : 'daily'} counts</summary><table><thead><tr><th scope="col">UTC {period === 'daily' ? 'hour' : 'date'}</th><th scope="col">All events</th><th scope="col">Simulated / test</th></tr></thead><tbody>{site.days.map(day=><tr key={day.date}><td>{day.date}</td><td>{day.count}</td><td>{day.test_count}</td></tr>)}</tbody></table></details>
      </article>;
    })}</div>
    <p className="site-trends-note">These are recorded event counts, not unique workers or compliance. The generated analysis below excludes simulated/test events; trends do not account for camera downtime.</p>
  </section>;
}
