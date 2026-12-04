"""Independent, bounded in-memory capture and inference workers for local cameras."""
import ipaddress
import threading
import time
from urllib.parse import urlsplit
import cv2
import numpy as np
import requests
import remote_storage


def camera_source(camera):
    kind = camera['source_type']
    value = (camera.get('source_url') or '').strip()
    if kind == 'webcam':
        if not value:
            return 0
        if not value.isdecimal() or int(value) > 20:
            raise ValueError('Webcam device must be an index from 0 to 20.')
        return int(value)
    if kind not in {'network', 'rpi'}:
        raise ValueError('Background monitoring supports a backend webcam or a local HTTP/MJPEG stream.')
    url = urlsplit(value)
    try:
        address = ipaddress.ip_address(url.hostname)
    except (ValueError, TypeError):
        raise ValueError('Stream URL must use a numeric private or loopback IP address.')
    private = address.is_loopback or address.is_link_local or any(address in net for net in (
        ipaddress.ip_network('10.0.0.0/8'), ipaddress.ip_network('172.16.0.0/12'), ipaddress.ip_network('192.168.0.0/16'), ipaddress.ip_network('fc00::/7')) if net.version == address.version)
    if url.scheme != 'http' or not private or url.username or url.password or url.fragment:
        raise ValueError('Use an HTTP stream on a private LAN IP without URL credentials.')
    try:
        _ = url.port
    except ValueError:
        raise ValueError('Invalid stream port.')
    return value


class Monitor:
    def __init__(self, camera, confidence, process, capture_factory=None):
        self.camera = dict(camera)
        self.confidence = confidence
        self.source = camera_source(self.camera)
        self.process = process
        self.capture_factory = capture_factory or cv2.VideoCapture
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self._run, name=f'camera-{camera["id"]}', daemon=True)
        self.state = 'starting'
        self.error = ''
        self.evidence_warning = ''
        self.last_frame_at = None
        self.last_inference_at = None
        self.result = None
        self.frame = None

    def start(self): self.thread.start()
    def stop(self):
        self.stop_event.set()
        with self.lock:
            if self.thread.is_alive(): self.state = 'stopping'

    def status(self):
        with self.lock:
            stale = self.state == 'monitoring' and self.last_inference_at and time.time() - self.last_inference_at > 10
            return {'camera_id': self.camera['id'], 'running': self.thread.is_alive() and not self.stop_event.is_set(),
                    'state': 'stalled' if stale else self.state, 'error': 'No recent inference; camera or model may be stalled.' if stale else self.error, 'last_frame_at': self.last_frame_at,
                    'last_inference_at': self.last_inference_at, 'result': None if stale else self.result, 'confidence': self.confidence, 'evidence_warning': self.evidence_warning}

    def jpeg(self):
        with self.lock:
            if self.state != 'monitoring' or not self.last_inference_at or time.time() - self.last_inference_at > 10: return None
            return self.frame

    def _set_state(self, state, error=''):
        with self.lock:
            self.state, self.error = state, error
            if state in {'offline','connecting'}: self.frame = None; self.result = None

    def _receive(self, frame):
        if self.stop_event.is_set(): return
        with self.lock:
            self.last_frame_at = time.time()
        try:
            result = self.process(self.camera, frame, self.confidence, self.stop_event)
            if self.stop_event.is_set(): return
            if result is None: raise RuntimeError('Camera configuration changed; restart monitoring.')
            display = frame.copy()
            h, w = display.shape[:2]
            for zone in result.get('zones', []):
                g = zone.get('geometry') or {}
                if g.get('type') == 'rectangle':
                    pts = [[g['x'],g['y']], [g['x']+g['width'],g['y']], [g['x']+g['width'],g['y']+g['height']], [g['x'],g['y']+g['height']]]
                else: pts = g.get('points', [])
                if len(pts) >= 3: cv2.polylines(display, [np.array([(int(x*w),int(y*h)) for x,y in pts], dtype=np.int32)], True, (70,230,130), 2)
            for d in result.get('detections', []):
                b = d.get('bbox', {})
                try:
                    x1,y1,x2,y2 = (int(b[k]) for k in ('x1','y1','x2','y2'))
                    color = (50,50,240) if d.get('is_violation') else (60,220,130)
                    cv2.rectangle(display,(x1,y1),(x2,y2),color,2)
                    cv2.putText(display, f"{d.get('normalized_label','')} {d.get('confidence',0):.0%}", (max(0,x1),max(15,y1-5)), cv2.FONT_HERSHEY_SIMPLEX,.5,color,1)
                except (ValueError,TypeError,KeyError): continue
            ok, encoded = cv2.imencode('.jpg', display, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if not ok: raise RuntimeError('Could not encode camera preview.')
            with self.lock:
                self.frame = encoded.tobytes(); self.result = result
                if result.get('evidence_warning'): self.evidence_warning = result['evidence_warning']
                self.last_inference_at = time.time(); self.state = 'monitoring'; self.error = ''
        except Exception as exc:
            message = 'Laptop storage is offline or unavailable. Events cannot be saved.' if isinstance(exc, remote_storage.StorageUnavailable) else 'Inference or event storage failed. Check the backend and camera configuration.'
            with self.lock:
                self.frame = None; self.result = None; self.state = 'error'; self.error = message
            # Configuration/persistence/inference failure must be visible; do not label as monitoring.
            self.stop_event.wait(2)

    def _webcam(self):
        cap = self.capture_factory(self.source)
        try:
            if not cap.isOpened(): raise RuntimeError('Cannot open the webcam. Check its index and whether another app uses it.')
            while not self.stop_event.is_set():
                ok, frame = cap.read()
                if not ok or frame is None: raise RuntimeError('Camera frame unavailable; reconnecting.')
                self._receive(frame)
                self.stop_event.wait(.85)
        finally: cap.release()

    def _network(self):
        # Read independently of inference; only the newest decoded frame is kept.
        session = requests.Session(); session.trust_env = False
        finished = threading.Event(); lock = threading.Lock()
        latest = {'sequence': 0, 'frame': None}
        def reader():
            try:
                with session.get(self.source, stream=True, timeout=(3, 4), allow_redirects=False) as response:
                    if response.status_code != 200: return
                    buf = bytearray()
                    for chunk in response.iter_content(chunk_size=4096):
                        if self.stop_event.is_set() or finished.is_set(): break
                        buf.extend(chunk)
                        while True:
                            start = buf.find(b'\xff\xd8'); end = buf.find(b'\xff\xd9', max(0, start))
                            if start < 0 or end < 0: break
                            encoded = bytes(buf[start:end+2]); del buf[:end+2]
                            frame = cv2.imdecode(np.frombuffer(encoded, dtype=np.uint8), cv2.IMREAD_COLOR)
                            if frame is not None:
                                with lock:
                                    latest['frame'] = frame; latest['sequence'] += 1
                        if len(buf) > 8*1024*1024: break
            except requests.RequestException:
                pass
            finally:
                finished.set()
                session.close()
        thread = threading.Thread(target=reader, name=f'camera-reader-{self.camera["id"]}', daemon=True)
        thread.start(); previous = 0
        try:
            while not self.stop_event.is_set() and not finished.is_set():
                with lock:
                    sequence, frame = latest['sequence'], latest['frame']
                if sequence != previous:
                    previous = sequence
                    self._receive(frame)
                    self.stop_event.wait(.85)
                else:
                    self.stop_event.wait(.1)
            if not self.stop_event.is_set(): raise RuntimeError('Camera stream ended; reconnecting.')
        finally:
            finished.set()
            thread.join(timeout=5)

    def _run(self):
        try:
            while not self.stop_event.is_set():
                try:
                    self._set_state('connecting')
                    if isinstance(self.source, int): self._webcam()
                    else: self._network()
                except Exception:
                    # Avoid exposing source URLs, credentials or internal traces.
                    if not self.stop_event.is_set(): self._set_state('offline', 'Camera unavailable or disconnected; retrying.')
                if not self.stop_event.is_set(): self.stop_event.wait(2)
        finally:
            with self.lock: self.state = 'stopped'; self.frame = None; self.result = None


class MonitorManager:
    def __init__(self, process, capture_factory=None):
        self.process = process; self.capture_factory = capture_factory
        self.lock = threading.Lock(); self.workers = {}

    def start(self, camera, confidence):
        with self.lock:
            previous = self.workers.get(camera['id'])
            if previous and previous.thread.is_alive(): raise ValueError('Camera is already monitoring or stopping.')
            source = camera_source(camera)
            for worker in self.workers.values():
                if worker.thread.is_alive() and worker.source == source:
                    raise ValueError('This source is already running under another camera.')
            worker = Monitor(camera, confidence, self.process, self.capture_factory)
            self.workers[camera['id']] = worker; worker.start()
            return worker

    def get(self, camera_id):
        with self.lock: return self.workers.get(camera_id)

    def stop_all(self):
        with self.lock: workers = list(self.workers.values())
        for worker in workers: worker.stop()
