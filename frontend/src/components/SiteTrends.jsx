import React, { useEffect, useState } from 'react';
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

function label(date, period) {
  const d = new Date(`${date}T00:00:00Z`);
  return d.toLocaleDateString(undefined, { timeZone:'UTC', ...(period === 'weekly' ? {weekday:'short'} : {day:'numeric',month:'short'}) });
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
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(response.status === 404 && (!data.error || data.error === 'Endpoint not found.') ? 'Site trends are unavailable. Pull the latest code and restart the backend.' : (data.error || 'Could not load site trends.'));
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
    <div className="site-trends-header"><div><span className="eyebrow">SITE ACTIVITY</span><h2 id="site-trends-title">Violation trends by site</h2><p>Recorded events by UTC day · updates every 5 seconds while this page is open</p></div><span className="chip">{state.error ? 'OFFLINE' : state.loading ? 'LOADING' : 'LIVE · 5s'}</span></div>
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
        <details className="site-trend-table"><summary>View daily counts</summary><table><thead><tr><th scope="col">UTC date</th><th scope="col">All events</th><th scope="col">Simulated / test</th></tr></thead><tbody>{site.days.map(day=><tr key={day.date}><td>{day.date}</td><td>{day.count}</td><td>{day.test_count}</td></tr>)}</tbody></table></details>
      </article>;
    })}</div>
    <p className="site-trends-note">These are recorded event counts, not unique workers or compliance. The generated analysis below excludes simulated/test events; trends do not account for camera downtime.</p>
  </section>;
}
