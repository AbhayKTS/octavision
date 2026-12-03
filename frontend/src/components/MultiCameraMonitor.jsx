import React, { useCallback, useEffect, useState } from 'react';

export default function MultiCameraMonitor({apiBase, cameras = [], sites = [], onConfigureZones}) {
  const [statuses, setStatuses] = useState([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(null);
  const [confidence, setConfidence] = useState(.25);
  const refresh = useCallback(async () => {
    try {
      const response = await fetch(`${apiBase}/cameras/monitor/status`);
      if (!response.ok) throw new Error('Could not get background monitoring status.');
      setStatuses(await response.json());
      setError('');
    } catch (e) { setStatuses([]); setError(e.message); }
  }, [apiBase]);
  useEffect(() => { refresh(); const timer = setInterval(refresh, 2000); return () => clearInterval(timer); }, [refresh]);
  const change = async (camera, action) => {
    setBusy(camera.id); setError('');
    try {
      const response = await fetch(`${apiBase}/cameras/${camera.id}/monitor/${action}`, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({confidence})});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Could not change camera monitoring.');
      await refresh();
    } catch (e) { setError(e.message); } finally { setBusy(null); }
  };
  const supported = cameras.filter(c => ['webcam','network','rpi'].includes(c.source_type));
  return <section className="panel multi-monitor">
    <div className="multi-heading"><div><span className="eyebrow">BACKGROUND MONITORING</span><h2>Multiple cameras</h2><p>Monitor each camera independently while the backend is running, even after leaving this page.</p></div><button className="btn secondary" onClick={onConfigureZones}>Configure zones</button></div>
    <label className="multi-confidence">Confidence for newly started cameras <input aria-label="Background camera confidence" type="range" min="0.05" max="0.9" step="0.05" value={confidence} onChange={e=>setConfidence(Number(e.target.value))} /> <strong>{Math.round(confidence*100)}%</strong></label>
    <p className="multi-note">Stop browser camera preview before starting the same physical webcam. Settings apply when each camera starts. Alerts use the existing 20-second camera/PPE cooldown; person tracking is not yet available.</p>
    {error && <div className="model-error" role="alert">{error}</div>}
    {!supported.length && <div className="detection-empty">Register a laptop webcam or a local HTTP/MJPEG camera under Sites &amp; Cameras.</div>}
    <div className="multi-camera-grid">{supported.map(camera => {
      const status = statuses.find(s => s.camera_id === camera.id);
      const running = Boolean(status?.running);
      const stopping = status?.state === 'stopping';
      const result = running && status?.state === 'monitoring' ? status.result : null;
      const entries = Object.entries(result?.counts || {}).filter(([key, value]) => !['uncertain','full_ppe'].includes(key) && value > 0);
      const site = sites.find(s => s.id === camera.site_id);
      return <article className="multi-camera-card" key={camera.id}>
        <div className="multi-camera-top"><div><h3>{camera.name}</h3><small>{site?.name || 'Worksite'} · {camera.source_type === 'network' ? 'Local network camera' : camera.source_type === 'rpi' ? 'Pi relay' : 'Laptop webcam'}</small></div><span className={`multi-state ${status?.state === 'monitoring' ? 'online' : ''}`}>{status?.state || 'stopped'}</span></div>
        {result && status?.last_inference_at ? <img className="multi-frame" src={`${apiBase}/cameras/${camera.id}/monitor/frame?v=${status.last_inference_at}`} alt={`Latest analysed frame from ${camera.name}`} /> : <div className="multi-placeholder">{running ? 'Waiting for a current analysed frame…' : 'Camera not monitoring'}</div>}
        <div className="multi-camera-details">
          {status?.evidence_warning && <p className="roi-warning" role="alert">{status.evidence_warning}</p>}
          {status?.error && <p className="roi-warning" role="status">{status.error}</p>}
          {result?.roi_warning && <p className="roi-warning">No enabled boundary is configured; the full frame is monitored.</p>}
          {result?.diagnostics?.raw_person_detections > 0 && result?.diagnostics?.persons_inside === 0 && result?.diagnostics?.active_zones > 0 && <p className="roi-warning">Person detected outside the active boundary. Check the green outline and the person’s feet.</p>}
          {result ? <div className="multi-counts">{entries.length ? entries.map(([label,n])=><span key={label} className={label.startsWith('no_') ? 'missing' : ''}>{n} {label.replaceAll('_',' ')}</span>) : <small>No supported detections in this frame. This does not confirm compliance.</small>}</div> : null}
          <small>{status?.last_inference_at && result ? `Last analysed: ${new Date(status.last_inference_at*1000).toLocaleTimeString()}` : 'No analysed frame yet'}</small>
          <div className="model-actions">{running || stopping ? <button className="btn secondary" disabled={busy === camera.id || stopping} onClick={()=>change(camera,'stop')}>{stopping ? 'Stopping…' : 'Stop monitoring'}</button> : <button className="btn primary" disabled={busy === camera.id} onClick={()=>change(camera,'start')}>Start monitoring</button>}</div>
        </div>
      </article>;
    })}</div>
  </section>;
}
