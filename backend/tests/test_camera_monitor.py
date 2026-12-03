import tempfile
import time
import unittest
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import cv2
from pathlib import Path
from unittest.mock import patch
import numpy as np
import app
from camera_monitor import MonitorManager, camera_source

class FakeCapture:
    def __init__(self, source): self.source = source
    def isOpened(self): return True
    def read(self): return True, np.full((80,100,3), self.source, dtype=np.uint8)
    def release(self): pass

def wait_until(condition, timeout=4):
    end = time.monotonic()+timeout
    while time.monotonic() < end:
        if condition(): return True
        time.sleep(.02)
    return False

class CameraMonitorTests(unittest.TestCase):
    def test_network_urls_are_local_and_private(self):
        for url in ('http://8.8.8.8/video', 'http://example.com/video', 'http://user:pass@192.168.1.2/video', 'https://192.168.1.2/video', 'file:///tmp/x'):
            with self.assertRaises(ValueError): camera_source({'source_type':'network','source_url':url})
        self.assertEqual(camera_source({'source_type':'network','source_url':'http://192.168.1.2:8080/video'}), 'http://192.168.1.2:8080/video')
        self.assertEqual(camera_source({'source_type':'webcam','source_url':''}), 0)
        with self.assertRaises(ValueError): camera_source({'source_type':'webcam','source_url':'-1'})

    def test_two_workers_independent_and_stop(self):
        seen = []
        def process(camera, image, confidence, stopped):
            seen.append((camera['id'],int(image[0,0,0]),confidence))
            return {'counts':{'person':camera['id']},'zones':[],'detections':[]}
        manager = MonitorManager(process, FakeCapture)
        first = manager.start({'id':1,'source_type':'webcam','source_url':'0'}, .2)
        second = manager.start({'id':2,'source_type':'webcam','source_url':'1'}, .4)
        try:
            self.assertTrue(wait_until(lambda: first.status()['state']=='monitoring' and second.status()['state']=='monitoring'))
            self.assertIn((1,0,.2),seen); self.assertIn((2,1,.4),seen)
            self.assertEqual(first.status()['result']['counts']['person'], 1)
            self.assertEqual(second.status()['result']['counts']['person'], 2)
            self.assertIsNotNone(first.jpeg())
            with self.assertRaises(ValueError): manager.start({'id':3,'source_type':'webcam','source_url':'0'}, .2)
            first.stop(); self.assertTrue(wait_until(lambda:not first.thread.is_alive()))
            self.assertTrue(second.status()['running'])
        finally:
            manager.stop_all(); self.assertTrue(wait_until(lambda:not second.thread.is_alive()))

    def test_local_mjpeg_reconnects_after_disconnect(self):
        _, jpeg = cv2.imencode('.jpg', np.zeros((80,100,3), dtype=np.uint8))
        image = jpeg.tobytes()
        class Handler(BaseHTTPRequestHandler):
            requests_seen = 0
            def log_message(self, *args): pass
            def do_GET(self):
                Handler.requests_seen += 1
                self.send_response(200)
                self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=frame')
                self.end_headers()
                try:
                    for _ in range(10):
                        self.wfile.write(b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + image + b'\r\n')
                        self.wfile.flush()
                        time.sleep(.08)
                except (BrokenPipeError, ConnectionResetError): pass
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        seen=[]
        def process(camera, image, confidence, stopped):
            seen.append(camera['id'])
            return {'counts':{},'detections':[],'zones':[]}
        manager=MonitorManager(process)
        worker=manager.start({'id':5,'source_type':'network','source_url':f'http://127.0.0.1:{server.server_port}/video'},.25)
        try:
            self.assertTrue(wait_until(lambda:bool(seen), 5))
            self.assertTrue(wait_until(lambda:Handler.requests_seen >= 2, 8))
        finally:
            worker.stop(); worker.thread.join(6); server.shutdown(); server.server_close()
        self.assertFalse(worker.thread.is_alive())

    def test_failed_inference_never_shows_stale_frame(self):
        def fail(*args): raise RuntimeError('offline')
        manager = MonitorManager(fail, FakeCapture)
        worker = manager.start({'id':4,'source_type':'webcam','source_url':''}, .25)
        try:
            self.assertTrue(wait_until(lambda: worker.status()['state']=='error'))
            self.assertIsNone(worker.status()['result']); self.assertIsNone(worker.jpeg())
        finally:
            worker.stop(); self.assertTrue(wait_until(lambda:not worker.thread.is_alive()))

class MonitorApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.old_db=app.DB_PATH; self.old_manager=app.monitors; self.old_snaps=app.violation_service.snaps_dir
        app.DB_PATH=Path(self.tmp.name)/'db.sqlite'; app.init_db()
        app.violation_service.snaps_dir=Path(self.tmp.name)
        app.violation_service._cooldowns.clear()
        app.monitors=MonitorManager(app._process_monitor_frame, FakeCapture)
        self.client=app.app.test_client()
        with app.dbconn() as db:
            self.site=db.execute('SELECT id FROM sites LIMIT 1').fetchone()[0]
            db.execute("INSERT INTO cameras(site_id,name,source_type,source_url,created_at) VALUES(?,'One','webcam','0',?)",(self.site,app.now()))
            self.one=db.execute('SELECT last_insert_rowid()').fetchone()[0]
            db.execute("INSERT INTO cameras(site_id,name,source_type,source_url,created_at) VALUES(?,'Two','webcam','1',?)",(self.site,app.now()))
            self.two=db.execute('SELECT last_insert_rowid()').fetchone()[0]; db.commit()
    def tearDown(self):
        app.monitors.stop_all()
        for w in list(app.monitors.workers.values()): w.thread.join(3)
        app.monitors=self.old_manager; app.DB_PATH=self.old_db; app.violation_service.db_path=self.old_db; app.violation_service.snaps_dir=self.old_snaps; self.tmp.cleanup()
    def test_background_runs_independently_and_uses_camera_policy(self):
        seen=[]
        def infer(image, site_type, conf, iou, config):
            seen.append((int(image[0,0,0]), config['site_id'], conf))
            return {'counts':{'person':1},'detections':[], 'has_violation':False,'zones':[]}, None
        with patch.object(app, '_run_inference', side_effect=infer):
            self.assertEqual(self.client.post(f'/api/cameras/{self.one}/monitor/start',json={'confidence':.3}).status_code,202)
            self.assertEqual(self.client.post(f'/api/cameras/{self.two}/monitor/start',json={'confidence':.4}).status_code,202)
            self.assertTrue(wait_until(lambda:len(seen)>=2))
            self.assertIn((0,self.site,.3),seen); self.assertIn((1,self.site,.4),seen)
            self.assertTrue(wait_until(lambda:self.client.get(f'/api/cameras/{self.one}/monitor/frame').status_code == 200))
            self.assertEqual(self.client.delete(f'/api/cameras/{self.one}').status_code,409)
            self.assertEqual(self.client.post(f'/api/cameras/{self.one}/monitor/stop').status_code,200)
            self.assertTrue(wait_until(lambda:not app.monitors.get(self.one).thread.is_alive()))
            self.assertTrue(app.monitors.get(self.two).status()['running'])
    def test_two_camera_violations_and_local_evidence_are_independent(self):
        def infer(image, site_type, conf, iou, config):
            det={'normalized_label':'no_helmet','confidence':.9,'is_violation':True,'bbox':{'x1':5,'y1':5,'x2':30,'y2':30},'zone_ids':[]}
            return {'counts':{'no_helmet':1},'detections':[det], 'has_violation':True,'zones':[]}, None
        with patch.object(app, '_run_inference', side_effect=infer):
            self.client.post(f'/api/cameras/{self.one}/monitor/start',json={})
            self.client.post(f'/api/cameras/{self.two}/monitor/start',json={})
            def created():
                with app.dbconn() as db: return db.execute('SELECT COUNT(*) FROM violations').fetchone()[0] == 2
            self.assertTrue(wait_until(created))
            with app.dbconn() as db:
                rows=db.execute('SELECT camera_id,snapshot_path FROM violations ORDER BY camera_id').fetchall()
            self.assertEqual([r['camera_id'] for r in rows],[self.one,self.two])
            self.assertTrue(all((Path(self.tmp.name)/r['snapshot_path'].split('/')[-1]).is_file() for r in rows))

    def test_missing_evidence_is_visible_on_camera_status(self):
        def infer(image, site_type, conf, iou, config):
            det={'normalized_label':'no_helmet','confidence':.9,'is_violation':True,'bbox':{'x1':5,'y1':5,'x2':30,'y2':30},'zone_ids':[]}
            return {'counts':{},'detections':[det], 'has_violation':True,'zones':[]}, None
        with patch.object(app, '_run_inference', side_effect=infer), patch.object(app.violation_service, 'save_annotated_evidence', return_value=''):
            self.client.post(f'/api/cameras/{self.one}/monitor/start',json={})
            self.assertTrue(wait_until(lambda:bool(app.monitors.get(self.one).status()['evidence_warning'])))

    def test_rejects_bad_source_and_confidence(self):
        self.assertEqual(self.client.post(f'/api/cameras/{self.one}/monitor/start',json={'confidence':'nan'}).status_code,400)
        res=self.client.post('/api/cameras',json={'site_id':self.site,'name':'Internet','source_type':'network','source_url':'http://8.8.8.8/video'})
        self.assertEqual(res.status_code,201)
        self.assertEqual(self.client.post(f"/api/cameras/{res.get_json()['id']}/monitor/start",json={}).status_code,409)
