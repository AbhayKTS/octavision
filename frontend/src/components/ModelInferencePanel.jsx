import { HardHat, Shirt, Hand, Glasses, Shield, Wind, Footprints, UserRound, AlertTriangle } from 'lucide-react';
import React, { useEffect, useRef, useState } from 'react';

const BOX_COLORS = {
  helmet: '#36b37e',
  vest: '#2f80ed',
  gloves: '#10b981',
  boots: '#8b5cf6',
  goggles: '#06b6d4',
  no_helmet: '#eb5757',
  no_vest: '#f2994a',
  no_gloves: '#ec4899',
  no_boots: '#f43f5e',
  no_goggle: '#e11d48',
  person: '#38bdf8',
};

function boxColor(label) {
  return BOX_COLORS[label] || '#9aa4b3';
}

function drawOverlay(canvas, detections, imageSize, zones = []) {
  const ctx = canvas.getContext('2d');
  const width = canvas.width;
  const height = canvas.height;
  ctx.clearRect(0, 0, width, height);
  if (!imageSize?.width || !imageSize?.height) return;
  const sx = width / imageSize.width;
  const sy = height / imageSize.height;

  const scale = Math.max(1, width / 800);
  ctx.lineWidth = Math.max(2, Math.round(2 * scale));
  const fontSize = Math.max(11, Math.round(12 * scale));
  ctx.font = `bold ${fontSize}px Inter, DM Sans, sans-serif`;

  zones.forEach(({ geometry }) => {
    if (!geometry) return;
    ctx.save();
    ctx.strokeStyle = '#38e58c';
    ctx.lineWidth = Math.max(2, Math.round(2 * scale));
    ctx.setLineDash([8 * scale, 5 * scale]);
    ctx.beginPath();
    if (geometry.type === 'rectangle') {
      ctx.rect(geometry.x * width, geometry.y * height, geometry.width * width, geometry.height * height);
    } else if (geometry.type === 'polygon' && geometry.points?.length) {
      geometry.points.forEach(([x, y], i) => i ? ctx.lineTo(x * width, y * height) : ctx.moveTo(x * width, y * height));
      ctx.closePath();
    }
    ctx.stroke();
    ctx.restore();
  });

  detections.forEach((det) => {
    const { x1, y1, x2, y2 } = det.bbox;
    const color = boxColor(det.normalized_label);
    const px = x1 * sx;
    const py = y1 * sy;
    const pw = Math.max((x2 - x1) * sx, 2);
    const ph = Math.max((y2 - y1) * sy, 2);
    const labelText = (det.normalized_label || det.class_name || '').replace('_', ' ');
    const title = `${labelText} ${(det.confidence * 100).toFixed(1)}%`;

    ctx.strokeStyle = color;
    ctx.strokeRect(px, py, pw, ph);

    const textWidth = ctx.measureText(title).width + 8;
    const badgeHeight = fontSize + 6;
    const textY = py > badgeHeight + 2 ? py - badgeHeight : py + 2;

    ctx.fillStyle = color;
    ctx.fillRect(px, textY, textWidth, badgeHeight);
    ctx.fillStyle = '#ffffff';
    ctx.fillText(title, px + 4, textY + fontSize - 1);
  });
}

/* ── SVG Icons ──────────────────────────────────────────────────── */
function HardHatIcon({ size = 18 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M2 18h20v2H2z" /><path d="M12 2a9 9 0 0 1 9 9H3a9 9 0 0 1 9-9z" />
    </svg>
  );
}
function VestIcon({ size = 18 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M4 2l4 5v15H4V2z" /><path d="M20 2l-4 5v15h4V2z" /><path d="M8 7l4-5 4 5" />
    </svg>
  );
}
function NoHelmetIcon({ size = 18 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="12" cy="12" r="10" /><line x1="4.93" y1="4.93" x2="19.07" y2="19.07" />
    </svg>
  );
}
function NoVestIcon({ size = 18 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
      <line x1="12" y1="9" x2="12" y2="13" /><line x1="12" y1="17" x2="12.01" y2="17" />
    </svg>
  );
}
function PersonIcon({ size = 18 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" />
      <circle cx="12" cy="7" r="4" />
    </svg>
  );
}
function CameraOffIcon({ size = 22 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
      <path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z" />
      <circle cx="12" cy="13" r="4" />
    </svg>
  );
}
function UploadIcon({ size = 28 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
      <polyline points="16 16 12 12 8 16" /><line x1="12" y1="12" x2="12" y2="21" />
      <path d="M20.39 18.39A5 5 0 0 0 18 9h-1.26A8 8 0 1 0 3 16.3" />
    </svg>
  );
}
function FileIcon({ size = 12 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M13 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z" />
      <polyline points="13 2 13 9 20 9" />
    </svg>
  );
}
function AlertTriIcon({ size = 18 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
      <line x1="12" y1="9" x2="12" y2="13" /><line x1="12" y1="17" x2="12.01" y2="17" />
    </svg>
  );
}
function XIcon({ size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round">
      <line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" />
    </svg>
  );
}
function ClockIcon({ size = 12 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="12" cy="12" r="10" /><polyline points="12 6 12 12 16 14" />
    </svg>
  );
}
function CamIcon({ size = 12 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M23 7l-7 5 7 5V7z" /><rect x="1" y="5" width="15" height="14" rx="2" />
    </svg>
  );
}

/* Show actual detections only; an absent tile is not proof of compliance. */
const EQUIPMENT_ICONS = { person: UserRound, helmet: HardHat, vest: Shirt, gloves: Hand, goggles: Glasses, face_shield: Shield, respirator: Wind, chemical_suit: Shirt, protective_boots: Footprints };
function DetectionCards({ result, emptyMessage }) {
  if (!result) return <div className="detection-empty">{emptyMessage}</div>;
  const entries = Object.entries(result.counts || {}).filter(([key, value]) => key !== 'full_ppe' && key !== 'uncertain' && typeof value === 'number' && value > 0);
  if (!entries.length) return <div className="detection-empty">No supported detections in this frame. This does not confirm compliance.</div>;
  return <div className="detection-results" aria-label="Current detections">{entries.map(([key, value]) => {
    const missing = key.startsWith('no_');
    const type = missing ? key.slice(3) : key;
    const Icon = EQUIPMENT_ICONS[type] || Shield;
    const label = type === 'person' ? (value === 1 ? 'person' : 'people') : type.replaceAll('_', ' ');
    return <div className={`detection-card ${missing ? 'missing' : ''}`} key={key}>
      <span className="detection-card-icon"><Icon size={19} /></span>
      <div><strong>{value} {missing ? 'no ' : ''}{label}</strong><small>{missing ? 'Missing-PPE class detected' : 'Detected'}</small></div>
      {missing && <AlertTriangle className="detection-alert" size={16} aria-hidden="true" />}
    </div>;
  })}</div>;
}

/* ── Radar Placeholder ──────────────────────────────────────────── */
function RadarPlaceholder({ isRpi, piOnline }) {
  return (
    <div className="radar-placeholder">
      <div className="radar-rings">
        <div className="radar-ring" /><div className="radar-ring" /><div className="radar-ring" />
        <div className="radar-icon"><CamIcon size={20} /></div>
      </div>
      <p>
        <strong>{isRpi ? 'Raspberry Pi 5 Relay Stream' : 'Camera is offline.'}</strong><br />
        {isRpi
          ? (piOnline ? 'Physical Pi 5 relay online (172.20.10.7:8001). Press "Start camera" to view feed.' : 'Connecting to Raspberry Pi 5 (172.20.10.7:8001)...')
          : 'Press "Start camera" to begin stream.'}
      </p>
    </div>
  );
}

/* ── Violation Banner ───────────────────────────────────────────── */
function ViolationBanner({ violation, onClose }) {
  const ppeLabel = violation.ppe_type === 'helmet' ? 'Helmet Not Detected' : 'Safety Vest Missing';
  const time = new Date(violation.occurred_at).toLocaleTimeString();
  const camName = violation.camera_name || `Camera #${violation.camera_id}`;
  return (
    <div className="violation-banner">
      <div className="violation-banner-icon"><AlertTriIcon size={18} /></div>
      <div className="violation-banner-body">
        <div className="violation-banner-title">LIVE MONITORING · VIOLATION DETECTED</div>
        <div className="violation-banner-type">PPE VIOLATION — {ppeLabel}</div>
        <div className="violation-banner-meta">
          <span><CamIcon /> {camName} · Live Detection</span>
          <span><ClockIcon /> Violation time {time}</span>
          <span className="violation-banner-status">Unresolved</span>
        </div>
      </div>
      <button className="violation-banner-close" onClick={onClose} title="Dismiss"><XIcon size={14} /></button>
    </div>
  );
}

/* ── Main Component ─────────────────────────────────────────────── */
export default function ModelInferencePanel({
  apiBase,
  sites = [],
  cams = [],
  zones = [],
  onAddWebcam,
  onConfigureZones,
  onViolationDetected,
}) {
  const [selectedSiteId, setSelectedSiteId] = useState('');
  const siteType = sites.find((site) => String(site.id) === String(selectedSiteId))?.site_type || 'construction';
  const [selectedCamId, setSelectedCamId] = useState('');
  const [addingWebcam, setAddingWebcam] = useState(false);
  const [confidence, setConfidence] = useState(0.25);
  const confidenceRef = useRef(0.25);

  const [modelStatus, setModelStatus] = useState(null);
  const [statusError, setStatusError] = useState('');

  const [selectedFile, setSelectedFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState('');
  const [uploadBusy, setUploadBusy] = useState(false);
  const [uploadError, setUploadError] = useState('');
  const [uploadResult, setUploadResult] = useState(null);
  const [dragOver, setDragOver] = useState(false);

  const [liveEnabled, setLiveEnabled] = useState(false);
  const [liveBusy, setLiveBusy] = useState(false);
  const [liveError, setLiveError] = useState('');
  const [liveResult, setLiveResult] = useState(null);
  const [liveRunning, setLiveRunning] = useState(false);

  // Violation banner state
  const [liveViolation, setLiveViolation] = useState(null);
  const bannerTimerRef = useRef(null);

  const fileInputRef = useRef(null);
  const videoRef = useRef(null);
  const rpiImgRef = useRef(null);
  const overlayRef = useRef(null);
  const captureRef = useRef(null);
  const streamRef = useRef(null);
  const loopRef = useRef(false);
  const loopGenerationRef = useRef(0);

  // Raspberry Pi status
  const [piStatus, setPiStatus] = useState({ online: false, fps: 0, resolution: null });
  const activeSiteCams = cams.filter((c) => String(c.site_id) === String(selectedSiteId));
  const activeCam = cams.find((c) => String(c.id) === String(selectedCamId));
  const isRpi = activeCam?.source_type === 'rpi';

  // Poll Pi status when an RPi camera is selected
  useEffect(() => {
    let alive = true;
    if (!isRpi) return;

    function checkStatus() {
      fetch(`${apiBase}/cameras/pi-status`)
        .then((r) => r.json())
        .then((data) => {
          if (alive && data.ok) {
            setPiStatus({
              online: Boolean(data.online),
              fps: data.worker?.fps || 0,
              resolution: data.worker?.resolution || null,
            });
          }
        })
        .catch(() => {
          if (alive) setPiStatus((prev) => ({ ...prev, online: false }));
        });
    }

    checkStatus();
    const interval = setInterval(checkStatus, 4000);
    return () => {
      alive = false;
      clearInterval(interval);
    };
  }, [apiBase, isRpi, selectedCamId]);

  // Sync selected site and camera from props
  useEffect(() => {
    if (!selectedSiteId && sites.length > 0) {
      setSelectedSiteId(String(sites[0].id));
    }
  }, [sites, selectedSiteId]);

  useEffect(() => {
    const siteCams = cams.filter((c) => String(c.site_id) === String(selectedSiteId));
    if (siteCams.length > 0) {
      if (!selectedCamId || !siteCams.some((c) => String(c.id) === String(selectedCamId))) {
        setSelectedCamId(String(siteCams[0].id));
      }
    } else {
      setSelectedCamId('');
    }
  }, [cams, selectedSiteId, selectedCamId]);

  // Stop stale streams when selection or the selected source configuration changes.
  const cameraKey = activeCam ? `${activeCam.id}|${activeCam.source_type}|${activeCam.source_url || ''}` : '';
  const prevCamKeyRef = useRef(cameraKey);
  useEffect(() => {
    if (prevCamKeyRef.current && prevCamKeyRef.current !== cameraKey) stopCamera();
    prevCamKeyRef.current = cameraKey;
  }, [cameraKey]);

  /* fetch model status */
  useEffect(() => {
    let alive = true;
    fetch(`${apiBase}/model/status?site_type=${encodeURIComponent(siteType)}`)
      .then(async (res) => {
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
        if (alive) {
          setModelStatus(data);
          setStatusError('');
        }
      })
      .catch((err) => {
        if (alive) setStatusError(err.message);
      });
    return () => {
      alive = false;
    };
  }, [apiBase, siteType]);

  useEffect(() => () => { if (previewUrl) URL.revokeObjectURL(previewUrl); }, [previewUrl]);
  useEffect(() => () => {
    loopRef.current = false;
    loopGenerationRef.current += 1;
    if (streamRef.current) streamRef.current.getTracks().forEach((track) => track.stop());
    if (bannerTimerRef.current) clearTimeout(bannerTimerRef.current);
  }, []);


  /* ── show violation banner with auto-dismiss ── */
  function showViolation(v) {
    setLiveViolation(v);
    if (bannerTimerRef.current) clearTimeout(bannerTimerRef.current);
    bannerTimerRef.current = setTimeout(() => setLiveViolation(null), 9000);
  }

  /* ── file helpers ── */
  function pickFile(file) {
    if (!file) return;
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setSelectedFile(file);
    setPreviewUrl(URL.createObjectURL(file));
    setUploadResult(null);
    setUploadError('');
  }

  function handleDrop(e) {
    e.preventDefault();
    setDragOver(false);
    const file = e.dataTransfer.files?.[0];
    if (file && file.type.startsWith('image/')) pickFile(file);
  }

  /* ── image inference ── */
  async function inferUploadedImage() {
    if (!selectedFile) {
      setUploadError('Choose an image first.');
      return;
    }
    setUploadBusy(true);
    setUploadError('');
    try {
      const formData = new FormData();
      formData.append('file', selectedFile);
      formData.append('site_type', siteType);
      formData.append('confidence', String(confidenceRef.current));
      formData.append('iou', '0.45');
      const response = await fetch(`${apiBase}/model/infer`, { method: 'POST', body: formData });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
      setUploadResult(data);
    } catch (err) {
      setUploadError(err.message || 'Inference failed.');
    } finally {
      setUploadBusy(false);
    }
  }

  /* ── camera stream controls ── */
  async function startCamera() {
    if (!selectedSiteId || !activeCam || String(activeCam.site_id) !== String(selectedSiteId)) {
      setLiveError('Select a camera registered to this site first.');
      return;
    }
    if (['rtsp', 'network'].includes(activeCam.source_type)) {
      setLiveError('Use the Multiple cameras panel above for local network camera monitoring. RTSP is not supported.');
      return;
    }
    if (isRpi) {
      // Connect to Raspberry Pi 5 MJPEG relay stream - no browser webcam access needed
      setLiveEnabled(true);
      setLiveError('');
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
      streamRef.current = stream;
      videoRef.current.srcObject = stream;
      await videoRef.current.play();
      setLiveEnabled(true);
      setLiveError('');
    } catch (err) {
      setLiveError(err.message || 'Unable to access camera.');
    }
  }

  async function addWebcamForSite() {
    if (!selectedSiteId || !onAddWebcam) return;
    setAddingWebcam(true);
    setLiveError('');
    try {
      const camera = await onAddWebcam(Number(selectedSiteId));
      setSelectedCamId(String(camera.id));
    } catch (err) {
      setLiveError(err.message || 'Could not add webcam.');
    } finally {
      setAddingWebcam(false);
    }
  }

  function stopCamera() {
    loopRef.current = false;
    loopGenerationRef.current += 1;
    setLiveBusy(false);
    setLiveError('');
    setLiveRunning(false);
    setLiveResult(null);
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    if (videoRef.current) videoRef.current.srcObject = null;
    if (overlayRef.current) {
      overlayRef.current.getContext('2d').clearRect(0, 0, overlayRef.current.width, overlayRef.current.height);
    }
    setLiveEnabled(false);
  }

  /* ── live frame inference loop ── */
  async function inferLiveFrame(generation) {
    const overlay = overlayRef.current;
    if (!overlay) return;

    setLiveBusy(true);
    try {
      let data;
      if (isRpi) {
        // Stream directly from Raspberry Pi 5 - backend processes latest frame with zero lag
        const response = await fetch(`${apiBase}/model/infer`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            source: 'rpi',
            camera_id: Number(selectedCamId),
            site_type: siteType,
            confidence: confidenceRef.current,
            iou: 0.45,
          }),
        });
        data = await response.json();
        if (!loopRef.current || generation !== loopGenerationRef.current) return;
        if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);

        const imgWidth = data.image?.width || 640;
        const imgHeight = data.image?.height || 480;
        overlay.width = imgWidth;
        overlay.height = imgHeight;
        drawOverlay(overlay, data.detections || [], data.image || { width: imgWidth, height: imgHeight }, data.zones);
      } else {
        // Local webcam capture
        const video = videoRef.current;
        const capture = captureRef.current;
        if (!video || !capture || video.videoWidth === 0 || video.videoHeight === 0) return;

        capture.width = video.videoWidth;
        capture.height = video.videoHeight;
        capture.getContext('2d').drawImage(video, 0, 0, capture.width, capture.height);
        const imageData = capture.toDataURL('image/jpeg', 0.75);

        const response = await fetch(`${apiBase}/model/infer`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            image_data: imageData,
            camera_id: Number(selectedCamId) || null,
            site_type: siteType,
            confidence: confidenceRef.current,
            iou: 0.45,
          }),
        });
        data = await response.json();
        if (!loopRef.current || generation !== loopGenerationRef.current) return;
        if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);

        overlay.width = video.videoWidth;
        overlay.height = video.videoHeight;
        drawOverlay(overlay, data.detections || [], data.image || { width: video.videoWidth, height: video.videoHeight }, data.zones);


      }

      setLiveResult(data);
      setLiveError(data.roi_warning ? 'No enabled boundary is configured for this camera; the full frame is monitored.' : '');

      // If violation was recorded by backend, display banner and trigger alert sound
      if (data.recorded_violations && data.recorded_violations.length > 0) {
        const v = data.recorded_violations[0].violation;
        if (v) {
          showViolation(v);
          if (onViolationDetected) onViolationDetected(v);
        }
      }
    } catch (err) {
      if (generation !== loopGenerationRef.current) return;
      setLiveError(err.message || 'Live detection failed.');
      loopRef.current = false;
      setLiveRunning(false);
    } finally {
      if (generation === loopGenerationRef.current) setLiveBusy(false);
    }
  }

  function runLoop(generation) {
    if (!loopRef.current || generation !== loopGenerationRef.current) return;
    inferLiveFrame(generation).finally(() => {
      if (loopRef.current && generation === loopGenerationRef.current) window.setTimeout(() => runLoop(generation), 850);
    });
  }

  function startLiveDetection() {
    if (!liveEnabled) return;
    if (!selectedSiteId || !selectedCamId) { setLiveError('Select a site and its camera before starting detection.'); return; }
    loopRef.current = true;
    const generation = ++loopGenerationRef.current;
    setLiveRunning(true);
    runLoop(generation);
  }

  function stopLiveDetection() {
    loopRef.current = false;
    loopGenerationRef.current += 1;
    setLiveBusy(false);
    setLiveRunning(false);
  }

  return (
    <div className="model-grid">
      {/* ── Image PPE Detection ── */}
      <section className="panel model-panel">
        <div className="panel-title">
          <div>
            <h2>Static image PPE analysis</h2>
            <p>Detect PPE classes supported by the selected site model. An unseen item is not automatically a violation.</p>
          </div>
        </div>

        <div className="model-actions">
          <label className="field model-site-field">
            <span>Site model</span>
            <strong>BuildVision v0.3 · site policy: {siteType}</strong>
          </label>
        </div>

        <div className="model-confidence-control">
          <label htmlFor="model-confidence"><strong>Detection confidence</strong><span>{Math.round(confidence * 100)}%</span></label>
          <input id="model-confidence" type="range" min="0.05" max="0.90" step="0.05" value={confidence} onChange={(event) => { const next = Number(event.target.value); confidenceRef.current = next; setConfidence(next); }} />
          <small>Lower values may find more objects but can also increase false detections. Validate changes against representative footage before relying on alerts.</small>
        </div>

        <div className={`model-status-row${statusError ? ' err' : ''}`}>
          <span className={modelStatus?.ready ? 'status-ok' : 'status-bad'}>
            {modelStatus?.ready ? 'Model connected' : 'Model not ready'}
          </span>
          <small>{modelStatus?.error || modelStatus?.weights_path || statusError || 'No weights configured yet.'}</small>
          {modelStatus?.ready && <small>Shared construction-trained model for all sites. Unsupported PPE remains unverified; chemical and mining suitability is not established.</small>}
          {modelStatus?.capabilities && <small>Model classes: {Object.entries(modelStatus.capabilities).map(([ppe, support]) => `${ppe}: ${support.present ? 'present' : 'not supported'} / ${support.missing ? 'missing supported' : 'missing not supported'}`).join(' · ')}</small>}
        </div>

        <div
          className={`drag-zone${dragOver ? ' over' : ''}`}
          onClick={() => fileInputRef.current?.click()}
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={handleDrop}
        >
          <UploadIcon size={28} />
          <p>Drag-drop or click to pick an image</p>
          <small>PNG, JPG — max recommended 4 MB</small>
          <input
            ref={fileInputRef}
            type="file"
            accept="image/png,image/jpeg,image/jpg"
            onClick={(e) => e.stopPropagation()}
            onChange={(e) => pickFile(e.target.files?.[0])}
          />
        </div>

        {selectedFile && (
          <div style={{ marginBottom: 10 }}>
            <span className="drag-filename">
              <FileIcon /> {selectedFile.name}
            </span>
          </div>
        )}

        <div className="model-actions">
          <button className="btn primary" disabled={!selectedFile || uploadBusy} onClick={inferUploadedImage}>
            {uploadBusy ? 'Detecting…' : 'Run PPE detection'}
          </button>
        </div>

        {uploadError && <div className="model-error">{uploadError}</div>}

        {previewUrl && (
          <div className="upload-stage">
            <div className="upload-media-wrap">
              <img src={previewUrl} alt="Upload preview" className="upload-preview" />
              {uploadResult?.detections?.map((det, idx) => {
                const w = uploadResult?.image?.width || 1;
                const h = uploadResult?.image?.height || 1;
                const topPct = (det.bbox.y1 / h) * 100;
                const isNearTop = topPct < 7;
                const label = (det.normalized_label || det.class_name || '').replace('_', ' ');
                return (
                  <div
                    key={`${det.class_name}-${idx}`}
                    className="upload-box"
                    style={{
                      left: `${(det.bbox.x1 / w) * 100}%`,
                      top: `${topPct}%`,
                      width: `${((det.bbox.x2 - det.bbox.x1) / w) * 100}%`,
                      height: `${((det.bbox.y2 - det.bbox.y1) / h) * 100}%`,
                      borderColor: boxColor(det.normalized_label),
                    }}
                  >
                    <span
                      style={{
                        background: boxColor(det.normalized_label),
                        top: isNearTop ? '2px' : '-22px',
                      }}
                    >
                      {label} {(det.confidence * 100).toFixed(1)}%
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        <DetectionCards result={uploadResult} emptyMessage="Run image analysis to see detections here." />
      </section>

      {/* ── Live Camera Detection ── */}
      <section className="panel model-panel">
        <div className="panel-title">
          <div>
            <h2>Live camera detection & evidence capture</h2>
            <p>Continuous AI monitoring with automatic screenshot capture and duplicate suppression.</p>
          </div>
        </div>

        {/* Camera and site picker */}
        <div className="form-grid" style={{ marginBottom: 12 }}>
          <label className="field">
            <span>Worksite</span>
            <select disabled={liveRunning} value={selectedSiteId} onChange={(e) => setSelectedSiteId(e.target.value)}>
              {sites.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Camera source</span>
            <select disabled={liveRunning || !activeSiteCams.length} value={selectedCamId} onChange={(e) => setSelectedCamId(e.target.value)}>
              {!activeSiteCams.length && <option value="">No cameras registered for this site</option>}
              {activeSiteCams.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} {c.source_type === 'rpi' ? '— (Raspberry Pi 5)' : ''}
                </option>
              ))}
            </select>
          </label>
        </div>

        {!activeSiteCams.length && selectedSiteId && <div className="roi-warning">No camera is registered for this site. Cameras and boundaries belong to a specific site. <button type="button" className="btn secondary" onClick={addWebcamForSite} disabled={addingWebcam}>{addingWebcam ? 'Adding…' : 'Add laptop webcam to this site'}</button></div>}
        {activeCam?.source_type === 'simulated' && <p className="roi-warning">This is a demo camera entry; starting it uses your browser webcam. Select a registered webcam for real monitoring.</p>}
        {activeCam?.source_type === 'network' && <p className="roi-warning">Use the Multiple cameras panel above for this network camera.</p>}
        {activeCam?.source_type === 'rtsp' && <p className="roi-warning">RTSP live monitoring is not supported yet.</p>}

        {/* Raspberry Pi Hardware Status Bar */}
        {isRpi && (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '7px 12px', background: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: 8, marginBottom: 14, fontSize: 11 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
              <span style={{ width: 8, height: 8, borderRadius: '50%', background: piStatus.online ? '#10b981' : '#f59e0b', display: 'inline-block' }} />
              <b style={{ color: '#1e293b' }}>Hardware Source:</b>
              <span style={{ color: piStatus.online ? '#059669' : '#d97706', fontWeight: 700 }}>
                {piStatus.online ? `Raspberry Pi 5 Relay Online · ${piStatus.fps || '25+'} FPS` : 'Raspberry Pi 5 Connecting…'}
              </span>
            </div>
            <small style={{ color: '#64748b' }}>{activeCam?.source_url || 'http://172.20.10.7:8001/video_feed'}</small>
          </div>
        )}

        <div className="model-actions">
          {!liveEnabled ? (
            <button className="btn primary" onClick={startCamera} disabled={!activeCam || ['rtsp','network'].includes(activeCam.source_type)}>
              <CamIcon size={14} /> {isRpi ? 'Start Pi 5 stream' : 'Start camera'}
            </button>
          ) : (
            <button className="btn secondary" onClick={stopCamera}>
              {isRpi ? 'Stop Pi 5 stream' : 'Stop camera'}
            </button>
          )}
          {liveEnabled && !liveRunning && (
            <button className="btn primary" onClick={startLiveDetection} disabled={liveBusy}>
              Start live detection
            </button>
          )}
          {liveEnabled && liveRunning && (
            <button className="btn secondary" onClick={stopLiveDetection}>
              Pause detection
            </button>
          )}
        </div>

        {liveError && <div className="model-error">{liveError}</div>}

        <div className="live-stage">
          <div className="live-media-wrap" style={{ display: liveEnabled ? 'inline-block' : 'none' }}>
            {isRpi ? (
              <img
                ref={rpiImgRef}
                src={liveEnabled ? `${apiBase}/cameras/pi-stream` : ''}
                alt="Raspberry Pi 5 Live Stream"
                className="live-video"
                onLoad={(e) => {
                  if (overlayRef.current) {
                    overlayRef.current.width = e.target.naturalWidth || 640;
                    overlayRef.current.height = e.target.naturalHeight || 480;
                  }
                }}
              />
            ) : (
              <video ref={videoRef} autoPlay muted playsInline className="live-video" />
            )}
            <canvas ref={overlayRef} className="live-overlay" />
          </div>
          {!liveEnabled && <RadarPlaceholder isRpi={isRpi} piOnline={piStatus.online} />}
          {liveViolation && <ViolationBanner violation={liveViolation} onClose={() => setLiveViolation(null)} />}
        </div>
        <canvas ref={captureRef} className="hidden-capture" />
        {liveResult?.diagnostics && liveRunning && (
          <div className="inference-diagnostics" role="status">
            <strong>Detection check</strong>
            {!liveResult.diagnostics.person_class_supported ? (
              <p>The selected model does not report a person class. Camera-based PPE monitoring needs a compatible model.</p>
            ) : liveResult.diagnostics.raw_person_detections === 0 ? (
              <p>The model found no person in this frame. Check the camera view, lighting, model classes and confidence threshold.</p>
            ) : liveResult.diagnostics.persons_inside === 0 && liveResult.diagnostics.active_zones > 0 ? (
              <>
                <p>The model detected a person, but their bounding box’s bottom-center is outside this camera’s green boundary. Only people inside the boundary are included in results.</p>
                <p>Point the camera at the monitored floor area, or adjust this camera’s boundary in Hazard Zones. Make sure the person’s feet are visible within the outline.</p>
                {onConfigureZones && <button type="button" className="btn secondary" onClick={onConfigureZones}>Configure boundary</button>}
              </>
            ) : (
              <p>{liveResult.diagnostics.persons_inside} person(s) in the monitored area. {liveResult.diagnostics.active_zones > 0 ? 'The green outline shows the active boundary.' : 'No boundary is active; the full frame is monitored.'}</p>
            )}
            <small>Model detections before zone filtering: {liveResult.diagnostics.raw_person_detections} person(s), {liveResult.diagnostics.raw_ppe_detections} PPE item(s). These diagnostic counts are not compliance statistics.</small>
          </div>
        )}

        <DetectionCards result={liveRunning ? liveResult : null} emptyMessage="Start live detection to see current detections." />
      </section>
    </div>
  );
}
