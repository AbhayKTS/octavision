import React, { useState } from 'react';
const PPE = ['helmet', 'vest', 'gloves', 'goggles', 'face_shield', 'respirator', 'chemical_suit', 'protective_boots'];
export function PPEChoices({ selected, onChange }) {
  return <div>{PPE.map(p => <label key={p} style={{display:'inline-block',margin:'0 12px 8px 0'}}><input type="checkbox" checked={selected.includes(p)} onChange={e => onChange(e.target.checked ? [...selected,p] : selected.filter(x => x !== p))} /> {p.replaceAll('_',' ')}</label>)}</div>;
}
export default function ROIEditor({ zone, apiBase, onSave, onCancel }) {
  const old = zone.geometry ? JSON.parse(zone.geometry) : null;
  const [mode,setMode] = useState(old?.type || 'rectangle');
  const [geometry,setGeometry] = useState(old);
  const [points,setPoints] = useState(old?.type === 'polygon' ? old.points : []);
  const [start,setStart] = useState(null);
  const [ratio,setRatio] = useState('16 / 9');
  const [ppe,setPpe] = useState(zone.required_ppe ? zone.required_ppe.split(',') : []);
  const [enabled,setEnabled] = useState(Boolean(zone.enabled));
  const [error,setError] = useState('');
  const point = e => {const r=e.currentTarget.getBoundingClientRect();return [Math.min(1,Math.max(0,(e.clientX-r.left)/r.width)),Math.min(1,Math.max(0,(e.clientY-r.top)/r.height))];};
  const down = e => {if(mode==='rectangle'){e.currentTarget.setPointerCapture(e.pointerId);setStart(point(e));} else {const next=[...points,point(e)];setPoints(next);setGeometry(next.length>=3 ? {type:'polygon',points:next}:null);}};
  const up = e => {if(mode!=='rectangle'||!start)return;const [x,y]=point(e);setGeometry({type:'rectangle',x:Math.min(start[0],x),y:Math.min(start[1],y),width:Math.abs(x-start[0]),height:Math.abs(y-start[1])});setStart(null);};
  async function save(){try{setError('');await onSave(zone.id,{geometry,enabled,required_ppe:ppe});}catch(e){setError(e.message);}}
  const shape=geometry?.type==='rectangle'?<rect x={geometry.x*100} y={geometry.y*100} width={geometry.width*100} height={geometry.height*100}/>:points.length?<polygon points={points.map(p=>p.map(n=>n*100).join(',')).join(' ')}/>:null;
  return <div className="panel form"><h2>Configure {zone.name}</h2><p>Draw a rectangle or click polygon corners on the camera frame.</p>
    <select value={mode} onChange={e=>{setMode(e.target.value);setGeometry(null);setPoints([]);}}><option value="rectangle">Rectangle</option><option value="polygon">Polygon</option></select>
    <div style={{position:'relative',maxWidth:720,margin:'12px 0',background:'#182331',aspectRatio:ratio}}>
      {zone.camera_id && <img alt="Camera preview" src={`${apiBase}/cameras/${zone.camera_id}/stream`} onLoad={e=>{if(e.target.naturalWidth&&e.target.naturalHeight)setRatio(`${e.target.naturalWidth} / ${e.target.naturalHeight}`);}} style={{width:'100%',height:'100%'}}/>}
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" onPointerDown={down} onPointerUp={up} style={{position:'absolute',inset:0,width:'100%',height:'100%',touchAction:'none',cursor:'crosshair'}}><g fill="rgba(50,200,120,.25)" stroke="#38e58c" strokeWidth=".5">{shape}</g></svg>
    </div><p>Unavailable cameras show a blank canvas. Confirm the camera frame before saving.</p>
    <button type="button" onClick={()=>{setGeometry(null);setPoints([]);}}>Reset</button><label style={{marginLeft:16}}><input type="checkbox" checked={enabled} onChange={e=>setEnabled(e.target.checked)}/> Enabled</label>
    <h3>Zone PPE requirements</h3><PPEChoices selected={ppe} onChange={setPpe}/>{error&&<p role="alert">{error}</p>}
    <div className="form-actions"><button type="button" className="btn primary" onClick={save} disabled={!geometry}>Save boundary</button><button type="button" className="btn" onClick={onCancel}>Cancel</button></div>
  </div>;
}
