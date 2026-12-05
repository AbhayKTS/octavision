from flask import Flask, jsonify, request, send_from_directory, Response
from flask_cors import CORS
from pathlib import Path
from datetime import datetime, date
import base64
import logging
import threading
import sqlite3, uuid
import math
import json
import hashlib
import os
import ipaddress
import requests

import cv2
import numpy as np
# Ultralytics is lazy-loaded on first inference request
from violation_service import ViolationManagementService
from site_profiles import SITE_PPE, supported, process_boxes, normalize
from roi_service import validate_geometry
from monitoring_policy import resolve_camera, apply_policy
from report_service import generate_report, generate_site_trends
from ai_report_service import generate_ai_insights, generate_gemini_insights, AIReportError
from pi_config import get_pi_config, check_pi_status, PI_STREAM_URL
from pi_camera_worker import PiCameraWorker
from camera_monitor import MonitorManager, camera_source
import remote_storage
from hardware_alerts import hardware

logger = logging.getLogger("octavision.api")

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SNAPS = DATA / "snapshots"
DB_PATH = DATA / "octavision.db"
app = Flask(__name__)
CORS(app, resources={r"/api/*": {"origins": "*"}})

# Modular Violation Management Service
violation_service = ViolationManagementService(DB_PATH, SNAPS, cooldown_secs=20)

def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")

@app.get('/api/hardware/status')
def hardware_status():
    return jsonify(hardware.status())

def dbconn():
    if remote_storage.enabled(): return remote_storage.Connection()
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c

def init_db():
    if not remote_storage.enabled(): SNAPS.mkdir(parents=True, exist_ok=True)
    violation_service.db_path = DB_PATH
    with dbconn() as d:
        d.executescript("""
        CREATE TABLE IF NOT EXISTS sites(id INTEGER PRIMARY KEY, name TEXT NOT NULL, site_type TEXT NOT NULL, location TEXT DEFAULT '', created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS cameras(id INTEGER PRIMARY KEY, site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE, name TEXT NOT NULL, source_type TEXT NOT NULL DEFAULT 'simulated', source_url TEXT DEFAULT '', status TEXT NOT NULL DEFAULT 'Demo', created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS zones(id INTEGER PRIMARY KEY, site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE, camera_id INTEGER REFERENCES cameras(id) ON DELETE SET NULL, name TEXT NOT NULL, required_ppe TEXT NOT NULL DEFAULT 'helmet', created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS violations(id INTEGER PRIMARY KEY, event_key TEXT NOT NULL UNIQUE, site_id INTEGER NOT NULL REFERENCES sites(id), camera_id INTEGER REFERENCES cameras(id) ON DELETE SET NULL, zone_id INTEGER REFERENCES zones(id) ON DELETE SET NULL, ppe_type TEXT NOT NULL, severity TEXT NOT NULL DEFAULT 'High', confidence REAL NOT NULL DEFAULT .93, status TEXT NOT NULL DEFAULT 'Open', snapshot_path TEXT DEFAULT '', occurred_at TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'simulated');
        CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY, violation_id INTEGER NOT NULL REFERENCES violations(id) ON DELETE CASCADE, message TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Active', created_at TEXT NOT NULL, acknowledged_at TEXT);
        CREATE TABLE IF NOT EXISTS model_registry(id INTEGER PRIMARY KEY, name TEXT NOT NULL, site_type TEXT NOT NULL, version TEXT NOT NULL, status TEXT NOT NULL, weights_path TEXT DEFAULT '');
        """)
        # Additive migrations preserve existing deployments and historical events.
        for table, column, declaration in (
            ('zones', 'geometry', 'TEXT'),
            ('zones', 'enabled', 'INTEGER NOT NULL DEFAULT 1'),
            ('zones', 'updated_at', 'TEXT'),
            ('sites', 'required_ppe', 'TEXT'),
            ('sites', 'archived_at', 'TEXT'),
            ('cameras', 'archived_at', 'TEXT'),
            ('zones', 'archived_at', 'TEXT'),
        ):
            columns = {row[1] for row in d.execute(f"PRAGMA table_info({table})")}
            if column not in columns:
                d.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")
        if d.execute("SELECT COUNT(*) FROM sites").fetchone()[0] == 0:
            t=now()
            d.execute("INSERT INTO sites(name,site_type,location,created_at) VALUES(?,?,?,?)",("Demo Construction Site","construction","Local demo",t))
            sid=d.execute("SELECT last_insert_rowid()").fetchone()[0]
            d.execute("INSERT INTO cameras(site_id,name,source_type,status,created_at) VALUES(?,?,?,?,?)",(sid,"Camera 01 — Demo","simulated","Demo",t))
            cid=d.execute("SELECT last_insert_rowid()").fetchone()[0]
            d.execute("INSERT INTO zones(site_id,camera_id,name,required_ppe,created_at) VALUES(?,?,?,?,?)",(sid,cid,"Main Hazard Zone","helmet",t))
            for name,typ in [("General Model","general"),("Construction Site Model","construction"),("Road Construction Model","road"),("Chemical Factory Model","chemical"),("Mining & Quarry Model","mining")]:
                d.execute("INSERT INTO model_registry(name,site_type,version,status) VALUES(?,?,?,?)",(name,typ,"not-connected","Planned"))

        # Auto-register Raspberry Pi 5 hardware relay camera if not present
        rpi_cam = d.execute("SELECT id FROM cameras WHERE source_type='rpi'").fetchone()
        if not rpi_cam:
            first_site = d.execute("SELECT id FROM sites WHERE archived_at IS NULL ORDER BY id ASC LIMIT 1").fetchone()
            if first_site:
                t = now()
                d.execute(
                    "INSERT INTO cameras(site_id,name,source_type,source_url,status,created_at) VALUES(?,?,?,?,?,?)",
                    (first_site[0], "Raspberry Pi 5 — Live Video Relay", "rpi", PI_STREAM_URL, "Active", t)
                )
        d.commit()

def obj(r): return dict(r) if r else None
def err(msg, code=400): return jsonify({"error":msg}),code


# Model-independent detection ingestion.
# Only a normalized "no_helmet" prediction creates a violation and alert.
HELMET_LABELS = {"helmet", "with_helmet", "helmet_detected", "hardhat"}
NO_HELMET_LABELS = {"no_helmet", "no-helmet", "without_helmet", "helmet_missing", "no_hardhat"}
VEST_LABELS = {"vest", "safety_vest", "with_vest"}
NO_VEST_LABELS = {"no_vest", "no-vest", "without_vest", "vest_missing"}
INFERENCE_LABEL_MAP = {
    "helmet": "helmet",
    "hardhat": "helmet",
    "with_helmet": "helmet",
    "helmet_detected": "helmet",
    "no_helmet": "no_helmet",
    "no-helmet": "no_helmet",
    "without_helmet": "no_helmet",
    "helmet_missing": "no_helmet",
    "vest": "vest",
    "safety_vest": "vest",
    "with_vest": "vest",
    "no_vest": "no_vest",
    "no-vest": "no_vest",
    "without_vest": "no_vest",
    "vest_missing": "no_vest",
    "person": "person",
    "human": "person",
    "worker": "person",
}

MODEL_INFERENCE_LOCK = threading.Lock()

MODEL_RUNTIME = {
    "instances": {},
    "lock": threading.Lock(),
}

# In-memory cooldown store: {camera_id: {ppe_type: last_event_unix_time}}
# Prevents duplicate violations for the same camera+PPE within 30 seconds.
VIOLATION_COOLDOWNS: dict = {}
VIOLATION_COOLDOWN_SECS = 30
COOLDOWN_LOCK = threading.Lock()

SUPPORTED_SITE_TYPES = {"construction", "chemical", "road", "mining", "general"}

BUILDVISION_MODEL = ROOT.parent / 'weights' / 'buildvision-hazards-v0.3.pt'
BUILDVISION_SHA256 = 'ab31a6b2ddcd21a081d6393a11e8062a058c218c333be11481fc0678a9c67e2e'

def normalize_label(value):
    label = str(value or "").strip().lower().replace(" ", "_")
    if label in HELMET_LABELS:
        return "helmet_detected"
    if label in NO_HELMET_LABELS:
        return "helmet_missing"
    return None


def _resolve_site_type(value):
    site_type = str(value or "construction").strip().lower()
    return site_type if site_type in SUPPORTED_SITE_TYPES else None


def _get_model(site_type="construction"):
    """Use the pinned public BuildVision model; never fall back to old weights."""
    path = BUILDVISION_MODEL
    if not path.is_file():
        return None, None, 'BuildVision v0.3 is not installed. Run python tools/install_construction_model.py --activate from the project folder, then restart the backend.'
    with MODEL_RUNTIME['lock']:
        try:
            stat = path.stat()
            key = f'{path.resolve()}|{stat.st_size}|{stat.st_mtime_ns}'
            if key not in MODEL_RUNTIME['instances']:
                digest = hashlib.sha256()
                with path.open('rb') as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                        digest.update(chunk)
                if digest.hexdigest() != BUILDVISION_SHA256:
                    return None, str(path), 'BuildVision model checksum mismatch. Check the installed file; old weights will not be loaded.'
                from ultralytics import YOLO
                MODEL_RUNTIME['instances'] = {key: YOLO(str(path.resolve()))}
            return MODEL_RUNTIME['instances'][key], str(path.resolve()), None
        except Exception as exc:
            return None, str(path), f'Could not load BuildVision model: {exc}'


def _is_rpi_camera(cid):
    if not cid:
        return False
    try:
        with dbconn() as d:
            row = d.execute("SELECT source_type FROM cameras WHERE id=?", (int(cid),)).fetchone()
            return bool(row and row["source_type"] == "rpi")
    except Exception:
        return False


def _decode_image_from_request():
    if "file" in request.files:
        uploaded = request.files["file"]
        raw = uploaded.read()
        if not raw:
            return None, "Uploaded file is empty."
        array = np.frombuffer(raw, dtype=np.uint8)
        image = cv2.imdecode(array, cv2.IMREAD_COLOR)
        if image is None:
            return None, "Unable to decode uploaded image."
        return image, None

    payload = request.get_json(silent=True) or {}
    if request.form:
        payload = request.form.to_dict()

    source = str(payload.get("source") or "").strip().lower()
    cid = payload.get("camera_id")

    # If stream source is Raspberry Pi 5
    if source in {"rpi", "pi", "raspberry_pi"} or (cid and _is_rpi_camera(cid)):
        worker = PiCameraWorker.get_instance()
        success, frame, _ = worker.get_latest_frame()
        if not success or frame is None:
            return None, "Raspberry Pi stream is currently offline or unreachable."
        return frame, None

    image_data = str(payload.get("image_data") or "").strip()
    if not image_data:
        return None, "Send multipart file, base64 image_data, or source='rpi'."

    try:
        base64_part = image_data.split(",", 1)[1] if "," in image_data else image_data
        binary = base64.b64decode(base64_part)
        array = np.frombuffer(binary, dtype=np.uint8)
        image = cv2.imdecode(array, cv2.IMREAD_COLOR)
    except Exception:
        return None, "Invalid base64 image_data."

    if image is None:
        return None, "Unable to decode image_data."
    return image, None


def _normalize_inference_label(raw_label):
    key = str(raw_label or "").strip().lower().replace(" ", "_")
    return INFERENCE_LABEL_MAP.get(key, key)


def _run_inference(image, site_type="construction", conf=0.25, iou=0.45, config=None):
    model, weights_path, model_error = _get_model(site_type=site_type)
    if model_error:
        return None, model_error

    # Respect the requested threshold; lower values can increase false positives.
    with MODEL_INFERENCE_LOCK:
        result = model.predict(source=image, conf=float(conf), iou=iou, verbose=False, max_det=60)[0]
    required = sorted(set(config['required_ppe']) | {p for z in config['zones'] for p in z['required_ppe']}) if config else None
    counts, detections = process_boxes(result.boxes, result.names, site_type, required)
    # Diagnostic counts describe detector output before camera/zone filtering.
    raw_person_count = counts.get('person', 0)
    raw_ppe_count = sum(1 for det in detections if det['normalized_label'] != 'person')
    if config:
        counts, detections = apply_policy(detections, config, int(result.orig_shape[1]), int(result.orig_shape[0]))
    return {
        "site_type": site_type,
        "model_name": "BuildVision v0.3 (construction PPE)",
        "weights_path": weights_path,
        "image": {"width": int(result.orig_shape[1]), "height": int(result.orig_shape[0])},
        "required_ppe": required if required is not None else list(SITE_PPE[site_type]),
        "capabilities": supported(result.names, site_type, required),
        "roi_warning": bool(config and not config["zones"]),
        "zones": ([{'id': z['id'], 'geometry': z['geometry']} for z in config['zones']] if config else []),
        "diagnostics": {
            "raw_person_detections": raw_person_count,
            "raw_ppe_detections": raw_ppe_count,
            "persons_inside": counts.get('person', 0),
            "active_zones": len(config['zones']) if config else 0,
            "person_class_supported": 'person' in {normalize(name) for name in (result.names.values() if isinstance(result.names, dict) else result.names)},
        },
        "counts": counts,
        "has_violation": any(d["is_violation"] for d in detections),
        "detections": detections,
    }, None

def _pending_configuration(d, camera_id):
    """Fail closed while new policy/geometry storage is not yet enforced."""
    camera = d.execute('SELECT c.id, s.required_ppe, s.archived_at FROM cameras c JOIN sites s ON s.id=c.site_id WHERE c.id=?', (camera_id,)).fetchone()
    if not camera:
        return None
    if camera['archived_at'] is not None:
        return 'This site is archived; restore it to resume monitoring.'
    if camera['required_ppe'] is not None:
        return 'Configured site PPE policy is not yet enforced; monitoring is disabled.'
    if d.execute('SELECT 1 FROM zones WHERE archived_at IS NULL AND updated_at IS NOT NULL AND (camera_id=? OR (camera_id IS NULL AND site_id=(SELECT site_id FROM cameras WHERE id=?))) LIMIT 1', (camera_id, camera_id)).fetchone():
        return 'Configured zone settings are not yet enforced; monitoring is disabled.'
    return None


@app.get("/api/health")
def health():
    if remote_storage.enabled(): remote_storage.request('GET','/v1/health')
    return jsonify({"ok":True,"service":"OctaVision API","storage":"laptop" if remote_storage.enabled() else "local", "time":now()})

@app.get('/api/storage/status')
def storage_status():
    if remote_storage.enabled(): remote_storage.request('GET','/v1/health')
    return jsonify({'online':True, 'location':'laptop' if remote_storage.enabled() else 'local'})


def _pi_worker_request(path, *, payload=None, params=None):
    """Call the configured Pi over a private IPv4/IPv6 address only."""
    from urllib.parse import urlsplit
    url = os.environ.get('OCTAVISION_PI_WORKER_URL', '').rstrip('/')
    token = os.environ.get('OCTAVISION_PI_TOKEN', '')
    if not url or not token:
        raise ValueError('Pi worker URL and token must both be configured.')
    parsed = urlsplit(url)
    try:
        address = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        raise ValueError('Pi worker URL must use a private IP address.')
    if parsed.scheme != 'http' or not (address.is_private or address.is_loopback) or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
        raise ValueError('Pi worker URL must be an HTTP URL on the private LAN.')
    session = requests.Session()
    session.trust_env = False
    response = session.request('POST' if payload is not None else 'GET', url + path,
                               headers={'Authorization': 'Bearer ' + token}, json=payload,
                               params=params, timeout=(3, 60), allow_redirects=False)
    response.raise_for_status()
    return response.json()

@app.get("/api/model/status")
def model_status():
    site_type = _resolve_site_type(request.args.get("site_type", "construction"))
    if not site_type:
        return err("site_type must be one of construction, chemical, road, mining, general.")

    if os.environ.get('OCTAVISION_PI_WORKER_URL'):
        try:
            return jsonify(_pi_worker_request('/status', params={'site_type': site_type}))
        except (ValueError, requests.RequestException) as exc:
            return jsonify(ready=False, site_type=site_type, error='Pi inference worker unavailable. Check its connection and token.'), 200
    model, path, model_error = _get_model(site_type=site_type)
    if model_error:
        return jsonify({"ready": False, "site_type": site_type, "error": model_error}), 200
    return jsonify({
        "ready": model is not None,
        "site_type": site_type,
        "model_name": "BuildVision v0.3 (construction PPE)",
        "weights_path": path,
        "required_ppe": list(SITE_PPE[site_type]),
        "capabilities": supported(model.names, site_type),
    })


@app.post("/api/model/infer")
def model_infer():
    image, decode_error = _decode_image_from_request()
    if decode_error:
        return err(decode_error)

    payload = request.get_json(silent=True) or {}
    if request.form:
        payload = request.form.to_dict()

    try:
        conf = float(payload.get("confidence", 0.25))
        iou = float(payload.get("iou", 0.45))
    except (ValueError, TypeError):
        return err("confidence and iou must be numbers.")

    config = None
    camera_id = payload.get('camera_id')
    if camera_id not in (None, ''):
        try:
            active_worker = monitors.get(int(camera_id))
        except (ValueError, TypeError):
            return err('camera_id must be an integer.')
        if active_worker and active_worker.thread.is_alive():
            return err('This camera is already managed by background monitoring. Stop it before browser-driven detection.', 409)
    if camera_id not in (None, ''):
        try:
            camera_id = int(camera_id)
        except (ValueError, TypeError):
            return err('camera_id must be an integer.')
        with dbconn() as d:
            try:
                config = resolve_camera(d, camera_id)
            except (ValueError, TypeError, KeyError):
                return err('Invalid stored camera configuration.', 409)
            if not config:
                return err('Camera not found.', 404)
        payload['site_type'] = config['site_type']
    site_type = _resolve_site_type(payload.get("site_type", "construction"))
    if not site_type:
        return err("site_type must be one of construction, chemical, road, mining, general.")

    if not 0 <= conf <= 1:
        return err("confidence must be between 0 and 1.")
    if not 0 <= iou <= 1:
        return err("iou must be between 0 and 1.")

    try:
        if os.environ.get('OCTAVISION_PI_WORKER_URL'):
            encoded, jpeg = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 90])
            if not encoded:
                return err('Could not encode frame for Pi inference.', 503)
            inference = _pi_worker_request('/infer', payload={
                'image': base64.b64encode(jpeg.tobytes()).decode('ascii'),
                'site_type': site_type, 'confidence': conf, 'iou': iou, 'config': config,
            })
            infer_error = None
        else:
            inference, infer_error = _run_inference(image, site_type=site_type, conf=conf, iou=iou, config=config)
    except Exception as exc:
        return err(f"Inference failed: {exc}", 503)
    if infer_error:
        return err(infer_error, 503)

    # Avoid recording a browser frame if background monitoring started meanwhile.
    if camera_id not in (None, ''):
        worker = monitors.get(int(camera_id))
        if worker and worker.thread.is_alive(): return err('Background monitoring started for this camera.', 409)
    # Automatic violation recording & forensic evidence capture if camera_id provided
    recorded_violations = []
    cid = payload.get("camera_id")
    if cid and inference.get("has_violation"):
        try:
            with dbconn() as d:
                cam = d.execute("SELECT * FROM cameras WHERE id=?", (int(cid),)).fetchone()
            if cam:
                res = violation_service.process_frame_detections(
                    site_id=cam["site_id"],
                    camera_id=cam["id"],
                    detections=inference.get("detections", []),
                    image_input=image,
                )
                recorded_violations = res.get("created", [])
        except remote_storage.StorageUnavailable:
            return err('Laptop storage is offline or unavailable. Events cannot be saved.', 503)
        except Exception:
            logger.exception("Error processing inference violations")
            return err("Could not persist detected violations.", 503)

    return jsonify({"ok": True, **inference, "recorded_violations": recorded_violations})

@app.get("/api/dashboard")
def dashboard():
    today=date.today().isoformat()
    with dbconn() as d:
        stats={
            "violations_today":d.execute("SELECT COUNT(*) FROM violations WHERE date(occurred_at)=?",(today,)).fetchone()[0],
            "open_violations":d.execute("SELECT COUNT(*) FROM violations WHERE status='Open'").fetchone()[0],
            "active_alerts":d.execute("SELECT COUNT(*) FROM alerts WHERE status='Active'").fetchone()[0],
            "sites":d.execute("SELECT COUNT(*) FROM sites WHERE archived_at IS NULL").fetchone()[0],
            "cameras":d.execute("SELECT COUNT(*) FROM cameras c JOIN sites s ON s.id=c.site_id WHERE s.archived_at IS NULL AND c.archived_at IS NULL").fetchone()[0]}
        recent=d.execute("""SELECT v.*,s.name site_name,c.name camera_name,z.name zone_name FROM violations v JOIN sites s ON s.id=v.site_id LEFT JOIN cameras c ON c.id=v.camera_id LEFT JOIN zones z ON z.id=v.zone_id ORDER BY v.id DESC LIMIT 8""").fetchall()
        daily=d.execute("""SELECT date(occurred_at) day, COUNT(*) count,
            SUM(CASE WHEN source IN ('model', 'adapter') THEN 1 ELSE 0 END) model_count,
            SUM(CASE WHEN source IN ('simulated', 'api_test') THEN 1 ELSE 0 END) test_count,
            SUM(CASE WHEN source NOT IN ('model', 'adapter', 'simulated', 'api_test') OR source IS NULL THEN 1 ELSE 0 END) other_count
            FROM violations WHERE date(occurred_at) BETWEEN date('now','-6 days') AND date('now')
            GROUP BY date(occurred_at) ORDER BY day""").fetchall()
    return jsonify({"stats":stats,"recent_violations":[obj(x) for x in recent],"daily_counts":[obj(x) for x in daily]})

@app.get("/api/sites")
def sites():
    with dbconn() as d: rows=d.execute("SELECT s.*, (SELECT COUNT(*) FROM cameras c WHERE c.site_id=s.id AND c.archived_at IS NULL) camera_count FROM sites s WHERE s.archived_at IS NULL ORDER BY s.id").fetchall()
    return jsonify([obj(x) for x in rows])

@app.post("/api/sites")
def add_site():
    x=request.get_json(silent=True) or {}; name=str(x.get("name","")).strip(); typ=str(x.get("site_type","construction")); loc=str(x.get("location","")).strip()
    if not name: return err("Site name is required.")
    if typ not in {"construction","road","chemical","mining","general"}: return err("Invalid site type.")
    with dbconn() as d:
        cur=d.execute("INSERT INTO sites(name,site_type,location,created_at) VALUES(?,?,?,?)",(name,typ,loc,now())); d.commit()
        return jsonify(obj(d.execute("SELECT * FROM sites WHERE id=?",(cur.lastrowid,)).fetchone())),201

@app.patch('/api/sites/<int:sid>')
def update_site(sid):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not payload or set(payload) - {'name', 'site_type', 'location'}:
        return err('Provide name, site_type and/or location.')
    values = {}
    for key in ('name', 'site_type', 'location'):
        if key in payload:
            if not isinstance(payload[key], str):
                return err(f'{key} must be a string.')
            values[key] = payload[key].strip()
    if 'name' in values and not values['name']:
        return err('Site name is required.')
    if 'site_type' in values and values['site_type'] not in SUPPORTED_SITE_TYPES:
        return err('Invalid site type.')
    with dbconn() as d:
        cur = d.execute('UPDATE sites SET ' + ', '.join(k + '=?' for k in values) + ' WHERE id=? AND archived_at IS NULL', (*values.values(), sid))
        if not cur.rowcount:
            return err('Site not found.', 404)
        d.commit()
        return jsonify(obj(d.execute('SELECT * FROM sites WHERE id=?', (sid,)).fetchone()))


@app.delete('/api/sites/<int:sid>')
def archive_site(sid):
    # Archive rather than cascade-delete cameras, zones and historical evidence.
    with dbconn() as d:
        cur = d.execute('UPDATE sites SET archived_at=? WHERE id=? AND archived_at IS NULL', (now(), sid))
        if not cur.rowcount:
            return err('Site not found.', 404)
        d.commit()
    with monitors.lock:
        workers = [w for w in monitors.workers.values() if w.camera['site_id'] == sid]
    for worker in workers: worker.stop()
    return jsonify({'id': sid, 'archived': True})


@app.get('/api/sites/archived')
def archived_sites():
    with dbconn() as d:
        return jsonify([obj(row) for row in d.execute('SELECT * FROM sites WHERE archived_at IS NOT NULL ORDER BY name')])


@app.post('/api/sites/<int:sid>/restore')
def restore_site(sid):
    with dbconn() as d:
        cur = d.execute('UPDATE sites SET archived_at=NULL WHERE id=? AND archived_at IS NOT NULL', (sid,))
        if not cur.rowcount:
            return err('Archived site not found.', 404)
        d.commit()
    return jsonify({'id': sid, 'restored': True})


PPE_CATALOG = frozenset(p for requirements in SITE_PPE.values() for p in requirements)


def _parse_ppe(value):
    if isinstance(value, str):
        value = [x.strip() for x in value.split(',') if x.strip()]
    if not isinstance(value, list) or any(not isinstance(x, str) or x not in PPE_CATALOG for x in value):
        raise ValueError('required_ppe must be a list of supported equipment identifiers.')
    if len(set(value)) != len(value):
        raise ValueError('required_ppe must not contain duplicates.')
    return value


@app.patch('/api/sites/<int:sid>/policy')
def update_site_policy(sid):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or 'required_ppe' not in payload:
        return err('required_ppe is required.')
    try:
        ppe = _parse_ppe(payload['required_ppe']) if payload['required_ppe'] is not None else None
    except ValueError as exc:
        return err(str(exc))
    with dbconn() as d:
        cur = d.execute('UPDATE sites SET required_ppe=? WHERE id=?', (json.dumps(ppe) if ppe is not None else None, sid))
        if not cur.rowcount:
            return err('Site not found.', 404)
        d.commit()
    return jsonify({'id': sid, 'required_ppe': ppe})


@app.get("/api/cameras")
def cameras():
    with dbconn() as d: rows=d.execute("SELECT c.*,s.name site_name FROM cameras c JOIN sites s ON s.id=c.site_id WHERE s.archived_at IS NULL AND c.archived_at IS NULL ORDER BY c.id").fetchall()
    return jsonify([obj(x) for x in rows])

@app.post("/api/cameras")
def add_camera():
    x=request.get_json(silent=True) or {}
    try: sid=int(x.get("site_id"))
    except (ValueError,TypeError): return err("Choose a site.")
    name=str(x.get("name","")).strip(); typ=str(x.get("source_type","simulated")).lower(); url=str(x.get("source_url","")).strip()
    if not name: return err("Camera name is required.")
    if typ not in {"simulated","webcam","rtsp","rpi","network"}: return err("Invalid source type. Expected simulated, webcam, network, rtsp, or rpi.")
    if typ=="network" and not url: return err("Local HTTP/MJPEG URL is required.")
    if typ=="rtsp" and not url: return err("RTSP URL is required.")
    if typ=="rpi" and not url: url=PI_STREAM_URL
    with dbconn() as d:
        if not d.execute("SELECT id FROM sites WHERE id=? AND archived_at IS NULL",(sid,)).fetchone(): return err("Site not found.")
        status = "Active" if typ in {"webcam", "rpi"} else ("Demo" if typ=="simulated" else "Configured")
        cur=d.execute("INSERT INTO cameras(site_id,name,source_type,source_url,status,created_at) VALUES(?,?,?,?,?,?)",(sid,name,typ,url,status,now())); d.commit()
        return jsonify(obj(d.execute("SELECT c.*,s.name site_name FROM cameras c JOIN sites s ON s.id=c.site_id WHERE c.id=?",(cur.lastrowid,)).fetchone())),201


@app.patch('/api/cameras/<int:cid>')
def edit_camera(cid):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not payload or set(payload) - {'name', 'source_type', 'source_url'}:
        return err('Provide camera name, source type and/or source URL.')
    if any(not isinstance(v, str) for v in payload.values()):
        return err('Camera fields must be strings.')
    with dbconn() as d:
        old = d.execute('SELECT c.* FROM cameras c JOIN sites s ON s.id=c.site_id WHERE c.id=? AND c.archived_at IS NULL AND s.archived_at IS NULL', (cid,)).fetchone()
        if not old: return err('Camera not found.', 404)
        name = payload.get('name', old['name']).strip()
        typ = payload.get('source_type', old['source_type']).strip().lower()
        url = payload.get('source_url', old['source_url'] or '').strip()
        if not name: return err('Camera name is required.')
        if typ not in {'simulated', 'webcam', 'rtsp', 'rpi', 'network'}: return err('Invalid source type.')
        if typ == 'network' and not url: return err('Local HTTP/MJPEG URL is required.')
        if typ == 'rtsp' and not url: return err('RTSP URL is required.')
        if typ == 'rpi' and not url: url = PI_STREAM_URL
        if typ == 'simulated': url = ''
        changed = typ != old['source_type'] or url != (old['source_url'] or '')
        worker = monitors.get(cid)
        if changed and worker and worker.thread.is_alive(): return err('Stop background monitoring before changing the camera source.', 409)
        status = 'Active' if typ in {'webcam', 'rpi'} else ('Demo' if typ == 'simulated' else 'Configured')
        d.execute('UPDATE cameras SET name=?, source_type=?, source_url=?, status=? WHERE id=?', (name, typ, url, status, cid))
        invalidated = 0
        if changed:
            cur = d.execute('UPDATE zones SET geometry=NULL, enabled=0, updated_at=? WHERE camera_id=? OR (site_id=? AND camera_id IS NULL)', (now(), cid, old['site_id']))
            invalidated = cur.rowcount
        d.commit()
        return jsonify({'camera': obj(d.execute('SELECT * FROM cameras WHERE id=?', (cid,)).fetchone()), 'zones_requiring_reconfiguration': invalidated})

@app.delete('/api/cameras/<int:cid>')
def archive_camera(cid):
    worker = monitors.get(cid)
    if worker and worker.thread.is_alive(): return err('Stop background monitoring before removing this camera.', 409)
    with dbconn() as d:
        cur = d.execute('UPDATE cameras SET archived_at=? WHERE id=? AND archived_at IS NULL AND site_id IN (SELECT id FROM sites WHERE archived_at IS NULL)', (now(), cid))
        if not cur.rowcount: return err('Camera not found.', 404)
        d.commit()
    return jsonify({'id': cid, 'archived': True})

@app.get('/api/cameras/archived')
def archived_cameras():
    with dbconn() as d:
        return jsonify([obj(row) for row in d.execute('SELECT c.*, s.name site_name FROM cameras c JOIN sites s ON s.id=c.site_id WHERE c.archived_at IS NOT NULL AND s.archived_at IS NULL ORDER BY c.name')])

@app.post('/api/cameras/<int:cid>/restore')
def restore_camera(cid):
    worker = monitors.get(cid)
    if worker and worker.thread.is_alive(): return err('Stop background monitoring before removing this camera.', 409)
    with dbconn() as d:
        cur = d.execute('UPDATE cameras SET archived_at=NULL WHERE id=? AND archived_at IS NOT NULL AND site_id IN (SELECT id FROM sites WHERE archived_at IS NULL)', (cid,))
        if not cur.rowcount: return err('Archived camera not found.', 404)
        d.commit()
    return jsonify({'id': cid, 'restored': True})

def _process_monitor_frame(camera, image, confidence, stopped):
    with dbconn() as d:
        config = resolve_camera(d, camera['id'])
        current = d.execute('SELECT source_type, source_url FROM cameras WHERE id=? AND archived_at IS NULL', (camera['id'],)).fetchone()
    if not config or not current or current['source_type'] != camera['source_type'] or (current['source_url'] or '') != (camera['source_url'] or ''):
        stopped.set()
        return None
    if os.environ.get('OCTAVISION_PI_WORKER_URL'):
        ok, jpeg = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 90])
        if not ok: raise RuntimeError('Could not encode frame for Pi inference.')
        inference = _pi_worker_request('/infer', payload={'image':base64.b64encode(jpeg.tobytes()).decode('ascii'), 'site_type':config['site_type'], 'confidence':confidence, 'iou':.45, 'config':config})
    else:
        inference, failure = _run_inference(image, site_type=config['site_type'], conf=confidence, iou=.45, config=config)
        if failure: raise RuntimeError(failure)
    if stopped.is_set(): return None
    # A policy or site change during inference invalidates the result.
    with dbconn() as d:
        if resolve_camera(d, camera['id']) != config: return None
    if inference.get('has_violation'):
        saved = violation_service.process_frame_detections(site_id=config['site_id'], camera_id=camera['id'], detections=inference['detections'], image_input=image)
        for item in saved.get('created', []):
            snapshot = item.get('snapshot_path') or ''
            exists = (remote_storage.snapshot_exists(Path(snapshot).name) if remote_storage.enabled() and snapshot else bool(snapshot and (violation_service.snaps_dir / Path(snapshot).name).is_file()))
            if not exists:
                inference['evidence_warning'] = 'An alert was saved without an evidence image. Check laptop storage.'
                break
    return inference

monitors = MonitorManager(_process_monitor_frame)

@app.post('/api/cameras/<int:cid>/monitor/start')
def monitor_start(cid):
    payload = request.get_json(silent=True) or {}
    try:
        confidence = float(payload.get('confidence', .25))
        if not math.isfinite(confidence) or not 0 <= confidence <= 1: raise ValueError()
    except (TypeError, ValueError): return err('Confidence must be between 0 and 1.')
    with dbconn() as d:
        row = d.execute('SELECT c.* FROM cameras c JOIN sites s ON s.id=c.site_id WHERE c.id=? AND c.archived_at IS NULL AND s.archived_at IS NULL', (cid,)).fetchone()
    if not row: return err('Camera not found.', 404)
    try:
        worker = monitors.start(dict(row), confidence)
        return jsonify(worker.status()), 202
    except ValueError as exc: return err(str(exc), 409)

@app.post('/api/cameras/<int:cid>/monitor/stop')
def monitor_stop(cid):
    worker = monitors.get(cid)
    if not worker: return err('Camera monitoring has not been started.', 404)
    worker.stop()
    return jsonify(worker.status())

@app.get('/api/cameras/monitor/status')
def monitor_status():
    with monitors.lock: workers = list(monitors.workers.values())
    return jsonify([worker.status() for worker in workers])

@app.get('/api/cameras/<int:cid>/monitor/frame')
def monitor_frame(cid):
    worker = monitors.get(cid)
    frame = worker.jpeg() if worker and worker.status()['running'] else None
    if not frame: return err('No current monitoring frame.', 404)
    return Response(frame, mimetype='image/jpeg', headers={'Cache-Control':'no-store'})

@app.get("/api/cameras/pi-config")
def camera_pi_config():
    """Return centralized Raspberry Pi configuration."""
    return jsonify({"ok": True, "config": get_pi_config()})


@app.get("/api/cameras/pi-status")
def camera_pi_status():
    """Return real-time stream status and Pi hardware health."""
    worker = PiCameraWorker.get_instance()
    worker_stat = worker.get_status()
    hw_stat = check_pi_status(timeout=1.5)
    return jsonify({
        "ok": True,
        "online": worker_stat["online"] or hw_stat["online"],
        "worker": worker_stat,
        "hardware": hw_stat,
    })


@app.get("/api/cameras/pi-stream")
def camera_pi_stream():
    """Proxy live MJPEG stream from Raspberry Pi 5 to clients."""
    worker = PiCameraWorker.get_instance()
    return Response(
        worker.generate_mjpeg_stream(),
        mimetype="multipart/x-mixed-replace; boundary=frame"
    )


@app.get("/api/cameras/<int:cid>/stream")
def camera_stream_by_id(cid):
    """Generic stream endpoint by camera ID."""
    with dbconn() as d:
        cam = d.execute("SELECT c.* FROM cameras c JOIN sites s ON s.id=c.site_id WHERE c.id=? AND s.archived_at IS NULL AND c.archived_at IS NULL", (cid,)).fetchone()
    if not cam:
        return err("Camera not found.", 404)
    if cam["source_type"] == "rpi":
        worker = PiCameraWorker.get_instance()
        return Response(
            worker.generate_mjpeg_stream(),
            mimetype="multipart/x-mixed-replace; boundary=frame"
        )
    return err("Streaming only available for Raspberry Pi / MJPEG sources.", 400)

@app.get("/api/zones")
def zones():
    with dbconn() as d: rows=d.execute("SELECT z.*,s.name site_name,c.name camera_name FROM zones z JOIN sites s ON s.id=z.site_id LEFT JOIN cameras c ON c.id=z.camera_id WHERE s.archived_at IS NULL AND z.archived_at IS NULL AND (z.camera_id IS NULL OR c.archived_at IS NULL) ORDER BY z.id").fetchall()
    return jsonify([obj(x) for x in rows])

@app.post("/api/zones")
def add_zone():
    x=request.get_json(silent=True) or {}
    try: sid=int(x.get("site_id"))
    except (ValueError,TypeError): return err("Choose a site.")
    cid=x.get("camera_id")
    try: cid=int(cid) if cid not in ("",None) else None
    except (ValueError,TypeError): return err("Invalid camera.")
    name=str(x.get("name","")).strip()
    if not name: return err("Zone name is required.")
    try: ppe=','.join(_parse_ppe(x.get("required_ppe", "helmet")))
    except ValueError as exc: return err(str(exc))
    with dbconn() as d:
        if not d.execute("SELECT id FROM sites WHERE id=? AND archived_at IS NULL",(sid,)).fetchone(): return err("Site not found.")
        if cid and not d.execute("SELECT id FROM cameras WHERE id=? AND site_id=? AND archived_at IS NULL",(cid,sid)).fetchone(): return err("Camera must belong to selected site.")
        cur=d.execute("INSERT INTO zones(site_id,camera_id,name,required_ppe,created_at) VALUES(?,?,?,?,?)",(sid,cid,name,ppe,now())); d.commit()
        return jsonify(obj(d.execute("SELECT z.*,s.name site_name,c.name camera_name FROM zones z JOIN sites s ON s.id=z.site_id LEFT JOIN cameras c ON c.id=z.camera_id WHERE z.id=?",(cur.lastrowid,)).fetchone())),201

@app.patch('/api/zones/<int:zid>')
def rename_zone(zid):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or set(payload) != {'name'} or not isinstance(payload['name'], str) or not payload['name'].strip():
        return err('A non-empty zone name is required.')
    with dbconn() as d:
        cur = d.execute('UPDATE zones SET name=? WHERE id=? AND archived_at IS NULL AND site_id IN (SELECT id FROM sites WHERE archived_at IS NULL)', (payload['name'].strip(), zid))
        if not cur.rowcount: return err('Zone not found.', 404)
        d.commit()
    return jsonify({'id': zid, 'name': payload['name'].strip()})

@app.delete('/api/zones/<int:zid>')
def archive_zone(zid):
    with dbconn() as d:
        cur = d.execute('UPDATE zones SET archived_at=? WHERE id=? AND archived_at IS NULL AND site_id IN (SELECT id FROM sites WHERE archived_at IS NULL)', (now(), zid))
        if not cur.rowcount: return err('Zone not found.', 404)
        d.commit()
    return jsonify({'id': zid, 'archived': True})

@app.get('/api/zones/archived')
def archived_zones():
    with dbconn() as d:
        return jsonify([obj(row) for row in d.execute('SELECT z.*, s.name site_name, c.name camera_name, c.archived_at camera_archived_at FROM zones z JOIN sites s ON s.id=z.site_id LEFT JOIN cameras c ON c.id=z.camera_id WHERE z.archived_at IS NOT NULL AND s.archived_at IS NULL ORDER BY z.name')])

@app.post('/api/zones/<int:zid>/restore')
def restore_zone(zid):
    with dbconn() as d:
        zone = d.execute('SELECT z.*, c.archived_at camera_archived_at FROM zones z JOIN sites s ON s.id=z.site_id LEFT JOIN cameras c ON c.id=z.camera_id WHERE z.id=? AND z.archived_at IS NOT NULL AND s.archived_at IS NULL', (zid,)).fetchone()
        if not zone: return err('Archived zone not found.', 404)
        if zone['camera_archived_at']: return err('Restore the assigned camera first.', 409)
        d.execute('UPDATE zones SET archived_at=NULL WHERE id=?', (zid,))
        d.commit()
    return jsonify({'id': zid, 'restored': True})

@app.patch('/api/zones/<int:zid>/configuration')
def configure_zone(zid):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not payload:
        return err('Send a configuration object.')
    if set(payload) - {'geometry', 'enabled', 'required_ppe', 'camera_id'}:
        return err('Unknown configuration field.')
    values = {}
    if 'camera_id' in payload:
        camera_id = payload['camera_id']
        if isinstance(camera_id, bool) or not isinstance(camera_id, int) or camera_id <= 0:
            return err('camera_id must be a positive integer.')
        values['camera_id'] = camera_id
    try:
        if 'geometry' in payload:
            values['geometry'] = json.dumps(validate_geometry(payload['geometry'])) if payload['geometry'] is not None else None
        if 'enabled' in payload:
            if not isinstance(payload['enabled'], bool):
                return err('enabled must be a boolean.')
            values['enabled'] = int(payload['enabled'])
        if 'required_ppe' in payload:
            values['required_ppe'] = ','.join(_parse_ppe(payload['required_ppe']))
    except ValueError as exc:
        return err(str(exc))
    values['updated_at'] = now()
    with dbconn() as d:
        existing = d.execute('SELECT z.site_id, z.camera_id FROM zones z JOIN sites s ON s.id=z.site_id LEFT JOIN cameras c ON c.id=z.camera_id WHERE z.id=? AND z.archived_at IS NULL AND s.archived_at IS NULL AND (z.camera_id IS NULL OR c.archived_at IS NULL)', (zid,)).fetchone()
        if not existing:
            return err('Zone not found.', 404)
        if 'camera_id' in values:
            if not d.execute('SELECT 1 FROM cameras WHERE id=? AND site_id=? AND archived_at IS NULL', (values['camera_id'], existing['site_id'])).fetchone():
                return err('Camera must belong to selected site.')
            if values['camera_id'] != existing['camera_id'] and not payload.get('geometry'):
                return err('Draw a boundary for the selected camera.')
        cur = d.execute('UPDATE zones SET ' + ', '.join(k + '=?' for k in values) + ' WHERE id=?', (*values.values(), zid))
        if not cur.rowcount:
            return err('Zone not found.', 404)
        d.commit()
        zone = obj(d.execute('SELECT * FROM zones WHERE id=?', (zid,)).fetchone())
    return jsonify(zone)


@app.get("/api/violations")
def violations():
    status = request.args.get("status")
    sid = request.args.get("site_id")
    q = request.args.get("q", "").strip()
    site_int = None
    if sid:
        try:
            site_int = int(sid)
        except ValueError:
            return err("Invalid site id.")
    violation_service.db_path = DB_PATH
    rows = violation_service.get_violations(status=status, site_id=site_int, q=q)
    return jsonify(rows)

@app.get('/api/evidence')
def evidence_gallery():
    """Page through local snapshot references without reading or uploading image bytes."""
    import re
    try:
        limit = int(request.args.get('limit', 60))
        before = request.args.get('before')
        before = int(before) if before is not None else None
        if not 1 <= limit <= 100 or (before is not None and before <= 0): raise ValueError()
    except (TypeError, ValueError):
        return err('limit must be 1–100 and before must be a positive ID.')
    clauses = ["v.snapshot_path LIKE '/api/snapshots/%'"]
    args = []
    if before is not None:
        clauses.append('v.id < ?'); args.append(before)
    with dbconn() as d:
        rows = d.execute("""SELECT v.id,v.site_id,v.camera_id,v.zone_id,v.ppe_type,v.status,v.source,v.occurred_at,v.snapshot_path,
                          s.name site_name,c.name camera_name,z.name zone_name
                          FROM violations v JOIN sites s ON s.id=v.site_id
                          LEFT JOIN cameras c ON c.id=v.camera_id LEFT JOIN zones z ON z.id=v.zone_id
                          WHERE """ + ' AND '.join(clauses) + ' ORDER BY v.id DESC LIMIT ?', (*args, limit + 1)).fetchall()
    page = rows[:limit]
    items = []
    root = SNAPS.resolve()
    for row in page:
        record = obj(row)
        name = record['snapshot_path'][len('/api/snapshots/'):]
        if not re.fullmatch(r'[A-Za-z0-9_.-]+', name) or '..' in name or Path(name).suffix.lower() not in {'.jpg','.jpeg','.png','.webp','.svg'}:
            continue
        path = (root / name).resolve()
        record['available'] = remote_storage.snapshot_exists(name) if remote_storage.enabled() else path.parent == root and path.is_file()
        items.append(record)
    return jsonify({'items': items, 'next_before': page[-1]['id'] if len(rows) > limit and page else None})


@app.patch("/api/violations/<int:vid>")
def resolve_violation(vid):
    x = request.get_json(silent=True) or {}
    status = x.get("status")
    if status not in {"Open", "Resolved"}:
        return err("Status must be Open or Resolved.")
    violation_service.db_path = DB_PATH
    row = violation_service.resolve_violation(vid, status)
    if not row:
        return err("Violation not found.", 404)
    return jsonify(row)

@app.get("/api/alerts")
def alerts():
    violation_service.db_path = DB_PATH
    rows = violation_service.get_alerts()
    return jsonify(rows)

@app.post("/api/alerts/<int:aid>/acknowledge")
def acknowledge(aid):
    violation_service.db_path = DB_PATH
    row = violation_service.acknowledge_alert(aid)
    if not row:
        return err("Alert not found.", 404)
    return jsonify(row)

@app.post("/api/demo/simulate-violation")
def simulate():
    x=request.get_json(silent=True) or {}
    try: sid=int(x.get("site_id"))
    except (ValueError,TypeError):
        with dbconn() as d:
            r=d.execute("SELECT id FROM sites WHERE archived_at IS NULL ORDER BY id LIMIT 1").fetchone()
            if not r: return err("Create a site first.",409)
            sid=r["id"]
    ppe=str(x.get("ppe_type","helmet"))
    if ppe not in {"helmet","vest","helmet,vest"}: return err("Invalid PPE type.")
    event_key=str(uuid.uuid4()); ts=now()
    with dbconn() as d:
        if not d.execute("SELECT id FROM sites WHERE id=? AND archived_at IS NULL",(sid,)).fetchone(): return err("Site not found.",404)
        cam=d.execute("SELECT id FROM cameras WHERE site_id=? AND archived_at IS NULL ORDER BY id LIMIT 1",(sid,)).fetchone()
        zone=d.execute("SELECT id FROM zones WHERE site_id=? AND archived_at IS NULL ORDER BY id LIMIT 1",(sid,)).fetchone()
        if not cam: return err("Add a camera to this site first.",409)
        if not zone: return err("Add a hazard zone to this site first.",409)
        filename=f"demo_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{event_key[:8]}.svg"
        svg=f"""<svg xmlns="http://www.w3.org/2000/svg" width="960" height="540"><rect width="960" height="540" fill="#101827"/><rect x="24" y="24" width="912" height="492" rx="18" fill="#1d293b" stroke="#64748b"/><text x="56" y="76" fill="#f8fafc" font-size="28" font-family="Arial">OctaVision - SIMULATED EVENT</text><rect x="56" y="112" width="848" height="260" rx="12" fill="#26364c"/><rect x="420" y="155" width="120" height="175" rx="18" fill="none" stroke="#f87171" stroke-width="5"/><circle cx="480" cy="190" r="28" fill="#cbd5e1"/><path d="M445 223 L515 223 L535 315 L425 315 Z" fill="#64748b"/><text x="56" y="418" fill="#fca5a5" font-size="25" font-family="Arial">PPE missing: {ppe}</text><text x="56" y="458" fill="#cbd5e1" font-size="18" font-family="Arial">Placeholder image - not a real camera snapshot.</text><text x="56" y="488" fill="#94a3b8" font-size="16" font-family="Arial">{ts}</text></svg>"""
        if remote_storage.enabled(): remote_storage.put_snapshot(filename, svg.encode("utf-8"))
        else: (SNAPS/filename).write_text(svg,encoding="utf-8")
        cur=d.execute("INSERT INTO violations(event_key,site_id,camera_id,zone_id,ppe_type,snapshot_path,occurred_at) VALUES(?,?,?,?,?,?,?)",(event_key,sid,cam["id"],zone["id"],ppe,f"/api/snapshots/{filename}",ts))
        vid=cur.lastrowid; message=f"Confirmed simulated PPE violation: {ppe.replace(',', ' + ')} missing."
        ac=d.execute("INSERT INTO alerts(violation_id,message,created_at) VALUES(?,?,?)",(vid,message,ts))
        d.commit()
        hardware.notify(ac.lastrowid)
        v=d.execute("SELECT * FROM violations WHERE id=?",(vid,)).fetchone(); a=d.execute("SELECT * FROM alerts WHERE id=?",(ac.lastrowid,)).fetchone()
    return jsonify({"violation":obj(v),"alert":obj(a),"simulated":True}),201


@app.post("/api/violations/from-inference")
def violation_from_inference():
    """
    Called by the frontend live loop when has_violation=true.
    Accepts: site_id, camera_id, zone_id (opt), detections[], image_data (base64 JPEG).
    Delegates to decoupled ViolationManagementService for duplicate suppression,
    evidence snapshot capture and database persistence.
    """
    x = request.get_json(silent=True)
    if not isinstance(x, dict):
        return err("Send a JSON object.")

    try:
        sid = int(x.get("site_id"))
        cid = int(x.get("camera_id"))
    except (ValueError, TypeError):
        return err("site_id and camera_id are required integers.")

    zid = x.get("zone_id")
    try:
        zid = int(zid) if zid not in ("", None) else None
    except (ValueError, TypeError):
        return err("zone_id must be an integer.")

    detections = x.get("detections", [])
    if not isinstance(detections, list) or len(detections) > 100:
        return err("detections must be a list of at most 100 objects.")
    with dbconn() as d:
        site = d.execute("SELECT site_type FROM sites WHERE id=?", (sid,)).fetchone()
        if not site:
            return err("Site not found.", 404)
        if not d.execute("SELECT id FROM cameras WHERE id=? AND site_id=? AND archived_at IS NULL", (cid, sid)).fetchone():
            return err("Camera must belong to selected site.")
        if zid and not d.execute("SELECT id FROM zones WHERE id=? AND site_id=? AND archived_at IS NULL AND (camera_id IS NULL OR camera_id=?)", (zid, sid, cid)).fetchone():
            return err("Zone must belong to selected site and camera.")
        pending = _pending_configuration(d, cid)
        if pending:
            return err(pending, 409)
        allowed = SITE_PPE.get(site["site_type"], ())
    for detection in detections:
        if not isinstance(detection, dict):
            return err("Each detection must be an object.")
        try:
            confidence = float(detection.get("confidence"))
        except (ValueError, TypeError):
            return err("Detection confidence must be a number between 0 and 1.")
        if not math.isfinite(confidence) or not 0 <= confidence <= 1:
            return err("Detection confidence must be a number between 0 and 1.")
        label = detection.get("normalized_label")
        if not isinstance(label, str):
            return err("Detection normalized_label must be a string.")
        if detection.get("is_violation") and (not label.startswith("no_") or label[3:] not in allowed):
            return err("Violation class is not supported by the selected site.")
    image_data = str(x.get("image_data") or "").strip()

    violation_service.db_path = DB_PATH
    result = violation_service.process_frame_detections(
        site_id=sid,
        camera_id=cid,
        detections=detections,
        image_input=image_data,
        zone_id=zid,
    )

    created_results = []
    snapshot_path = ""
    for r in result.get("created", []):
        created_results.append({
            "violation": r.get("violation"),
            "alert": r.get("alert"),
        })
        if r.get("snapshot_path"):
            snapshot_path = r.get("snapshot_path")

    return jsonify({
        "created": created_results,
        "suppressed": result.get("suppressed", 0),
        "snapshot_path": snapshot_path,
    }), 201


@app.post("/api/detections")
def ingest_detection():
    """
    Model-independent ingestion contract.
    JSON fields: site_id, camera_id, zone_id (optional), event_key (optional),
    class_name, confidence (0..1), occurred_at (optional ISO-8601),
    source (default "model"), snapshot_path (optional reference).
    A helmet_detected prediction is recorded as a non-violation observation in
    the response but does not create a violation/alert. helmet_missing creates both.
    """
    x = request.get_json(silent=True)
    if not isinstance(x, dict):
        return err("Send a JSON object.")

    try:
        sid = int(x.get("site_id"))
        cid = int(x.get("camera_id"))
    except (ValueError, TypeError):
        return err("site_id and camera_id must be integers.")

    zid = x.get("zone_id")
    try:
        zid = int(zid) if zid not in ("", None) else None
    except (ValueError, TypeError):
        return err("zone_id must be an integer or null.")

    normalized = normalize_label(x.get("class_name", x.get("label")))
    if normalized is None:
        return err("Unsupported class_name. Expected helmet or no_helmet (or documented aliases).")

    try:
        confidence = float(x.get("confidence"))
    except (ValueError, TypeError):
        return err("confidence must be a number between 0 and 1.")
    if not 0 <= confidence <= 1:
        return err("confidence must be between 0 and 1.")

    event_key = str(x.get("event_key") or uuid.uuid4()).strip()
    if not event_key or len(event_key) > 160:
        return err("event_key must contain 1–160 characters.")

    occurred_at = str(x.get("occurred_at") or now()).strip()
    # Accept ISO timestamps; normalize Z to an explicit UTC offset for validation.
    try:
        datetime.fromisoformat(occurred_at.replace("Z", "+00:00"))
    except ValueError:
        return err("occurred_at must be an ISO-8601 timestamp.")

    source = str(x.get("source") or "model").strip()
    if source not in {"model", "adapter", "api_test"}:
        return err("source must be model, adapter, or api_test.")

    snapshot_path = str(x.get("snapshot_path") or "").strip()
    if len(snapshot_path) > 500:
        return err("snapshot_path is too long.")

    with dbconn() as d:
        site = d.execute("SELECT id FROM sites WHERE id=?", (sid,)).fetchone()
        if not site:
            return err("Site not found.", 404)
        camera = d.execute("SELECT id FROM cameras WHERE id=? AND site_id=? AND archived_at IS NULL", (cid, sid)).fetchone()
        if not camera:
            return err("Camera not found for this site.", 404)
        if zid is not None:
            zone = d.execute("SELECT id FROM zones WHERE id=? AND site_id=? AND archived_at IS NULL AND (camera_id IS NULL OR camera_id=?)", (zid, sid, cid)).fetchone()
            if not zone:
                return err("Zone not found for this site/camera.", 404)

        pending = _pending_configuration(d, cid)
        if pending:
            return err(pending, 409)

        if normalized == "helmet_detected":
            return jsonify({
                "accepted": True,
                "is_violation": False,
                "normalized_class": normalized,
                "message": "Helmet detected; no violation or alert created.",
                "event_key": event_key
            }), 200

        existing = d.execute("SELECT * FROM violations WHERE event_key=?", (event_key,)).fetchone()
        if existing:
            alert = d.execute("SELECT * FROM alerts WHERE violation_id=? ORDER BY id DESC LIMIT 1", (existing["id"],)).fetchone()
            return jsonify({
                "accepted": True,
                "duplicate": True,
                "is_violation": True,
                "violation": obj(existing),
                "alert": obj(alert)
            }), 200

        ts = occurred_at
        cur = d.execute(
            """INSERT INTO violations(event_key,site_id,camera_id,zone_id,ppe_type,severity,confidence,status,snapshot_path,occurred_at,source)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (event_key, sid, cid, zid, "helmet", "High", confidence, "Open", snapshot_path, ts, source)
        )
        vid = cur.lastrowid
        message = f"Helmet missing detected (confidence {confidence:.0%})."
        ac = d.execute("INSERT INTO alerts(violation_id,message,created_at) VALUES(?,?,?)", (vid, message, now()))
        d.commit()
        hardware.notify(ac.lastrowid)
        violation = d.execute("SELECT * FROM violations WHERE id=?", (vid,)).fetchone()
        alert = d.execute("SELECT * FROM alerts WHERE id=?", (ac.lastrowid,)).fetchone()

    return jsonify({
        "accepted": True,
        "duplicate": False,
        "is_violation": True,
        "normalized_class": normalized,
        "violation": obj(violation),
        "alert": obj(alert)
    }), 201

@app.get("/api/snapshots/<path:filename>")
def snapshot(filename):
    if remote_storage.enabled():
        try: remote = remote_storage.get_snapshot(filename)
        except remote_storage.SnapshotMissing: return err('Evidence image not found.', 404)
        return Response(remote.content, content_type=remote.headers.get('Content-Type', 'application/octet-stream'), headers={'Cache-Control':'no-store'})
    return send_from_directory(SNAPS, filename)


@app.get("/api/violations/<int:vid>")
def violation_detail(vid):
    violation_service.db_path = DB_PATH
    row = violation_service.get_violation(vid)
    if not row:
        return err("Violation not found.", 404)
    return jsonify(row)


@app.get("/api/alerts/unread-count")
def alerts_unread_count():
    with dbconn() as d:
        count = d.execute("SELECT COUNT(*) FROM alerts WHERE status='Active'").fetchone()[0]
    return jsonify({"unread": count})

@app.get('/api/reports/site-trends')
def site_trends():
    period = request.args.get('period', 'weekly')
    try:
        raw_site = request.args.get('site_id')
        site_id = int(raw_site) if raw_site else None
        if site_id is not None and site_id <= 0: raise ValueError('site_id must be a positive integer')
        with dbconn() as db: return jsonify(generate_site_trends(db, period, site_id))
    except ValueError as exc: return err(str(exc))
    except LookupError as exc: return err(str(exc), 404)

@app.get('/api/reports/analysis')
def report_analysis():
    period = request.args.get('period', 'weekly')
    raw_site = request.args.get('site_id')
    try:
        site_id = int(raw_site) if raw_site else None
        if site_id is not None and site_id <= 0:
            raise ValueError('site_id must be a positive integer')
        with dbconn() as db:
            return jsonify(generate_report(db, period, site_id))
    except ValueError as exc:
        return err(str(exc))
    except LookupError as exc:
        return err(str(exc), 404)


@app.post('/api/reports/ai-insights')
def report_ai_insights():
    if os.environ.get('OCTAVISION_LOCAL_ONLY', '1') != '0':
        return err('OpenAI insights are disabled in local-only mode.', 403)
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return err('Send a JSON object.')
    try:
        period = payload.get('period', 'weekly')
        raw_site = payload.get('site_id')
        if isinstance(raw_site, bool):
            raise ValueError('site_id must be a positive integer')
        site_id = int(raw_site) if raw_site not in (None, '') else None
        if site_id is not None and site_id <= 0:
            raise ValueError('site_id must be a positive integer')
        with dbconn() as db:
            report = generate_report(db, period, site_id)
        return jsonify({'method': 'openai', 'insights': generate_ai_insights(report)})
    except ValueError as exc:
        return err(str(exc))
    except LookupError as exc:
        return err(str(exc), 404)
    except AIReportError as exc:
        return err(str(exc), 503)


@app.post('/api/reports/gemini-insights')
def report_gemini_insights():
    if os.environ.get('OCTAVISION_ALLOW_GEMINI', '0') != '1' and os.environ.get('OCTAVISION_LOCAL_ONLY', '1') != '0':
        return err('Gemini insights are disabled. Set OCTAVISION_ALLOW_GEMINI=1 on the backend to allow this optional request.', 403)
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict): return err('Send a JSON object.')
    try:
        period = payload.get('period', 'weekly')
        raw_site = payload.get('site_id')
        if isinstance(raw_site, bool): raise ValueError('site_id must be a positive integer')
        site_id = int(raw_site) if raw_site not in (None, '') else None
        if site_id is not None and site_id <= 0: raise ValueError('site_id must be a positive integer')
        with dbconn() as db: report = generate_report(db, period, site_id)
        return jsonify({'method':'gemini', 'insights':generate_gemini_insights(report)})
    except ValueError as exc: return err(str(exc))
    except LookupError as exc: return err(str(exc), 404)
    except AIReportError as exc: return err(str(exc), 503)

@app.get("/api/reports/daily")
def report():
    day=request.args.get("date",date.today().isoformat())
    try: date.fromisoformat(day)
    except ValueError: return err("Date must be YYYY-MM-DD.")
    with dbconn() as d:
        rows=d.execute("""SELECT s.name site_name,COUNT(v.id) violations,SUM(CASE WHEN v.status='Open' THEN 1 ELSE 0 END) open_violations,SUM(CASE WHEN v.status='Resolved' THEN 1 ELSE 0 END) resolved_violations FROM sites s LEFT JOIN violations v ON v.site_id=s.id AND date(v.occurred_at)=? GROUP BY s.id ORDER BY s.name""",(day,)).fetchall()
        total=d.execute("SELECT COUNT(*) FROM violations WHERE date(occurred_at)=?",(day,)).fetchone()[0]
    return jsonify({"date":day,"total_violations":total,"by_site":[obj(x) for x in rows]})

@app.get("/api/models")
def models():
    with dbconn() as d: rows=d.execute("SELECT * FROM model_registry ORDER BY id").fetchall()
    return jsonify([obj(x) for x in rows])

@app.errorhandler(remote_storage.StorageUnavailable)
def storage_offline(_):
    return err('Laptop storage is offline or unavailable. Events cannot be saved.', 503)

@app.errorhandler(404)
def missing(_): return jsonify({"error":"Endpoint not found."}),404

if __name__=="__main__":
    init_db()
    print("OctaVision API running; storage: laptop remote service" if remote_storage.enabled() else f"OctaVision API running; database: {DB_PATH}")
    import sys, os
    port = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else int(os.environ.get("PORT", 5000))
    app.run(host=os.environ.get("OCTAVISION_HOST", "127.0.0.1"), port=port, debug=False, threaded=True)
