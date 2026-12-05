import React, { useEffect, useState, useCallback, useRef, useMemo } from 'react';
import {
  Activity,
  Database,
  Download,
  ArrowUpRight,
  AlertTriangle,
  Bell,
  BellOff,
  Check,
  CheckCircle2,
  ChevronDown,
  ClipboardList,
  Clock3,
  ExternalLink,
  Eye,
  Factory,
  FileText,
  HardHat,
  Info,
  LayoutDashboard,
  MapPin,
  Plus,
  RefreshCw,
  Search,
  Settings,
  ShieldCheck,
  Siren,
  SlidersHorizontal,
  Video,
  Volume2,
  VolumeX,
  X,
  Zap,
} from 'lucide-react';
import { Area, AreaChart, Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import ModelInferencePanel from './components/ModelInferencePanel';
import ROIEditor, { PPEChoices } from './components/ROIEditor';
import EvidenceGallery from './components/EvidenceGallery';
import SiteTrends from './components/SiteTrends';
import MultiCameraMonitor from './components/MultiCameraMonitor';
import {newAlertsAfter, speakAlert} from './alertAudio';

const API_BASE = (window.location.protocol === 'https:' ? '' : (import.meta.env?.VITE_API_BASE || 'http://127.0.0.1:5000')).replace(/\/$/, '');
const API = `${API_BASE}/api`;
const DEFAULT_PPE = { general:['helmet','vest'], construction:['helmet','vest','gloves'], road:['helmet','vest','gloves'], chemical:['gloves','goggles','face_shield','respirator','chemical_suit','protective_boots'], mining:['helmet','vest','gloves','protective_boots','respirator'] };
const TYPES = [
  ['construction', 'Construction Site'],
  ['road', 'Road Construction'],
  ['chemical', 'Chemical Factory'],
  ['mining', 'Mining & Quarry'],
  ['general', 'General'],
];

async function api(p, o = {}) {
  const r = await fetch(API + p, {
    headers: { 'Content-Type': 'application/json' },
    ...o,
  });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw Error(d.error || `HTTP ${r.status}`);
  return d;
}

const fmt = (x) => (x ? new Date(x).toLocaleString() : '—');

function timeAgo(dateStr) {
  if (!dateStr) return '—';
  const diffSec = Math.floor((Date.now() - new Date(dateStr).getTime()) / 1000);
  if (diffSec < 15) return 'Now';
  if (diffSec < 60) return `${diffSec}s ago`;
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin} min ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr} hr ago`;
  return new Date(dateStr).toLocaleDateString();
}

function playSafetyAlarm() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    if (ctx.state === 'suspended') {
      ctx.resume();
    }
    const t = ctx.currentTime;

    // First tone (880 Hz)
    const osc1 = ctx.createOscillator();
    const gain1 = ctx.createGain();
    osc1.type = 'triangle';
    osc1.frequency.setValueAtTime(880, t);
    gain1.gain.setValueAtTime(0.001, t);
    gain1.gain.exponentialRampToValueAtTime(0.2, t + 0.02);
    gain1.gain.exponentialRampToValueAtTime(0.001, t + 0.16);
    osc1.connect(gain1);
    gain1.connect(ctx.destination);
    osc1.start(t);
    osc1.stop(t + 0.18);

    // Second warning tone (660 Hz)
    const osc2 = ctx.createOscillator();
    const gain2 = ctx.createGain();
    osc2.type = 'triangle';
    osc2.frequency.setValueAtTime(660, t + 0.18);
    gain2.gain.setValueAtTime(0.001, t + 0.18);
    gain2.gain.exponentialRampToValueAtTime(0.25, t + 0.20);
    gain2.gain.exponentialRampToValueAtTime(0.001, t + 0.38);
    osc2.connect(gain2);
    gain2.connect(ctx.destination);
    osc2.start(t + 0.18);
    osc2.stop(t + 0.40);

    setTimeout(() => {
      ctx.close().catch(() => {});
    }, 500);
  } catch (err) {
    console.warn('Audio play error:', err);
  }
}

export default function App() {
  const [page, setPage] = useState('Overview');
  const [installPrompt, setInstallPrompt] = useState(null);
  const [installOpen, setInstallOpen] = useState(false);
  const [installed, setInstalled] = useState(() => window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone === true);
  useEffect(() => {
    const available = event => { event.preventDefault(); setInstallPrompt(event); };
    const done = () => { setInstalled(true); setInstallPrompt(null); setInstallOpen(false); };
    window.addEventListener('beforeinstallprompt', available);
    window.addEventListener('appinstalled', done);
    return () => { window.removeEventListener('beforeinstallprompt', available); window.removeEventListener('appinstalled', done); };
  }, []);
  const installApp = async () => {
    if (!installPrompt) { setInstallOpen(true); return; }
    try { await installPrompt.prompt(); await installPrompt.userChoice; } finally { setInstallPrompt(null); }
  };
  const [dash, setDash] = useState({ stats: {}, recent_violations: [], daily_counts: [] });
  const [sites, setSites] = useState([]);
  const [archivedSites, setArchivedSites] = useState([]);
  const [showArchived, setShowArchived] = useState(false);
  const [editingSiteId, setEditingSiteId] = useState(null);
  const [cams, setCams] = useState([]);
  const [zones, setZones] = useState([]);
  const [viol, setViol] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [alertFilter, setAlertFilter] = useState('All');
  const [models, setModels] = useState([]);
  const [report, setReport] = useState(null);
  const [reportPeriod, setReportPeriod] = useState('weekly');
  const [reportSite, setReportSite] = useState('');
  const [reportBusy, setReportBusy] = useState(false);
  const [reportError, setReportError] = useState('');
  const [aiBusy, setAiBusy] = useState(false);
  const [reportView, setReportView] = useState('summary');

  const [error, setError] = useState('');
  const [apiState, setApiState] = useState('connecting');
  const [toast, setToast] = useState('');
  const [busy, setBusy] = useState(false);

  // Search and filters for violations
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState('All');
  const [ppeFilter, setPpeFilter] = useState('All');

  // Selected violation for Slide-Over Drawer
  const [selectedViolation, setSelectedViolation] = useState(null);

  // Sound alert state
  const [soundEnabled, setSoundEnabled] = useState(true);

  // Config forms
  const [siteForm, setSiteForm] = useState({ name: '', site_type: 'construction', location: '' });
  const [editingCamId, setEditingCamId] = useState(null);
  const [archivedCams, setArchivedCams] = useState([]);
  const [archivedZones, setArchivedZones] = useState([]);
  const [showArchivedCams, setShowArchivedCams] = useState(false);
  const [showArchivedZones, setShowArchivedZones] = useState(false);
  const [camForm, setCamForm] = useState({ site_id: '', name: '', source_type: 'simulated', source_url: '' });
  const [zoneForm, setZoneForm] = useState({ site_id: '', camera_id: '', name: '', required_ppe: 'helmet' });
  const [form, setForm] = useState('');
  const [editingZone, setEditingZone] = useState(null);
  const [policySite, setPolicySite] = useState(null);
  const [policyPpe, setPolicyPpe] = useState([]);

  const lastAlertId = useRef(null);
  const soundRef = useRef(true);

  useEffect(() => {
    soundRef.current = soundEnabled;
  }, [soundEnabled]);

  const refresh = useCallback(async () => {
    try {
      const [d, s, c, z, v, a, m, archived, removedCams, removedZones] = await Promise.all(
        ['/dashboard', '/sites', '/cameras', '/zones', '/violations', '/alerts', '/models', '/sites/archived', '/cameras/archived', '/zones/archived'].map(api)
      );
      setDash(d);
      setSites(s);
      setArchivedSites(archived);
      setArchivedCams(removedCams);
      setArchivedZones(removedZones);
      setCams(c);
      setZones(z);
      setViol(v);
      setAlerts(a);
      setModels(m);

      if (!camForm.site_id && s.length) setCamForm((f) => ({ ...f, site_id: String(s[0].id) }));
      if (!zoneForm.site_id && s.length) setZoneForm((f) => ({ ...f, site_id: String(s[0].id) }));

      // Never announce historical alerts on initial load or repeat a poll.
      const newAlerts = newAlertsAfter(a, lastAlertId.current);
      if (newAlerts.length) {
        setToast(newAlerts[newAlerts.length - 1].message);
        if (soundRef.current) {
          playSafetyAlarm();
          newAlerts.forEach(speakAlert);
        }
      }
      lastAlertId.current = Math.max(lastAlertId.current ?? 0, a[0]?.id ?? 0);
      setApiState('connected');
      setError('');
    } catch (e) {
      setApiState('offline');
      setError(e.message.includes('Laptop storage') ? e.message : `Could not load OctaVision data: ${e.message}. Check the backend and storage connection.`);
    }
  }, [camForm.site_id, zoneForm.site_id]);

  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 5000);
    return () => clearInterval(t);
  }, [refresh]);

  useEffect(() => {
    if (toast) {
      const t = setTimeout(() => setToast(''), 4500);
      return () => clearTimeout(t);
    }
  }, [toast]);

  const act = async (fn, msg) => {
    setBusy(true);
    setError('');
    try {
      await fn();
      await refresh();
      if (msg) setToast(msg);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const simulate = () =>
    act(
      () => api('/demo/simulate-violation', { method: 'POST', body: JSON.stringify({ site_id: sites[0]?.id, ppe_type: 'helmet' }) }),
      'Simulated violation saved; alert created.'
    );

  const addSite = (e) => {
    e.preventDefault();
    act(async () => {
      await api(editingSiteId ? `/sites/${editingSiteId}` : '/sites', { method: editingSiteId ? 'PATCH' : 'POST', body: JSON.stringify(siteForm) });
      setSiteForm({ name: '', site_type: 'construction', location: '' });
      setEditingSiteId(null);
      setForm('');
    }, editingSiteId ? 'Site updated.' : 'Site created.');
  };

  const editSite = (site) => {
    setSiteForm({ name: site.name, site_type: site.site_type, location: site.location || '' });
    setEditingSiteId(site.id);
    setForm('site');
  };
  const removeSite = (site) => {
    if (!window.confirm(`Remove ${site.name} from active sites? Its cameras and zones will be hidden and monitoring will stop. Historical violations and evidence will be kept, and the site can be restored.`)) return;
    act(() => api(`/sites/${site.id}`, {method: 'DELETE'}), 'Site removed. You can restore it from Removed sites.');
  };
  const addCam = (e) => {
    e.preventDefault();
    const old = cams.find((c) => c.id === editingCamId);
    const changed = old && (old.source_type !== camForm.source_type || (old.source_url || '') !== (camForm.source_url || ''));
    if (changed && !window.confirm('Changing the source disables and clears this camera’s boundaries and shared site-wide boundaries, including archived ones. Other cameras may be affected. Redraw and enable them before monitoring. Continue?')) return;
    act(async () => {
      const payload = editingCamId ? {name: camForm.name, source_type: camForm.source_type, source_url: camForm.source_url} : {...camForm, site_id: Number(camForm.site_id)};
      await api(editingCamId ? `/cameras/${editingCamId}` : '/cameras', { method: editingCamId ? 'PATCH' : 'POST', body: JSON.stringify(payload) });
      setCamForm((f) => ({ ...f, name: '', source_url: '' }));
      setEditingCamId(null);
      setForm('');
    }, editingCamId ? 'Camera updated. Check boundaries if the source changed.' : 'Camera registered.');
  };
  const editCam = (camera) => {
    setCamForm({name: camera.name, site_id: String(camera.site_id), source_type: camera.source_type, source_url: camera.source_url || ''});
    setEditingCamId(camera.id);
    setForm('camera');
  };
  const removeCam = (camera) => {
    if (!window.confirm(`Remove ${camera.name}? Monitoring for it stops and its zones are hidden until restored. Historical events and evidence are kept.`)) return;
    act(() => api(`/cameras/${camera.id}`, {method: 'DELETE'}), 'Camera removed. Restore it from Removed cameras.');
  };
  const renameZone = (zone) => {
    const name = window.prompt('Zone name', zone.name);
    if (name === null || name.trim() === zone.name) return;
    if (!name.trim()) { setError('Zone name is required.'); return; }
    act(() => api(`/zones/${zone.id}`, {method:'PATCH', body:JSON.stringify({name: name.trim()})}), 'Zone renamed.');
  };
  const removeZone = (zone) => {
    if (!window.confirm(`Remove ${zone.name}? It will stop applying. If no other boundary applies, the full frame may be monitored using the site policy. Historical events and evidence remain.`)) return;
    act(async () => { await api(`/zones/${zone.id}`, {method:'DELETE'}); if (editingZone?.id === zone.id) setEditingZone(null); }, 'Zone removed. Restore it from Removed zones.');
  };

  const addZone = (e) => {
    e.preventDefault();
    act(async () => {
      await api('/zones', {
        method: 'POST',
        body: JSON.stringify({
          ...zoneForm,
          site_id: Number(zoneForm.site_id),
          camera_id: zoneForm.camera_id ? Number(zoneForm.camera_id) : null,
        }),
      });
      setZoneForm((f) => ({ ...f, name: '' }));
      setForm('');
    }, 'Hazard zone created.');
  };

  const resolveViolation = (id) =>
    act(async () => {
      const updated = await api(`/violations/${id}`, { method: 'PATCH', body: JSON.stringify({ status: 'Resolved' }) });
      if (selectedViolation && selectedViolation.id === id) {
        setSelectedViolation(updated);
      }
    }, 'Violation marked as Resolved.');

  const reopenViolation = (id) =>
    act(async () => {
      const updated = await api(`/violations/${id}`, { method: 'PATCH', body: JSON.stringify({ status: 'Open' }) });
      if (selectedViolation && selectedViolation.id === id) {
        setSelectedViolation(updated);
      }
    }, 'Violation reopened.');

  const acknowledgeAlert = (id) =>
    act(() => api(`/alerts/${id}/acknowledge`, { method: 'POST' }), 'Alert acknowledged.');

  const openViolationDrawer = (v) => {
    setSelectedViolation(v);
  };

  const openAlertViolation = (a) => {
    const found = viol.find((v) => v.id === a.violation_id);
    if (found) {
      setSelectedViolation(found);
    } else {
      api(`/violations/${a.violation_id}`)
        .then((v) => setSelectedViolation(v))
        .catch(() => {});
    }
  };

  useEffect(() => {
    if (page !== 'Reports') return;
    let active = true;
    const params = new URLSearchParams({period: reportPeriod});
    if (reportSite) params.set('site_id', reportSite);
    setReport(null); setReportError(''); setReportBusy(true);
    api(`/reports/analysis?${params}`).then(data => { if (active) setReport({...data, _scopeSite:reportSite}); })
      .catch(e => { if (active) setReportError(e.message); })
      .finally(() => { if (active) setReportBusy(false); });
    return () => { active = false; };
  }, [page, reportPeriod, reportSite]);

  async function generateReport() {
    setReportBusy(true); setReportError('');
    try {
      const params = new URLSearchParams({ period: reportPeriod });
      if (reportSite) params.set('site_id', reportSite);
      const analysis = await api(`/reports/analysis?${params}`);
      setReport({...analysis, _scopeSite:reportSite});
    } catch (e) { setReportError(e.message); }
    finally { setReportBusy(false); }
  }

  async function generateGeminiReport() {
    const period = reportPeriod, site = reportSite;
    setReportView('gemini'); setAiBusy(true);
    setReport(current => current ? {...current, ai_error:'', ai_insights:null} : current);
    try {
      const ai = await api('/reports/gemini-insights', {method:'POST', body: JSON.stringify({period, site_id: site ? Number(site) : null})});
      setReport(current => current && current.period === period && String(current._scopeSite ?? '') === String(site) ? {...current, ai_insights:ai.insights, ai_error:''} : current);
    } catch(e) {
      setReport(current => current && current.period === period && String(current._scopeSite ?? '') === String(site) ? {...current, ai_error:e.message} : current);
    } finally { setAiBusy(false); }
  }

  // Filtered violations
  const filteredViolations = useMemo(() => {
    return viol.filter((v) => {
      const matchesStatus = filter === 'All' || v.status === filter;
      const matchesPpe =
        ppeFilter === 'All' ||
        (ppeFilter === 'helmet' && ['helmet','ppe_kit'].includes(v.ppe_type)) ||
        (ppeFilter === 'vest' && ['vest','ppe_kit'].includes(v.ppe_type));
      const matchesSearch = `${v.site_name || ''} ${v.camera_name || ''} ${v.zone_name || ''} ${v.ppe_type || ''}`
        .toLowerCase()
        .includes(search.toLowerCase());
      return matchesStatus && matchesPpe && matchesSearch;
    });
  }, [viol, filter, ppeFilter, search]);

  const activeViolationsCount = useMemo(() => viol.filter((v) => v.status === 'Open').length, [viol]);
  const resolvedViolationsCount = useMemo(() => viol.filter((v) => v.status === 'Resolved').length, [viol]);
  const activeAlertsCount = useMemo(() => alerts.filter((a) => a.status === 'Active').length, [alerts]);
  const weeklyData = week(dash.daily_counts || []);
  const weeklyTotal = weeklyData.reduce((sum, day) => sum + day.count, 0);
  const weeklyTests = weeklyData.reduce((sum, day) => sum + day.test_count, 0);

  return (
    <div className="shell">
      {/* ── Sidebar ── */}
      <aside className="sidebar">
        <div className="brand">
          <div className="logo">
            <ShieldCheck />
          </div>
          <div>
            <b>OctaVision</b>
            <small>SAFETY INTELLIGENCE</small>
          </div>
        </div>

        <div className="workspace">
          <i />
          <div>
            <b>Workspace</b>
            <small>Safety monitoring</small>
          </div>
          <ChevronDown size={15} />
        </div>

        <label>OPERATIONS</label>
        <nav>
          {[
            ['Overview', LayoutDashboard],
            ['Live Monitoring', Video],
            ['Violations', AlertTriangle, activeViolationsCount],
            ['Alert Center', Bell, activeAlertsCount],
            ['Database', Database],
          ].map(([n, I, count]) => (
            <button
              key={n}
              className={`nav ${page === n ? 'selected' : ''}`}
              onClick={() => setPage(n)}
              aria-current={page === n ? 'page' : undefined}
              aria-label={n}
              title={n}
            >
              <I size={18} />
              <span>{n}</span>
              {count > 0 && <span className="nav-badge">{count}</span>}
            </button>
          ))}
        </nav>

        <label className="spaced">CONFIGURATION</label>
        <nav>
          {[
            ['Sites & Cameras', MapPin],
            ['Hazard Zones', Activity],
            ['Model Registry', Settings],
            ['Reports', FileText],
          ].map(([n, I]) => (
            <button
              key={n}
              className={`nav ${page === n ? 'selected' : ''}`}
              onClick={() => setPage(n)}
              aria-current={page === n ? 'page' : undefined}
              aria-label={n}
              title={n}
            >
              <I size={18} />
              <span>{n}</span>
            </button>
          ))}
        </nav>

        <div className="side-bottom">
          <div className="system">
            <Zap size={17} />
            <div>
              <b>System status</b>
              <small>
                <i className={apiState !== 'connected' ? 'status-offline' : ''} /> {apiState === 'connected' ? 'Backend connected' : apiState === 'offline' ? 'Backend unavailable' : 'Connecting…'}
              </small>
            </div>
          </div>
          <div className="profile">
            <div className="avatar">OV</div>
            <div>
              <b>Safety Controller</b>
              <small>Operator session</small>
            </div>
            <Settings size={16} />
          </div>
        </div>
      </aside>

      {/* ── Main Area ── */}
      <main>
        {/* Topbar */}
        <header className="topbar">
          <div>
            OctaVision <span>/</span> <b>{page}</b>
          </div>
          <div className="topright">
            <button className="install-app-button" type="button" onClick={installApp} aria-label="Install OctaVision app"><Download size={15}/><span>{installed ? 'App installed' : 'Install app'}</span></button>
            <button
              className={`icon-btn ${soundEnabled ? 'active' : ''}`}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '6px 12px',
                borderRadius: 8,
                background: soundEnabled ? '#ecfaf2' : '#f1f5f9',
                color: soundEnabled ? '#1b8055' : '#64748b',
                border: '1px solid ' + (soundEnabled ? '#bbf7d0' : '#cbd5e1'),
                cursor: 'pointer',
                fontWeight: 600,
                fontSize: 12,
              }}
              title={soundEnabled ? 'Sound notifications enabled. Click to mute.' : 'Sound muted. Click to enable.'}
              onClick={() => {
                const next = !soundEnabled;
                soundRef.current = next;
                setSoundEnabled(next);
                if (!next && 'speechSynthesis' in window) window.speechSynthesis.cancel();
                if (next) playSafetyAlarm();
                setToast(next ? 'Audible safety alerts enabled 🔔' : 'Audible safety alerts muted 🔕');
              }}
            >
              {soundEnabled ? <Volume2 size={16} /> : <VolumeX size={16} />}
              <span>{soundEnabled ? 'Alert Sound ON' : 'Muted'}</span>
            </button>

            <button className="icon-btn" title="Refresh data" aria-label="Refresh data" onClick={refresh}>
              <RefreshCw size={16} />
            </button>
            <div className="avatar">OV</div>
          </div>
        </header>
        {installOpen && <div className="install-modal-backdrop" onClick={() => setInstallOpen(false)}><section className="install-modal" role="dialog" aria-modal="true" aria-labelledby="install-title" onClick={e => e.stopPropagation()}><div className="install-modal-header"><div><span className="eyebrow">OCTAVISION MOBILE</span><h2 id="install-title">Install on your phone</h2></div><button className="icon-btn" onClick={() => setInstallOpen(false)} aria-label="Close install instructions"><X size={18}/></button></div>{installed ? <p>OctaVision is already open as an installed app.</p> : <><p>Open this dashboard on your phone while connected to the same private network.</p><div className="install-steps"><b>iPhone · Safari</b><p>Tap Share, then Add to Home Screen. Open OctaVision from the home screen.</p><b>Android · Chrome</b><p>Tap the browser menu, then Install app or Add to Home screen. If the install option is unavailable, use the trusted HTTPS address configured for this dashboard.</p></div><p className="install-note">Live alerts and evidence require a connection to the running backend. This shortcut does not provide background push notifications.</p>{!window.isSecureContext && <p className="install-warning">This address is not a secure context. Android installation needs trusted HTTPS; see the mobile setup guide.</p>}</>}</section></div>}

        {/* Content */}
        <div className="content">
          {error && (
            <div className="error" role="alert">
              <AlertTriangle size={18} />
              <span>{error}</span>
              <button onClick={refresh}>Retry</button>
            </div>
          )}

          {toast && (
            <div className="toast" role="status">
              <CheckCircle2 size={18} />
              <span>{toast}</span>
              <button aria-label="Dismiss notification" onClick={() => setToast('')}>
                <X size={16} />
              </button>
            </div>
          )}

          {/* ── Page: Overview ── */}
          {page === 'Overview' && (
            <>
              <section className="overview-hero" aria-labelledby="overview-title">
                <div className="overview-copy">
                  <div className="overview-eyebrow"><span /> OPERATIONS OVERVIEW</div>
                  <h1 id="overview-title">Your safety workspace,<br /><em>at a glance.</em></h1>
                  <p>Review activity across your sites and take the next step from one place.</p>
                  <div className="overview-actions">
                    <button className="btn primary overview-primary" onClick={() => setPage('Live Monitoring')}><Video size={16} /> Open live monitoring</button>
                    <button className="overview-link" onClick={() => setPage('Sites & Cameras')}>Manage sites <ArrowUpRight size={14} aria-hidden="true" /></button>
                  </div>
                </div>
                <div className="overview-status">
                  <div className="overview-status-top"><span>WORKSPACE STATUS</span><Activity size={17} /></div>
                  <div className={`overview-connection ${apiState}`}><i />{apiState === 'connected' ? 'Backend connected' : apiState === 'offline' ? 'Backend unavailable' : 'Connecting'}</div>
                  <p>{apiState === 'connected' ? 'Dashboard data updates every 5 seconds.' : 'Connect the backend to view current activity.'}</p>
                  <div className="overview-divider" />
                  <div className="overview-status-bottom"><span>Configured sites</span><strong>{apiState === 'connected' ? sites.length : '—'}</strong></div>
                </div>
              </section>

              <div className="overview-section-title"><div><span>AT A GLANCE</span><h2>Workspace snapshot</h2></div><small>Recorded activity</small></div>
              <div className="stats overview-stats">
                {[
                  ['Open violations', activeViolationsCount, 'Review open events', AlertTriangle, 'red', 'Violations'],
                  ['Total violations', viol.length, 'View recorded events', ClipboardList, 'amber', 'Violations'],
                  ['Active alerts', activeAlertsCount, 'Check alert center', Siren, 'purple', 'Alert Center'],
                  ['Configured cameras', cams.length, `${sites.length} registered sites`, Video, 'blue', 'Sites & Cameras'],
                ].map(([l, v, s, I, c, target]) => (
                  <button type="button" className="stat overview-stat" key={l} onClick={() => setPage(target)} aria-label={`${l}: ${apiState === 'connected' ? v : 'unavailable'}. ${s}`}>
                    <div className="stat-top">{l}<span className={`stat-icon ${c}`}><I size={18} /></span></div>
                    <strong>{apiState === 'connected' ? v : '—'}</strong>
                    <small>{s}<ArrowUpRight size={14} aria-hidden="true" /></small>
                  </button>
                ))}
              </div>

              <div className="columns">
                <section className="panel">
                  <div className="panel-title">
                    <div>
                      <h2>Weekly violation activity</h2>
                      <p>Last 7 calendar days · UTC · updates every 5 seconds</p>
                    </div>
                    <span className="chip">{apiState === 'connected' ? 'LIVE · 5s' : 'OFFLINE'}</span>
                  </div>
                  <div className="weekly-summary"><strong>{apiState === 'connected' ? weeklyTotal : '—'}</strong><span>events this week<br /><small>{apiState === 'connected' ? `${weeklyTests} simulated / test` : 'Backend unavailable'}</small></span></div>
                  <div className="chart">
                    <ResponsiveContainer width="100%" height="100%">
                      <AreaChart data={weeklyData} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                        <defs>
                          <linearGradient id="fill" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stopColor="#e65353" stopOpacity=".24" />
                            <stop offset="100%" stopColor="#e65353" stopOpacity="0" />
                          </linearGradient>
                        </defs>
                        <CartesianGrid strokeDasharray="3 5" vertical={false} stroke="#e9edf3" />
                        <XAxis dataKey="label" axisLine={false} tickLine={false} tick={{ fontSize: 11, fill: '#8793a5' }} />
                        <YAxis allowDecimals={false} axisLine={false} tickLine={false} tick={{ fontSize: 11, fill: '#8793a5' }} />
                        <Tooltip />
                        <Area name="All events" dataKey="count" type="monotone" stroke="#e65353" strokeWidth={2.5} fill="url(#fill)" /><Area name="Simulated / test" dataKey="test_count" type="monotone" stroke="#9477c7" strokeWidth={2} fill="transparent" />
                      </AreaChart>
                    </ResponsiveContainer>
                  </div>
                  <div className="chart-foot">
                    <span>
                      <i className="red-dot" /> Recorded events, including tests
                    </span>
                    <span>UTC days · 5-second refresh</span>
                  </div>
                </section>

                <section className="panel">
                  <div className="panel-title">
                    <div>
                      <h2>System monitoring</h2>
                      <p>Registered monitoring resources</p>
                    </div>
                    <Activity size={18} />
                  </div>
                  {[
                    [Factory, 'Sites', sites.length, 'Registered worksites'],
                    [Video, 'Cameras', cams.length, 'Configured video streams'],
                    [MapPin, 'Hazard zones', zones.length, 'PPE policy zones configured'],
                  ].map(([I, l, v, s]) => (
                    <div className="resource" key={l}>
                      <span>
                        <I size={18} />
                      </span>
                      <div>
                        <b>{l}</b>
                        <small>{s}</small>
                      </div>
                      <strong>{apiState === 'connected' ? v : '—'}</strong>
                    </div>
                  ))}
                  <button className="text-link" onClick={() => setPage('Sites & Cameras')}>
                    Manage configuration →
                  </button>
                </section>
              </div>

              <section className="panel table-panel">
                <div className="panel-title">
                  <div>
                    <h2>Recent violations</h2>
                    <p>Click any event to inspect screenshot evidence</p>
                  </div>
                  <button className="btn secondary" onClick={() => setPage('Violations')}>
                    View all ({viol.length}) →
                  </button>
                </div>
                <ViolationCardsList
                  violations={viol.slice(0, 5)}
                  onSelect={openViolationDrawer}
                  onResolve={resolveViolation}
                />
              </section>
            </>
          )}

          {/* ── Page: Live Monitoring ── */}
          {page === 'Live Monitoring' && (
            <>
              <Heading
                eyebrow="CAMERA OPERATIONS & AI INFERENCE"
                title="Live monitoring"
                desc="Select a site and camera to inspect detections and recorded violations."
                action={
                  <button className="btn primary" onClick={simulate} disabled={busy}>
                    <Plus size={16} /> Simulate test event
                  </button>
                }
              />
              <MultiCameraMonitor apiBase={API} cameras={cams} sites={sites} onConfigureZones={() => setPage('Hazard Zones')} />
              <ModelInferencePanel
                apiBase={API}
                sites={sites}
                cams={cams}
                zones={zones}
                onConfigureZones={() => setPage('Hazard Zones')}
                onAddWebcam={async (siteId) => {
                  const camera = await api('/cameras', {method: 'POST', body: JSON.stringify({site_id: siteId, name: 'Laptop webcam', source_type: 'webcam'})});
                  setCams(current => [...current.filter(c => c.id !== camera.id), camera]);
                  return camera;
                }}
                onViolationDetected={(v) => {
                  refresh();
                  setToast(`Live violation captured: ${v.ppe_type.toUpperCase()} missing on ${v.camera_name || 'Camera'}`);
                }}
              />
            </>
          )}

          {page === 'Database' && <EvidenceGallery apiBase={API} onOpen={async (id) => {
            try { setSelectedViolation(await api(`/violations/${id}`)); }
            catch (e) { setError(`Could not load evidence details: ${e.message}`); }
          }} />}

          {/* ── Page: Violations (Requirement 5) ── */}
          {page === 'Violations' && (
            <>
              <Heading
                eyebrow="EVENT MANAGEMENT & EVIDENCE LOGS"
                title="Violations"
                desc="Inspect captured evidence screenshots, review model confidence, and resolve compliance events."
              />

              {/* Stats Counters */}
              <div className="violations-stats">
                <div className="violations-stat">
                  <div className="violations-stat-icon red">
                    <AlertTriangle size={20} />
                  </div>
                  <div className="violations-stat-body">
                    <b>{activeViolationsCount} Active</b>
                    <small>Requires immediate resolution</small>
                  </div>
                </div>
                <div className="violations-stat">
                  <div className="violations-stat-icon blue">
                    <ClipboardList size={20} />
                  </div>
                  <div className="violations-stat-body">
                    <b>{viol.length} Total violations</b>
                    <small>Recorded across all cameras</small>
                  </div>
                </div>
                <div className="violations-stat">
                  <div className="violations-stat-icon green">
                    <CheckCircle2 size={20} />
                  </div>
                  <div className="violations-stat-body">
                    <b>{resolvedViolationsCount} Resolved</b>
                    <small>Investigated & closed</small>
                  </div>
                </div>
              </div>

              {/* Filters & Search */}
              <div className="filters" style={{ marginBottom: 16 }}>
                <div className="search">
                  <Search size={16} />
                  <input
                    placeholder="Search site, camera, zone or PPE…"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                  />
                </div>
                <select value={filter} onChange={(e) => setFilter(e.target.value)}>
                  <option value="All">All statuses</option>
                  <option value="Open">Open only</option>
                  <option value="Resolved">Resolved only</option>
                </select>
                <select value={ppeFilter} onChange={(e) => setPpeFilter(e.target.value)}>
                  <option value="All">All PPE types</option>
                  <option value="helmet">Helmet violations</option>
                  <option value="vest">Vest violations</option>
                </select>
                <small style={{ color: 'var(--text-muted)' }}>{filteredViolations.length} records</small>
              </div>

              {/* Violation Card List */}
              <ViolationCardsList
                violations={filteredViolations}
                onSelect={openViolationDrawer}
                onResolve={resolveViolation}
              />
            </>
          )}

          {/* ── Page: Alert Center (Requirement 6) ── */}
          {page === 'Alert Center' && (
            <>
              <Heading
                eyebrow="REAL-TIME AUDIBLE SAFETY RESPONSE"
                title="Alert center"
                desc="Real-time notifications with safety audio chime. Review, acknowledge, and resolve violations directly."
              />

              <div className="alerts-overview"><div><span>ALERT ACTIVITY</span><strong>{activeAlertsCount}</strong><p>active alerts awaiting acknowledgement</p></div><div className="alerts-overview-side"><b>{alerts.length - activeAlertsCount}</b><small>acknowledged</small><span className="alerts-live"><i/> {apiState === 'connected' ? 'Updates every 5 seconds' : 'Backend unavailable'}</span><small>Sound {soundEnabled ? 'on' : 'muted'}</small></div></div>
              <div className="alerts-section-head"><div><h2>Notification feed</h2><p>Review detections and take action.</p></div><div className="alerts-tabs" aria-label="Filter alerts">{['All','Active','Acknowledged'].map(option => <button key={option} type="button" className={alertFilter === option ? 'selected' : ''} onClick={() => setAlertFilter(option)} aria-pressed={alertFilter === option}>{option}</button>)}</div></div>
              <div className="alert-list">
                {alerts.filter(a => alertFilter === 'All' || a.status === alertFilter).length ? (
                  alerts.filter(a => alertFilter === 'All' || a.status === alertFilter).map((a) => {
                    const isHelmet = a.ppe_type === 'ppe_kit' || (a.ppe_type || '').includes('helmet') || (a.message || '').includes('Helmet');
                    return (
                      <div className="panel alert-card" key={a.id}>
                        <AlertEvidenceThumbnail alert={a} onOpen={() => openAlertViolation(a)} />
                        <div className={`alert-icon ${isHelmet ? 'red' : 'amber'}`}>
                          <AlertTriangle size={20} />
                        </div>
                        <div className="alert-copy">
                          <div className={`alert-type-label ${isHelmet ? '' : 'warn'}`}>
                            {isHelmet ? 'Critical PPE Alert' : 'PPE Warning'} {['simulated', 'api_test'].includes(a.source) && <span className="record-test">{a.source === 'simulated' ? 'SIMULATED' : 'TEST'}</span>}
                          </div>
                          <div>
                            <b>{a.message}</b>
                            <Pill value={a.status} />
                          </div>
                          <p>
                            {a.site_name} · {a.camera_name || 'Camera'} · {a.zone_name || 'All zones'}
                          </p>
                          <small>
                            <Clock3 size={13} /> {timeAgo(a.created_at)} ({fmt(a.created_at)}) · Alert #{a.id}
                          </small>
                        </div>

                        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                          <button
                            className="btn tiny secondary"
                            title="Inspect evidence screenshot"
                            onClick={() => openAlertViolation(a)}
                          >
                            <Eye size={14} /> Enlarge evidence
                          </button>
                          {a.status === 'Active' && (
                            <button
                              className="btn tiny primary"
                              disabled={busy}
                              onClick={() => acknowledgeAlert(a.id)}
                            >
                              <Check size={14} /> Acknowledge
                            </button>
                          )}
                          {a.status === 'Active' && (
                            <button
                              className="btn tiny secondary"
                              disabled={busy}
                              onClick={() => resolveViolation(a.violation_id)}
                            >
                              Resolve
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })
                ) : (
                  <Empty title={alerts.length ? 'No alerts in this view' : 'No alerts yet'} text={alerts.length ? 'Choose another filter to review other alerts.' : 'Recorded alerts will appear here when a supported violation is detected.'} />
                )}
              </div>
            </>
          )}

          {/* ── Page: Sites & Cameras ── */}
          {page === 'Sites & Cameras' && (
            <>
              <Heading
                eyebrow="WORKSPACE CONFIGURATION"
                title="Sites & cameras"
                desc="Register worksites and configure camera sources for AI processing."
                action={
                  <button className="btn primary" onClick={() => { setEditingSiteId(null); setSiteForm({ name: '', site_type: 'construction', location: '' }); setForm(form === 'site' && !editingSiteId ? '' : 'site'); }}>
                    <Plus size={16} /> Add site
                  </button>
                }
              />
              {form === 'site' && (
                <form className="panel form" onSubmit={addSite}>
                  <h2>{editingSiteId ? 'Edit site' : 'New site'}</h2>
                  <div className="form-grid">
                    <Field label="Site name">
                      <input
                        required
                        value={siteForm.name}
                        onChange={(e) => setSiteForm({ ...siteForm, name: e.target.value })}
                        placeholder="e.g. North Gate Construction"
                      />
                    </Field>
                    <Field label="Site type">
                      <select
                        value={siteForm.site_type}
                        onChange={(e) => setSiteForm({ ...siteForm, site_type: e.target.value })}
                      >
                        {TYPES.map((t) => (
                          <option value={t[0]} key={t[0]}>
                            {t[1]}
                          </option>
                        ))}
                      </select>
                    </Field>
                    <Field label="Location">
                      <input
                        value={siteForm.location}
                        onChange={(e) => setSiteForm({ ...siteForm, location: e.target.value })}
                        placeholder="Optional address"
                      />
                    </Field>
                  </div>
                  {editingSiteId && <p className="site-edit-note">Changing the site type changes its selected model. Custom PPE settings remain in place; review them after saving.</p>}
                  <div className="form-actions">
                    <button type="button" className="btn secondary" onClick={() => {setForm(''); setEditingSiteId(null);}}>Cancel</button>
                    <button className="btn primary" disabled={busy}>
                      {editingSiteId ? 'Save changes' : 'Save site'}
                    </button>
                  </div>
                </form>
              )}

              <div className="section-head">
                <h2>
                  Registered sites <span>{sites.length}</span>
                </h2>
                <button className="btn secondary" onClick={() => { setEditingCamId(null); setCamForm({site_id: String(sites[0]?.id || ''), name:'', source_type:'webcam', source_url:''}); setForm(form === 'camera' && !editingCamId ? '' : 'camera'); }}>
                  <Plus size={15} /> Add camera
                </button>
              </div>

              {form === 'camera' && (
                <form className="panel form" onSubmit={addCam}>
                  <h2>{editingCamId ? 'Edit camera' : 'Configure camera'}</h2>
                  <div className="form-grid">
                    <Field label="Camera name">
                      <input
                        required
                        value={camForm.name}
                        onChange={(e) => setCamForm({ ...camForm, name: e.target.value })}
                        placeholder="e.g. Camera 01 · Live Detection"
                      />
                    </Field>
                    <Field label="Site">
                      <select
                        required
                        disabled={Boolean(editingCamId)}
                        value={camForm.site_id}
                        onChange={(e) => setCamForm({ ...camForm, site_id: e.target.value })}
                      >
                        {sites.map((s) => (
                          <option value={s.id} key={s.id}>
                            {s.name}
                          </option>
                        ))}
                      </select>
                    </Field>
                    <Field label="Source type">
                      <select
                        value={camForm.source_type}
                        onChange={(e) => setCamForm({ ...camForm, source_type: e.target.value })}
                      >
                        <option value="simulated">Simulated Demo</option>
                        <option value="rpi">Raspberry Pi 5 (Live Video Relay)</option>
                        <option value="webcam">Laptop / USB webcam</option>
                        <option value="network">Local network camera (HTTP/MJPEG)</option>
                        <option value="rtsp">RTSP CCTV</option>
                      </select>
                    </Field>
                    {camForm.source_type === 'rpi' && <p className="roi-warning">Background monitoring uses this camera’s relay URL. The legacy browser view uses the shared relay.</p>}
                    {camForm.source_type === 'webcam' && <Field label="Backend webcam index (empty for 0)"><input inputMode="numeric" value={camForm.source_url} onChange={e=>setCamForm({...camForm,source_url:e.target.value})} placeholder="0" /></Field>}
                    {camForm.source_type === 'network' && <Field label="Local HTTP/MJPEG stream URL"><input required value={camForm.source_url} onChange={e=>setCamForm({...camForm,source_url:e.target.value})} placeholder="http://192.168.1.10:8080/video" /></Field>}
                    {camForm.source_type === 'rpi' && (
                      <Field label="Pi Stream URL (leave empty for default relay)">
                        <input
                          value={camForm.source_url}
                          onChange={(e) => setCamForm({ ...camForm, source_url: e.target.value })}
                          placeholder="http://172.20.10.7:8001/video_feed"
                        />
                      </Field>
                    )}
                    {camForm.source_type === 'rtsp' && (
                      <Field label="RTSP URL">
                        <input
                          required
                          value={camForm.source_url}
                          onChange={(e) => setCamForm({ ...camForm, source_url: e.target.value })}
                          placeholder="rtsp://admin:pass@192.168.1.50:554/live"
                        />
                      </Field>
                    )}
                  </div>
                  <div className="form-actions">
                    <button type="button" className="btn secondary" onClick={() => {setForm(''); setEditingCamId(null);}}>Cancel</button>
                    <button className="btn primary" disabled={busy || !sites.length}>
                      {editingCamId ? 'Save changes' : 'Save camera'}
                    </button>
                  </div>
                </form>
              )}

              <div className="cards">
                {sites.map((s) => (
                  <div className="panel site-card" key={s.id}>
                    <div className="site-head">
                      <span>
                        <Factory />
                      </span>
                      <div>
                        <b>{s.name}</b>
                        <small>
                          <MapPin size={12} /> {s.location || 'Location not specified'}
                        </small>
                      </div>
                      <em>{TYPES.find((t) => t[0] === s.site_type)?.[1] || s.site_type}</em>
                    </div>
                    <div className="site-card-actions"><button className="btn secondary tiny" onClick={() => editSite(s)} aria-label={`Edit ${s.name}`}>Edit</button><button className="btn secondary tiny" onClick={() => removeSite(s)} aria-label={`Remove ${s.name}`}>Remove</button></div>
                    <div className="site-numbers">
                      <div>
                        <small>CAMERAS</small>
                        <b>{cams.filter((c) => c.site_id === s.id).length}</b>
                      </div>
                      <div>
                        <small>MODEL</small>
                        <b>{TYPES.find((t) => t[0] === s.site_type)?.[1] || s.site_type}</b>
                      </div>
                    </div>
                    {cams
                      .filter((c) => c.site_id === s.id)
                      .map((c) => (
                        <div className="camera-row" key={c.id}>
                          <Video size={15} />
                          <span style={{ flex: 1, minWidth: 0 }}>{c.name}</span>
                          {c.source_type === 'rpi' && (
                            <span style={{ fontSize: 10, background: '#e0f2fe', color: '#0369a1', padding: '2px 7px', borderRadius: 6, fontWeight: 700 }}>
                              Raspberry Pi 5
                            </span>
                          )}
                          <Pill value={c.status} />
                          <button className="btn secondary tiny" onClick={() => editCam(c)} aria-label={`Edit camera ${c.name}`}>Edit</button>
                          <button className="btn secondary tiny" onClick={() => removeCam(c)} aria-label={`Remove camera ${c.name}`}>Remove</button>
                        </div>
                      ))}
                  </div>
                ))}
              </div>
              {archivedCams.length > 0 && <section className="panel removed-sites"><button className="text-link" onClick={() => setShowArchivedCams(!showArchivedCams)} aria-expanded={showArchivedCams}>{showArchivedCams ? 'Hide' : 'Show'} removed cameras ({archivedCams.length})</button>{showArchivedCams && archivedCams.map(camera => <div className="removed-site-row" key={camera.id}><span><b>{camera.name}</b><small>{camera.site_name}</small></span><button className="btn secondary tiny" onClick={() => act(() => api(`/cameras/${camera.id}/restore`, {method:'POST'}), 'Camera restored.')}>Restore</button></div>)}</section>}
              {archivedSites.length > 0 && <section className="panel removed-sites"><button className="text-link" onClick={() => setShowArchived(!showArchived)} aria-expanded={showArchived}>{showArchived ? 'Hide' : 'Show'} removed sites ({archivedSites.length})</button>{showArchived && archivedSites.map(site => <div className="removed-site-row" key={site.id}><span><b>{site.name}</b><small>Removed from active monitoring</small></span><button className="btn secondary tiny" onClick={() => act(() => api(`/sites/${site.id}/restore`, {method:'POST'}), 'Site restored.')}>Restore</button></div>)}</section>}
            </>
          )}

          {/* ── Page: Hazard Zones ── */}
          {page === 'Hazard Zones' && (
            <>
              <Heading
                eyebrow="SAFETY BOUNDARIES"
                title="Hazard zones"
                desc="Configure areas where PPE guidelines apply."
                action={
                  <button className="btn primary" onClick={() => setForm(form === 'zone' ? '' : 'zone')}>
                    <Plus size={16} /> Add zone
                  </button>
                }
              />
              {form === 'zone' && (
                <form className="panel form" onSubmit={addZone}>
                  <h2>New hazard zone</h2>
                  <div className="form-grid">
                    <Field label="Zone name">
                      <input
                        required
                        value={zoneForm.name}
                        onChange={(e) => setZoneForm({ ...zoneForm, name: e.target.value })}
                        placeholder="Zone name"
                      />
                    </Field>
                    <Field label="Site">
                      <select
                        required
                        value={zoneForm.site_id}
                        onChange={(e) => setZoneForm({ ...zoneForm, site_id: e.target.value, camera_id: '' })}
                      >
                        {sites.map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.name}
                          </option>
                        ))}
                      </select>
                    </Field>
                    <Field label="Camera">
                      <select
                        value={zoneForm.camera_id}
                        onChange={(e) => setZoneForm({ ...zoneForm, camera_id: e.target.value })}
                      >
                        <option value="">All cameras at site</option>
                        {cams
                          .filter((c) => String(c.site_id) === String(zoneForm.site_id))
                          .map((c) => (
                            <option key={c.id} value={c.id}>
                              {c.name}
                            </option>
                          ))}
                      </select>
                    </Field>
                    <Field label="Required PPE">
                      <select
                        value={zoneForm.required_ppe}
                        onChange={(e) => setZoneForm({ ...zoneForm, required_ppe: e.target.value })}
                      >
                        <option value="helmet">Helmet required</option>
                        <option value="vest">High-visibility vest required</option>
                        <option value="helmet,vest">Both Helmet + Vest required</option>
                      </select>
                    </Field>
                  </div>
                  <div className="form-actions">
                    <button className="btn primary" disabled={busy || !sites.length}>
                      Save zone
                    </button>
                  </div>
                </form>
              )}

              <div className="panel form"><h2>Site PPE policy</h2><select value={policySite || ''} onChange={e => {const site = sites.find(s => String(s.id) === e.target.value); setPolicySite(e.target.value); setPolicyPpe(site?.required_ppe ? JSON.parse(site.required_ppe) : (DEFAULT_PPE[site?.site_type] || []));}}><option value="">Select a site</option>{sites.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select>{policySite && <><p>Select all mandatory equipment. An empty selection means no PPE is mandatory.</p><PPEChoices selected={policyPpe} onChange={setPolicyPpe}/><button className="btn primary" onClick={() => act(() => api(`/sites/${policySite}/policy`, {method:'PATCH', body:JSON.stringify({required_ppe:policyPpe})}), 'Site policy saved.')}>Save site policy</button></>}</div>
              {editingZone && <ROIEditor key={editingZone.id} zone={editingZone} cameras={cams} apiBase={API} onAddWebcam={async (siteId) => {
                const camera = await api('/cameras', {method: 'POST', body: JSON.stringify({site_id: siteId, name: 'Laptop webcam', source_type: 'webcam'})});
                setCams(current => [...current.filter(c => c.id !== camera.id), camera]);
                return camera;
              }} onCancel={() => setEditingZone(null)} onSave={async (id, data) => { await api(`/zones/${id}/configuration`, {method:'PATCH', body:JSON.stringify(data)}); setEditingZone(null); await refresh(); }} />}
              <div className="cards">
                {zones.map((z) => (
                  <div className="panel zone-card" key={z.id}>
                    <MapPin />
                    <div>
                      <b>{z.name}</b>
                      <small>
                        {z.site_name} · {z.camera_name || 'All site cameras'}
                      </small>
                      <span>
                        Required PPE: <strong>{z.required_ppe.replace(',', ' + ')}</strong>
                      </span>
                    </div>
                    <div className="zone-card-actions"><button className="btn secondary tiny" onClick={() => renameZone(z)} aria-label={`Rename zone ${z.name}`}>Rename</button><button className="btn secondary tiny" onClick={() => removeZone(z)} aria-label={`Remove zone ${z.name}`}>Remove</button><button className="btn" onClick={() => setEditingZone(z)}>Configure boundary</button></div>
                  </div>
                ))}
              </div>
              {archivedZones.length > 0 && <section className="panel removed-sites"><button className="text-link" onClick={() => setShowArchivedZones(!showArchivedZones)} aria-expanded={showArchivedZones}>{showArchivedZones ? 'Hide' : 'Show'} removed zones ({archivedZones.length})</button>{showArchivedZones && archivedZones.map(zone => <div className="removed-site-row" key={zone.id}><span><b>{zone.name}</b><small>{zone.site_name} · {zone.camera_archived_at ? 'Restore its camera first' : (zone.camera_name || 'All site cameras')}</small></span><button className="btn secondary tiny" disabled={Boolean(zone.camera_archived_at)} onClick={() => act(() => api(`/zones/${zone.id}/restore`, {method:'POST'}), 'Zone restored.')}>Restore</button></div>)}</section>}
            </>
          )}

          {/* ── Page: Model Registry ── */}
          {page === 'Model Registry' && (
            <>
              <Heading
                eyebrow="AI ARCHITECTURE"
                title="Model registry"
                desc="The same construction-trained BuildVision v0.3 checkpoint is used for all site types."
              />
              <div className="note">
                <Info size={17} />
                <span>
                  <b>Shared model:</b> BuildVision v0.3. Check Live Monitoring for actual readiness and supported PPE. Chemical and mining suitability is not established. The entries below are legacy registry records and are not used to select inference weights.
                </span>
              </div>
              <section className="panel table-panel">
                <table>
                  <thead>
                    <tr>
                      <th>MODEL</th>
                      <th>SITE TYPE</th>
                      <th>VERSION</th>
                      <th>WEIGHTS PATH</th>
                      <th>RECORDED STATUS</th>
                    </tr>
                  </thead>
                  <tbody>
                    {models.map((m) => (
                      <tr key={m.id}>
                        <td>
                          <b>{m.name}</b>
                        </td>
                        <td>{m.site_type}</td>
                        <td>{m.version}</td>
                        <td>{m.weights_path || 'OctaVision Hub'}</td>
                        <td>
                          <Pill value={m.status} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            </>
          )}

          {/* ── Page: Reports ── */}
          {page === 'Reports' && (
            <>
              <Heading eyebrow="SAFETY ANALYSIS" title="Safety reports" desc="Explore daily, weekly and monthly recorded events and current zone settings." />
              <section className="panel form report-controls">
                <div className="form-grid">
                  <Field label="Report period"><select value={reportPeriod} onChange={e => {setReportPeriod(e.target.value); setReport(null);}}><option value="daily">Today (UTC)</option><option value="weekly">Last 7 days</option><option value="monthly">Last 30 days</option></select></Field>
                  <Field label="Site"><select value={reportSite} onChange={e => {setReportSite(e.target.value); setReport(null);}}><option value="">All sites</option>{sites.map(site => <option key={site.id} value={site.id}>{site.name}</option>)}</select></Field>
                </div>
                <p className="report-method">The local report loads automatically. Generating the detailed report sends aggregate counts and dates to Google Gemini; no site names, footage or individual events are sent. Internet access and provider configuration are required.</p>
                <div className="form-actions"><button className="btn secondary" onClick={generateReport} disabled={reportBusy || aiBusy}>{reportBusy ? 'Loading…' : 'Refresh local report'}</button><button className="btn primary" onClick={generateGeminiReport} disabled={!report || reportBusy || aiBusy}>{aiBusy ? 'Generating report…' : 'Generate detailed report'}</button>{report && <button className="btn secondary" onClick={() => window.print()}>Print current view / PDF</button>}</div>
                {reportError && <p role="alert">{reportError}</p>}
              </section>
              {!report && !reportBusy && !reportError && <Empty title="Generate an analysis" text="Choose a period and site to review recorded events and current zone setup." />}
              {report && <div className="analysis-report">
                <div className="report-banner"><FileText /><div><b>{{daily:'Daily',weekly:'Weekly',monthly:'Monthly'}[report.period]} safety report</b><small>{report.start_date} to {report.end_date} · UTC · {reportSite ? sites.find(s => String(s.id) === reportSite)?.name : 'All sites'}</small></div><strong>{report.total_events}<small>recorded events</small></strong></div>
                <p className="report-method">Rule-based analysis of model and adapter events. {report.excluded_test_events} simulated/test event(s) excluded. Generated {fmt(report.generated_at)}.</p>
                <div className="report-view-tabs" role="group" aria-label="Report sections">{[['summary','Overview'],['gemini','Detailed report'],['trends','Site trends'],['details','Detailed records']].map(([key, label]) => <button type="button" key={key} className={reportView === key ? 'active' : ''} aria-pressed={reportView === key} onClick={() => setReportView(key)}>{label}{key === 'gemini' && report.ai_insights && <span className="report-ready">Ready</span>}</button>)}</div>
                {reportView === 'gemini' && <section className="panel gemini-report" aria-live="polite"><div className="gemini-report-head"><div><span className="eyebrow">SAFETY ANALYSIS</span><h2>Worksite safety report</h2><p>{report.start_date} – {report.end_date} · UTC · {reportSite ? sites.find(s => String(s.id) === reportSite)?.name : 'All sites'}</p></div><span className="gemini-badge">{report.total_events} EVENTS</span></div>{aiBusy ? <div className="gemini-empty" role="status">Generating your report. This can take up to 30 seconds…</div> : report.ai_error ? <div className="roi-warning" role="alert">Could not generate the detailed report: {report.ai_error} Your local report remains available.</div> : report.ai_insights ? <><DetailedReportData report={report}/><ReportNarrative content={report.ai_insights}/><p className="gemini-disclaimer">Recorded model and adapter events; test events excluded. Current zone settings do not establish historical coverage or compliance.</p></> : <div className="gemini-empty"><b>Your detailed report will appear here</b><p>Select Generate detailed report above to create an explanation for the selected period and site.</p></div>}</section>}
                {reportView === 'trends' && <SiteTrends apiBase={API} period={reportPeriod} siteId={reportSite} />}
                {reportView === 'summary' && <>
                <div className="analysis-grid"><section className="panel report-panel"><h2>Event status</h2><p>{report.open_events} currently open · {report.resolved_events} resolved</p><small>Status is current at generation time.</small></section><section className="panel report-panel"><h2>Equipment breakdown</h2>{report.by_equipment.length ? report.by_equipment.map(item => <p key={item.equipment}>{item.equipment.replaceAll('_', ' ')}: <b>{item.count}</b></p>) : <p>No recorded model or adapter events.</p>}</section></div>
                <div className="analysis-grid">
                  <section className="panel report-panel"><h2>Previous period</h2><p><b>{report.previous_period?.total_events ?? '—'}</b> recorded events from {report.previous_period?.start_date} to {report.previous_period?.end_date} UTC; current period: <b>{report.total_events}</b>.</p><small>Counts are not adjusted for monitoring hours and cannot prove a change in risk.</small></section>
                  <section className="panel report-panel"><h2>Evidence references</h2><p><b>{report.evidence_references?.linked ?? '—'}</b> events have an image reference · <b>{report.evidence_references?.missing ?? '—'}</b> have none.</p><small>File availability was not checked.</small></section>
                </div>
                <section className="panel report-panel"><h2>Insights & recommended checks</h2><ul>{report.recommendations.map((item, i) => <li key={i}>{item}</li>)}</ul></section></>}
                {reportView === 'details' && <>
                <section className="panel report-panel"><h2>Daily recorded events</h2><div className="report-trend">{(report.daily_trend || []).map(day => <div key={day.date} className="report-trend-item"><span>{day.date.slice(5)}</span><strong>{day.count}</strong></div>)}</div><small>UTC dates; excludes simulated and test events. Events may not represent distinct people.</small></section>
                <section className="panel report-panel"><h2>Site, camera & zone breakdown</h2>{report.by_location?.length ? report.by_location.map((row, i) => <div className="report-zone" key={`${row.site_id}-${row.camera_id}-${row.zone_id}-${i}`}><b>{row.site} · {row.camera} · {row.zone}</b><span>{row.count} recorded event(s)</span></div>) : <p>No recorded events in this period.</p>}</section>
                <section className="panel report-panel"><h2>Violation types by site</h2>{report.by_site_equipment?.length ? report.by_site_equipment.map(row => <div className="report-zone" key={`${row.site_id}-${row.equipment}`}><b>{row.site} · {row.equipment.replaceAll('_', ' ')}</b><span>{row.count} recorded event(s)</span></div>) : <p>No recorded model or adapter events in this period.</p>}</section>
                <section className="panel report-panel"><h2>Zone checks</h2><p>Current configuration, not historical monitoring status.</p>{report.zone_checks.length ? report.zone_checks.map(zone => <div className="report-zone" key={zone.zone_id}><b>{zone.site} · {zone.zone}</b><span>{zone.issues.length ? zone.issues.join(' ') : 'Boundary, camera assignment and enabled status are configured.'}</span></div>) : <p>No zones configured in this scope.</p>}</section>
                <section className="panel report-panel"><h2>Recent recorded events</h2>{report.recent_events.length ? report.recent_events.map(event => <div className="report-zone" key={event.id}><b>{event.ppe_type.replaceAll('_', ' ')} · {event.status}</b><span>{event.site_name} / {event.camera_name} / {event.zone_name} · {fmt(event.occurred_at)}</span></div>) : <p>No model or adapter events in this period.</p>}</section>
                </>}
              </div>}
            </>
          )}
        </div>

        <footer>
          <span>© 2026 OctaVision Safety Intelligence</span>
          <span>
            <i /> Modular Violation Engine · Real-Time CCTV Evidence Capture
          </span>
        </footer>
      </main>

      {/* ── Slide-over Detail Drawer (Requirement 5) ── */}
      {selectedViolation && (
        <div className="drawer-overlay" onClick={() => setSelectedViolation(null)}>
          <div className="drawer" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-header">
              <h2>Violation #{selectedViolation.id} Details</h2>
              <Pill value={selectedViolation.status} />
              <button
                className="drawer-close"
                onClick={() => setSelectedViolation(null)}
                title="Close drawer"
              >
                <X size={18} />
              </button>
            </div>

            <div className="drawer-body">
              {/* Evidence Snapshot */}
              <div className="drawer-snapshot">
                <EvidenceSnapshot key={selectedViolation.id} record={selectedViolation} />
              </div>

              {/* Forensic Details Fields Grid */}
              <div className="drawer-fields">
                <div className="drawer-field">
                  <label>Violation Type</label>
                  <span>
                    {selectedViolation.ppe_type === 'ppe_kit' ? 'PPE Kit Missing (Helmet + Vest)' : selectedViolation.ppe_type === 'helmet'
                      ? 'Helmet Not Detected'
                      : selectedViolation.ppe_type === 'vest'
                      ? 'Safety Vest Missing'
                      : selectedViolation.ppe_type}
                  </span>
                </div>

                <div className="drawer-field">
                  <label>Status</label>
                  <span>
                    <Pill value={selectedViolation.status} />
                  </span>
                </div>

                <div className="drawer-field">
                  <label>Camera</label>
                  <span>{selectedViolation.camera_name || `Camera #${selectedViolation.camera_id || '—'}`}</span>
                </div>

                <div className="drawer-field">
                  <label>Worksite</label>
                  <span>{selectedViolation.site_name || 'General Site'}</span>
                </div>

                <div className="drawer-field">
                  <label>Hazard Zone</label>
                  <span>{selectedViolation.zone_name || 'Unassigned hazard area'}</span>
                </div>

                <div className="drawer-field">
                  <label>Model Confidence</label>
                  <span>
                    {Number.isFinite(selectedViolation.confidence)
                      ? `${(selectedViolation.confidence * 100).toFixed(1)}%`
                      : 'Unavailable'}
                  </span>
                </div>

                <div className="drawer-field">
                  <label>Severity</label>
                  <span style={{ color: selectedViolation.severity === 'Critical' ? '#e25353' : '#d97706' }}>
                    {selectedViolation.severity || 'High'}
                  </span>
                </div>

                <div className="drawer-field">
                  <label>Violation Time</label>
                  <span>{fmt(selectedViolation.occurred_at)}</span>
                </div>
              </div>

              {/* Actions */}
              <div className="drawer-actions">
                {selectedViolation.status === 'Open' ? (
                  <button
                    className="btn primary"
                    disabled={busy}
                    onClick={() => resolveViolation(selectedViolation.id)}
                  >
                    <Check size={16} /> Mark as Resolved
                  </button>
                ) : (
                  <button
                    className="btn secondary"
                    disabled={busy}
                    onClick={() => reopenViolation(selectedViolation.id)}
                  >
                    Reopen Violation
                  </button>
                )}

                {isLocalSnapshot(selectedViolation.snapshot_path) && (
                  <a
                    href={`${API_BASE}${selectedViolation.snapshot_path}`}
                    target="_blank"
                    rel="noreferrer"
                    className="btn secondary"
                    style={{ textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: 6 }}
                  >
                    <ExternalLink size={15} /> Open full evidence image
                  </a>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

/* ── UI Components ── */
function Heading({ eyebrow, title, desc, action }) {
  return (
    <div className="heading">
      <div>
        <label>{eyebrow}</label>
        <h1>{title}</h1>
        <p>{desc}</p>
      </div>
      {action}
    </div>
  );
}

function Field({ label, children }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
    </label>
  );
}

function Pill({ value }) {
  const c = ['Open', 'Active'].includes(value)
    ? 'bad'
    : ['Resolved', 'Acknowledged'].includes(value)
    ? 'good'
    : 'neutral';
  return (
    <span className={`pill ${c}`}>
      <i />
      {value}
    </span>
  );
}

function DetailedReportData({report}) {
  const siteMap = new Map();
  (report.by_site_equipment || []).forEach(row => {
    const site = siteMap.get(row.site_id) || {id:row.site_id, name:row.site, total:0, types:[]};
    site.total += row.count; site.types.push(row); siteMap.set(row.site_id, site);
  });
  const siteRows = [...siteMap.values()].sort((a,b) => b.total - a.total || a.name.localeCompare(b.name));
  const maxSite = Math.max(1, ...siteRows.map(site => site.total));
  return <div className="report-data-overview">
    <div className="report-data-metrics"><div><small>RECORDED EVENTS</small><strong>{report.total_events}</strong></div><div><small>OPEN</small><strong>{report.open_events}</strong></div><div><small>RESOLVED</small><strong>{report.resolved_events}</strong></div><div><small>TESTS EXCLUDED</small><strong>{report.excluded_test_events}</strong></div></div>
    <div className="report-data-grid"><div className="report-data-card"><h3>Recorded events by site</h3>{siteRows.length ? <div className="report-site-bars">{siteRows.map(site => <div className="report-site-bar" key={site.id}><div><b>{site.name}</b><strong>{site.total}</strong></div><span><i style={{width:`${100 * site.total / maxSite}%`}} /></span></div>)}</div> : <p>No recorded events for this period.</p>}</div>
    <div className="report-data-card"><h3>Recorded event trend</h3><div className="report-data-chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={report.daily_trend || []} margin={{top:5,right:5,left:-25,bottom:0}}><CartesianGrid strokeDasharray="3 5" vertical={false} stroke="#e9edf3"/><XAxis dataKey="date" tickFormatter={date => date.slice(5)} minTickGap={22} tick={{fontSize:10}} axisLine={false} tickLine={false}/><YAxis allowDecimals={false} tick={{fontSize:10}} axisLine={false} tickLine={false}/><Tooltip/><Bar dataKey="count" name="Recorded events" fill="#3778e7" radius={[4,4,0,0]} isAnimationActive={false}/></BarChart></ResponsiveContainer></div><small>UTC calendar days · excludes simulated/test events</small></div></div>
    <div className="report-data-card report-site-table"><h3>Violation types by site</h3>{siteRows.length ? <table><thead><tr><th>Site</th><th>Violation types</th><th>Events</th></tr></thead><tbody>{siteRows.map(site => <tr key={site.id}><td>{site.name}</td><td>{site.types.map(type => `${type.equipment.replaceAll('_',' ')}: ${type.count}`).join(' · ')}</td><td>{site.total}</td></tr>)}</tbody></table> : <p>No recorded events in this period.</p>}</div>
    <div className="report-data-card"><h3>Current zone configuration</h3><p>Site and zone settings at the time this report was generated.</p>{report.zone_checks?.length ? report.zone_checks.map(zone => <div className="report-zone" key={zone.zone_id}><b>{zone.site} · {zone.zone}</b><span>{zone.issues.length ? zone.issues.join(' ') : 'Boundary, camera assignment and enabled status are configured.'}</span></div>) : <p>No zones configured in this scope.</p>}</div>
  </div>;
}

function ReportNarrative({content}) {
  const lines = String(content || '').replace(/\r\n/g, '\n').split('\n');
  const blocks = []; let list = null;
  const inline = (value) => value.split(/(\*\*[^*]+\*\*)/g).map((part, i) => part.startsWith('**') && part.endsWith('**') ? <strong key={i}>{part.slice(2, -2)}</strong> : part.replace(/^\*([^*]+)\*$/, '$1'));
  const flush = () => { if (list) { const Tag = list.type === 'ordered' ? 'ol' : 'ul'; blocks.push(<Tag key={`list-${blocks.length}`}>{list.items.map((item, i) => <li key={i}>{inline(item)}</li>)}</Tag>); list = null; } };
  lines.forEach(raw => {
    const line = raw.trim();
    if (!line || /^[-*_]{3,}$/.test(line)) { flush(); return; }
    const heading = line.match(/^#{1,6}\s+(.+)$/);
    if (heading) { flush(); blocks.push(<h3 key={`heading-${blocks.length}`}>{inline(heading[1].replace(/\s+#+$/, ''))}</h3>); return; }
    const item = line.match(/^(?:([-*+])\s+|(\d+)[.)]\s+)(.+)$/);
    if (item) { const type = item[2] ? 'ordered' : 'unordered'; if (list && list.type !== type) flush(); if (!list) list = {type, items:[]}; list.items.push(item[3]); return; }
    flush(); blocks.push(<p key={`paragraph-${blocks.length}`}>{inline(line)}</p>);
  });
  flush();
  return <div className="gemini-narrative">{blocks}</div>;
}

function isLocalSnapshot(path) {
  return typeof path === 'string' && /^\/api\/snapshots\/[a-zA-Z0-9_.-]+$/.test(path) && !path.includes('..');
}

function AlertEvidenceThumbnail({ alert, onOpen }) {
  const [failed, setFailed] = useState(false);
  const available = isLocalSnapshot(alert.snapshot_path) && !failed;
  return <button type="button" className="alert-evidence-thumbnail" onClick={onOpen} aria-label={`View evidence for alert ${alert.id}`}>
    {available ? <img src={`${API_BASE}${alert.snapshot_path}`} alt="" onError={() => setFailed(true)} /> : <span>Evidence unavailable</span>}
    {available && <span className="alert-evidence-zoom"><Eye size={13} /> View</span>}
  </button>;
}

function EvidenceSnapshot({record}) {
  const [failed, setFailed] = useState(false);
  if (!isLocalSnapshot(record.snapshot_path) || failed) return <div className="drawer-snapshot-empty"><Video size={36} style={{marginBottom:8,opacity:.5}}/><p>Local evidence image unavailable for this event.</p></div>;
  return <img src={`${API_BASE}${record.snapshot_path}`} alt={`Evidence snapshot ${record.id}`} onError={() => setFailed(true)} />;
}

function Empty({ title, text }) {
  return (
    <div className="empty">
      <ClipboardList size={26} />
      <b>{title}</b>
      <p>{text}</p>
    </div>
  );
}

/* ── Rich Violation Cards List (Requirement 5) ── */
function ViolationCardsList({ violations, onSelect, onResolve }) {
  if (!violations.length) {
    return <Empty title="No violations found" text="Simulate or detect an event to view evidence records." />;
  }

  return (
    <div className="violation-list">
      {violations.map((v) => {
        const isHelmet = v.ppe_type === 'ppe_kit' || (v.ppe_type || '').includes('helmet');
        const ppeTitle = v.ppe_type === 'ppe_kit' ? 'PPE kit missing (helmet + vest)' : v.ppe_type ? `${v.ppe_type.replaceAll('_', ' ').replaceAll(',', ' + ')} missing` : 'PPE event';
        const camLabel = v.camera_name || `Camera #${v.camera_id || '—'}`;
        const timeFormatted = v.occurred_at
          ? new Date(v.occurred_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
          : '—';

        return (
          <div
            className="violation-card"
            key={v.id}
            onClick={() => onSelect(v)}
            title="View captured evidence details"
            role="button" tabIndex={0}
            onKeyDown={(e) => { if (e.target === e.currentTarget && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); onSelect(v); } }}
          >
            {/* Color accent bar */}
            <div className={`violation-card-accent ${v.status === 'Open' ? 'open' : 'resolved'}`} />

            <div className="violation-card-body">
              {/* Icon */}
              <div className={`violation-card-icon ${isHelmet ? 'helmet' : 'vest'}`}>
                {isHelmet ? <HardHat size={20} /> : <AlertTriangle size={20} />}
              </div>

              {/* Title & Metadata */}
              <div className="violation-card-info">
                <div className="violation-card-type">{ppeTitle} <span className="record-id">#{v.id}</span> {['simulated','api_test'].includes(v.source) && <span className="record-test">{v.source === 'simulated' ? 'SIMULATED' : 'TEST'}</span>}</div>
                <div className="violation-card-meta">
                  <span>
                    <Video size={12} /> {camLabel}
                  </span>
                  <span>·</span>
                  <span>
                    <Clock3 size={12} /> {timeFormatted}
                  </span>
                  <span>·</span>
                  <span>{v.site_name || 'Site'}</span>
                  {v.zone_name && (
                    <>
                      <span>·</span>
                      <span>{v.zone_name}</span>
                    </>
                  )}
                </div>
              </div>
            </div>

            {/* Right side: Status, Confidence & Quick Resolve */}
            <div className="violation-card-right" onClick={(e) => e.stopPropagation()}>
              <Pill value={v.status} />
              <span className="violation-card-conf">
                {v.confidence ? `${(v.confidence * 100).toFixed(0)}% Conf` : ''}
              </span>
              {v.status === 'Open' && onResolve && (
                <button
                  className="btn tiny secondary"
                  onClick={() => onResolve(v.id)}
                  title="Resolve this violation"
                >
                  Resolve
                </button>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function week(rows) {
  const map = new Map(rows.map((r) => [r.day, r]));
  return Array.from({ length: 7 }, (_, i) => {
    const d = new Date();
    d.setUTCDate(d.getUTCDate() - 6 + i);
    const k = d.toISOString().slice(0, 10);
    const row = map.get(k) || {};
    return { day: k, label: d.toLocaleDateString(undefined, { weekday: 'short', timeZone: 'UTC' }), count: row.count || 0, test_count: row.test_count || 0 };
  });
}
