import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Archive, Camera, Clock3, FolderOpen, ImageOff, Search } from 'lucide-react';

function EvidenceImage({ item, base }) {
  const [failed, setFailed] = useState(false);
  if (!item.available || failed) return <div className="evidence-image-missing"><ImageOff size={22}/><span>Image unavailable</span></div>;
  return <img loading="lazy" src={`${base}${item.snapshot_path}`} alt={`Evidence for ${item.ppe_type.replaceAll('_',' ')} at ${item.zone_name || 'unassigned zone'}`} onError={() => setFailed(true)} />;
}
function stamp(value) {
  const date = new Date(value);
  if (!value || Number.isNaN(date.getTime())) return { key:'unknown', day:'Unknown date', time:'Time unavailable' };
  const key = `${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}-${String(date.getDate()).padStart(2,'0')}`;
  return {key, day:date.toLocaleDateString(undefined,{weekday:'long',day:'numeric',month:'long',year:'numeric'}), time:date.toLocaleTimeString(undefined,{hour:'2-digit',minute:'2-digit',second:'2-digit'})};
}
export default function EvidenceGallery({ apiBase, onOpen }) {
  const [items,setItems]=useState([]), [cursor,setCursor]=useState(null), [loading,setLoading]=useState(true), [error,setError]=useState(''), [search,setSearch]=useState(''), [source,setSource]=useState('all'), [legacy,setLegacy]=useState(false);
  const base=apiBase.replace(/\/api\/?$/, '');
  const load=useCallback(async (before=null) => {
    setLoading(true); setError('');
    try {
      const response=await fetch(`${apiBase}/evidence?limit=60${before ? `&before=${before}` : ''}`);
      if (response.status === 404 && !before) {
        // Older backends expose only the most recent 500 violation records.
        const fallback=await fetch(`${apiBase}/violations`);
        if (!fallback.ok) throw new Error('Evidence API unavailable. Pull the latest code and restart the backend from the correct project folder.');
        const records=await fallback.json();
        if (!Array.isArray(records)) throw new Error('The backend returned an unexpected response. Check the backend address and restart it.');
        const local=records.filter(item => typeof item.snapshot_path === 'string' && /^\/api\/snapshots\/[A-Za-z0-9_.-]+\.(?:jpe?g|png|webp|svg)$/i.test(item.snapshot_path) && !item.snapshot_path.includes('..'));
        setItems(local.map(item => ({...item, available:true})));
        setCursor(null); setLegacy(true); return;
      }
      const data=await response.json().catch(()=>({}));
      if (!response.ok) throw new Error(response.status === 404 ? 'Evidence API unavailable. Pull the latest code and restart the backend.' : (data.error || 'Could not load local evidence.'));
      if (!Array.isArray(data.items)) throw new Error('The backend returned an unexpected response. Check the backend address and restart it.');
      setItems(current => before ? [...current, ...data.items.filter(item => !current.some(old => old.id === item.id))] : data.items);
      setCursor(data.next_before); setLegacy(false);
    } catch(e) { setError(e.message || 'Could not load local evidence.'); }
    finally { setLoading(false); }
  },[apiBase]);
  useEffect(()=>{load();},[load]);
  const groups=useMemo(()=>{
    const result=new Map();
    items.filter(item => (source === 'all' || (source === 'test' ? ['simulated','api_test'].includes(item.source) : ['model','adapter'].includes(item.source))) && [item.site_name,item.camera_name,item.zone_name,item.ppe_type].some(v => String(v || '').toLowerCase().includes(search.trim().toLowerCase()))).forEach(item=>{
      const key=`${item.site_id}:${item.zone_id ?? 'unassigned'}`;
      if(!result.has(key)) result.set(key,{key, site:item.site_name || 'Unknown site', zone:item.zone_name || 'Unassigned zone', dates:new Map(), count:0});
      const group=result.get(key), date=stamp(item.occurred_at);
      if(!group.dates.has(date.key)) group.dates.set(date.key,{...date,items:[]});
      group.dates.get(date.key).items.push({...item,time:date.time}); group.count++;
    });
    return [...result.values()].map(g=>({...g,dates:[...g.dates.values()].sort((a,b)=>b.key.localeCompare(a.key))}));
  },[items,search,source]);
  return <div className="evidence-page">
    <div className="evidence-hero"><div><span className="evidence-kicker"><Archive size={14}/> LOCAL EVIDENCE LIBRARY</span><h1>Database</h1><p>Browse recorded evidence, organised by worksite, zone and capture date.</p></div><div className="evidence-local"><span className="evidence-local-dot"/><div><b>Stored locally</b><small>Images are served from this backend</small></div></div></div>
    <div className="evidence-toolbar"><div className="evidence-search"><Search size={17}/><input aria-label="Search evidence" value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search site, zone, camera or equipment"/></div><label className="evidence-source"><span>Source</span><select value={source} onChange={e=>setSource(e.target.value)}><option value="all">All evidence</option><option value="model">Model & adapter</option><option value="test">Simulated & test</option></select></label><button className="btn secondary" disabled={loading} onClick={()=>load()}>Refresh</button></div>
    <div className="evidence-meta"><span>{items.length} loaded record{items.length===1?'':'s'}{cursor ? ' · more available' : ''}</span><span>Grouped by local date and time</span></div>
    {legacy && <div className="roi-warning" role="status"><b>Backend update needed.</b> Showing evidence from up to the latest 500 violation records. Pull the latest code and restart Flask to load the complete, paginated evidence library.</div>}
    {error && <div className="model-error" role="alert">{error} <button className="text-link" onClick={()=>load(cursor)}>Retry</button></div>}
    {!loading && !items.length && !error && !cursor && <div className="evidence-empty"><FolderOpen size={28}/><b>No evidence images yet</b><p>Images linked to saved events will appear here after capture.</p></div>}
    {items.length>0 && !groups.length && <div className="evidence-empty"><Search size={26}/><b>No matching evidence in loaded records</b><p>Try a different search or load more records.</p></div>}
    <div className="evidence-zone-grid">{groups.map(group=><section className="evidence-zone" key={group.key}>
      <div className="evidence-zone-head"><div className="evidence-zone-icon"><FolderOpen size={18}/></div><div><span>{group.site}</span><h2>{group.zone}</h2></div><b>{group.count} {group.count===1?'record':'records'}</b></div>
      {group.dates.map(day=><div className="evidence-day" key={day.key}><div className="evidence-day-title"><span>{day.day}</span><i/></div><div className="evidence-tiles">{day.items.map(item=><button key={item.id} className="evidence-tile" onClick={()=>onOpen(item.id)} aria-label={`Open evidence ${item.id} from ${group.zone}`}>
        <div className="evidence-image"><EvidenceImage item={item} base={base}/>{['simulated','api_test'].includes(item.source) && <span className="evidence-test-label">{item.source === 'simulated' ? 'SIMULATED' : 'TEST'}</span>}</div>
        <div className="evidence-tile-copy"><b>{item.ppe_type.replaceAll('_',' ')} <span>· #{item.id}</span></b><small><Camera size={12}/> {item.camera_name || 'Camera unavailable'}</small><small><Clock3 size={12}/> {item.time}</small></div>
      </button>)}</div></div>)}
    </section>)}</div>
    {loading && <p className="evidence-loading" role="status">Loading local evidence…</p>}
    {cursor && <div className="evidence-more"><button className="btn secondary" disabled={loading} onClick={()=>load(cursor)}>Load older evidence</button></div>}
  </div>;
}
