import React, { useEffect, useRef, useState } from 'react';

const PPE = ['helmet', 'vest', 'gloves', 'goggles', 'face_shield', 'respirator', 'chemical_suit', 'protective_boots'];

export function PPEChoices({ selected, onChange }) {
  return <div className="ppe-choices">{PPE.map(p => <label className={`ppe-choice ${selected.includes(p) ? 'is-selected' : ''}`} key={p}>
    <input type="checkbox" checked={selected.includes(p)} onChange={e => onChange(e.target.checked ? [...selected, p] : selected.filter(x => x !== p))} />
    <span>{p.replaceAll('_', ' ')}</span>
  </label>)}</div>;
}

export default function ROIEditor({ zone, cameras = [], apiBase, onSave, onCancel, onAddWebcam }) {
  const old = zone.geometry ? JSON.parse(zone.geometry) : null;
  const [mode, setMode] = useState(old?.type || 'rectangle');
  const [geometry, setGeometry] = useState(old);
  const [points, setPoints] = useState(old?.type === 'polygon' ? old.points : []);
  const [start, setStart] = useState(null);
  const [ratio, setRatio] = useState('16 / 9');
  const [cameraId, setCameraId] = useState(zone.camera_id ? String(zone.camera_id) : '');
  const camera = cameras.find(c => String(c.id) === cameraId && String(c.site_id) === String(zone.site_id));
  const [preview, setPreview] = useState('idle');
  const [previewMessage, setPreviewMessage] = useState('');
  const [networkTick, setNetworkTick] = useState(0);
  useEffect(() => { const id = setInterval(() => setNetworkTick(Date.now()), 2000); return () => clearInterval(id); }, []);
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const previewRequestRef = useRef(0);
  const stopPreview = () => {
    previewRequestRef.current += 1;
    streamRef.current?.getTracks().forEach(track => track.stop());
    streamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
  };
  useEffect(() => () => stopPreview(), []);
  useEffect(() => {
    stopPreview();
    setPreview(['rpi','network'].includes(camera?.source_type) ? 'loading' : 'idle');
    setPreviewMessage('');
  }, [cameraId, camera?.source_type]);
  async function startWebcam() {
    if (!navigator.mediaDevices?.getUserMedia) {
      setPreview('unavailable');
      setPreviewMessage('Webcam access requires localhost or HTTPS and a supported browser.');
      return;
    }
    stopPreview();
    const request = previewRequestRef.current;
    setPreview('loading');
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
      if (request !== previewRequestRef.current) { stream.getTracks().forEach(track => track.stop()); return; }
      streamRef.current = stream;
      if (videoRef.current) { videoRef.current.srcObject = stream; await videoRef.current.play(); }
    } catch (err) {
      if (request === previewRequestRef.current) {
        stopPreview();
        setPreview('unavailable');
        setPreviewMessage(err.name === 'NotAllowedError' ? 'Camera permission denied. Allow camera access in your browser and try again.' : 'Could not start the webcam. Check that it is connected and not in use by another app.');
      }
    }
  }
  const [ppe, setPpe] = useState(zone.required_ppe ? zone.required_ppe.split(',') : []);
  const [enabled, setEnabled] = useState(Boolean(zone.enabled));
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [addingCamera, setAddingCamera] = useState(false);
  const point = e => { const r = e.currentTarget.getBoundingClientRect(); return [Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))]; };
  const rectangle = (a, b) => ({ type: 'rectangle', x: Math.min(a[0], b[0]), y: Math.min(a[1], b[1]), width: Math.abs(b[0] - a[0]), height: Math.abs(b[1] - a[1]) });
  const down = e => {
    if (mode === 'rectangle') { e.currentTarget.setPointerCapture(e.pointerId); const p = point(e); setStart(p); setGeometry(rectangle(p, p)); }
    else { const next = [...points, point(e)]; setPoints(next); setGeometry(next.length >= 3 ? { type: 'polygon', points: next } : null); }
  };
  const move = e => { if (mode === 'rectangle' && start) setGeometry(rectangle(start, point(e))); };
  const up = e => { if (mode === 'rectangle' && start) { setGeometry(rectangle(start, point(e))); setStart(null); } };
  const reset = () => { setGeometry(null); setPoints([]); setError(''); };
  const undo = () => { const next = points.slice(0, -1); setPoints(next); setGeometry(next.length >= 3 ? { type: 'polygon', points: next } : null); };
  async function addWebcam() {
    setAddingCamera(true); setError('');
    try { const added = await onAddWebcam(zone.site_id); setCameraId(String(added.id)); reset(); }
    catch (e) { setError(e.message); }
    finally { setAddingCamera(false); }
  }
  async function save() {
    setSaving(true); setError('');
    try { await onSave(zone.id, { geometry, enabled, required_ppe: ppe, camera_id: Number(cameraId) }); }
    catch (e) {
      setError(e.message === 'Unknown configuration field.'
        ? 'The backend is out of date. Pull the latest code and restart Flask, then try saving again. Your boundary has not been saved.'
        : e.message);
    }
    finally { setSaving(false); }
  }
  const shape = geometry?.type === 'rectangle' ? <rect x={geometry.x * 100} y={geometry.y * 100} width={geometry.width * 100} height={geometry.height * 100} /> : points.length ? <polygon points={points.map(p => p.map(n => n * 100).join(',')).join(' ')} /> : null;
  const canSave = camera && geometry && (geometry.type !== 'rectangle' || (geometry.width > 0 && geometry.height > 0));
  return <section className="panel roi-editor" aria-labelledby="roi-editor-title">
    <div className="roi-heading"><div><span className="eyebrow">ZONE CONFIGURATION</span><h2 id="roi-editor-title">Configure {zone.name}</h2><p>Define the monitored area and its required equipment.</p></div><button type="button" className="btn secondary" onClick={onCancel}>Close</button></div>
    <div className="roi-toolbar"><label htmlFor="zone-camera">Camera for this boundary</label><select id="zone-camera" value={cameraId} onChange={e => { setCameraId(e.target.value); reset(); }}><option value="">Select a camera</option>{cameras.filter(c => String(c.site_id) === String(zone.site_id)).map(c => <option key={c.id} value={c.id}>{c.name} ({c.source_type})</option>)}</select>{camera?.source_type === 'webcam' && <button type="button" className="btn secondary" onClick={startWebcam}>Start webcam preview</button>}</div>
    {!cameras.some(c => String(c.site_id) === String(zone.site_id)) && <div className="roi-warning">No camera is registered for this site. Add a webcam here or register another source in Sites &amp; Cameras. <button type="button" className="btn secondary" disabled={addingCamera} onClick={addWebcam}>{addingCamera ? 'Adding…' : 'Add laptop webcam'}</button></div>}
    {camera?.source_type === 'simulated' && <p className="roi-warning">This is a simulated camera and has no live feed. Register or select a webcam in Sites &amp; Cameras.</p>}
    {['network','rpi'].includes(camera?.source_type) && <p className="roi-warning">Start this camera in Multiple cameras before configuring its boundary. Preview uses its latest analysed frame.</p>}
    {camera?.source_type === 'rtsp' && <p className="roi-warning">RTSP preview is not supported here yet. Select a supported camera.</p>}
    <div className="roi-toolbar"><label htmlFor="boundary-type">Boundary shape</label><select id="boundary-type" value={mode} onChange={e => { setMode(e.target.value); reset(); }}><option value="rectangle">Rectangle</option><option value="polygon">Polygon</option></select><span>{mode === 'rectangle' ? 'Drag across the frame to draw' : 'Click at least 3 corners'}</span></div>
    <div className="roi-canvas" style={{ aspectRatio: ratio }}>
      {['network','rpi'].includes(camera?.source_type) && <img alt="Live camera preview" src={`${apiBase}/cameras/${camera.id}/monitor/frame?v=${networkTick}`} onError={() => setPreview('unavailable')} onLoad={e => {setPreview('ready'); if (e.target.naturalWidth && e.target.naturalHeight) setRatio(`${e.target.naturalWidth} / ${e.target.naturalHeight}`);}} />}
      {camera?.source_type === 'webcam' && <video ref={videoRef} autoPlay muted playsInline onLoadedMetadata={e => { if (e.target.videoWidth && e.target.videoHeight) { setRatio(`${e.target.videoWidth} / ${e.target.videoHeight}`); setPreview('ready'); } }} />}
      {preview !== 'ready' && <div className="roi-placeholder">{preview === 'loading' ? 'Connecting to camera…' : camera?.source_type === 'webcam' ? 'Start webcam preview above' : 'Camera preview unavailable'}</div>}
      <svg aria-label="Boundary drawing area" viewBox="0 0 100 100" preserveAspectRatio="none" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={() => setStart(null)}><g fill="rgba(50,200,120,.25)" stroke="#38e58c" strokeWidth=".5">{shape}</g>{mode === 'polygon' && points.map((p, i) => <circle key={i} cx={p[0] * 100} cy={p[1] * 100} r=".8" fill="#fff" />)}</svg>
    </div>
    {preview !== 'ready' && <p className="roi-warning" role="status">{previewMessage || 'The live frame is unavailable. Confirm the camera view and boundary before using this zone.'}</p>}
    <div className="roi-actions"><button type="button" className="btn secondary" onClick={reset}>Reset boundary</button>{mode === 'polygon' && <button type="button" className="btn secondary" onClick={undo} disabled={!points.length}>Undo last point</button>}<label className="roi-enabled"><input type="checkbox" checked={enabled} onChange={e => setEnabled(e.target.checked)} /> Zone enabled</label></div>
    <div className="roi-policy"><h3>Required equipment</h3><p>These requirements apply to people inside this zone.</p><PPEChoices selected={ppe} onChange={setPpe} /></div>
    {error && <p className="roi-warning" role="alert">{error}</p>}
    <div className="form-actions"><button type="button" className="btn secondary" onClick={onCancel}>Cancel</button><button type="button" className="btn primary" onClick={save} disabled={!canSave || saving}>{saving ? 'Saving…' : 'Save zone settings'}</button></div>
  </section>;
}
