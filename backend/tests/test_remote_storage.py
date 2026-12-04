import os
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import requests
import app
import remote_storage
from laptop_storage_server import Store, create_server

class SplitStorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); base=Path(self.tmp.name)
        self.old_db=app.DB_PATH; self.old_snaps=app.SNAPS; self.old_service=app.violation_service.snaps_dir
        self.laptop=base/'laptop'; self.laptop.mkdir(); self.snaps=self.laptop/'snapshots'; self.snaps.mkdir()
        self.db=self.laptop/'existing.db'; app.DB_PATH=self.db; app.SNAPS=self.snaps; app.violation_service.snaps_dir=self.snaps
        with patch.dict(os.environ, {'OCTAVISION_STORAGE_MODE':'local'}): app.init_db()
        self.token='some-test-token-for-private-storage-only'
        self.server=create_server(Store(self.db,self.snaps),self.token,'127.0.0.1',0)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True); self.thread.start()
        self.pi=base/'pi'; self.pi.mkdir(); app.DB_PATH=self.pi/'should-not-exist.db'; app.SNAPS=self.pi/'snapshots'; app.violation_service.snaps_dir=app.SNAPS
        self.env=patch.dict(os.environ,{'OCTAVISION_STORAGE_MODE':'remote', 'OCTAVISION_STORAGE_URL':f'http://127.0.0.1:{self.server.server_port}', 'OCTAVISION_STORAGE_TOKEN':self.token, 'OCTAVISION_PI_WORKER_URL':''})
        self.env.start(); self.client=app.app.test_client()
    def tearDown(self):
        self.env.stop(); self.server.shutdown(); self.server.server_close(); self.thread.join(2)
        app.DB_PATH=self.old_db; app.SNAPS=self.old_snaps; app.violation_service.db_path=self.old_db; app.violation_service.snaps_dir=self.old_service; self.tmp.cleanup()
    def test_full_remote_flow_and_laptop_evidence(self):
        app.init_db()
        original=self.client.get('/api/sites').get_json()[0]
        result=self.client.post('/api/sites',json={'name':'Site added from Pi','site_type':'construction'})
        self.assertEqual(result.status_code,201)
        with sqlite3.connect(self.db) as db:
            self.assertTrue(db.execute("SELECT 1 FROM sites WHERE name='Site added from Pi'").fetchone())
        cameras=self.client.get('/api/cameras').get_json(); cam=next(c for c in cameras if c['site_id']==original['id'] and c['source_type']=='simulated')
        frame=np.zeros((120,160,3),dtype=np.uint8)
        inference={'has_violation':True,'detections':[{'normalized_label':'no_helmet','confidence':.95,'is_violation':True,'bbox':{'x1':10,'y1':10,'x2':40,'y2':40},'zone_ids':[]}], 'counts':{'no_helmet':1}}
        app.violation_service._cooldowns.clear()
        with patch.object(app,'_decode_image_from_request',return_value=(frame,None)), patch.object(app,'_run_inference',return_value=(inference,None)):
            response=self.client.post('/api/model/infer',json={'camera_id':cam['id']})
        self.assertEqual(response.status_code,200, response.get_data(as_text=True))
        self.assertEqual(len(response.get_json()['recorded_violations']),1)
        gallery=self.client.get('/api/evidence').get_json()['items']
        self.assertEqual(len(gallery),1); self.assertTrue(gallery[0]['available'])
        self.assertTrue((self.snaps/Path(gallery[0]['snapshot_path']).name).is_file())
        self.assertEqual(self.client.get(gallery[0]['snapshot_path']).status_code,200)
        self.assertEqual(self.client.get('/api/reports/analysis?period=weekly').status_code,200)
        self.assertFalse(app.DB_PATH.exists()); self.assertFalse(app.SNAPS.exists())
    def test_failed_evidence_upload_does_not_record_or_fallback(self):
        cam=next(c for c in self.client.get('/api/cameras').get_json() if c['source_type']=='simulated')
        frame=np.zeros((120,160,3),dtype=np.uint8)
        inference={'has_violation':True,'detections':[{'normalized_label':'no_helmet','confidence':.95,'is_violation':True,'bbox':{'x1':10,'y1':10,'x2':40,'y2':40},'zone_ids':[]}], 'counts':{'no_helmet':1}}
        app.violation_service._cooldowns.clear()
        with patch.object(app,'_decode_image_from_request',return_value=(frame,None)), patch.object(app,'_run_inference',return_value=(inference,None)), patch.object(remote_storage,'put_snapshot',side_effect=remote_storage.StorageUnavailable('offline')):
            result=self.client.post('/api/model/infer',json={'camera_id':cam['id']})
        self.assertEqual(result.status_code,503)
        with sqlite3.connect(self.db) as db: self.assertEqual(db.execute('SELECT COUNT(*) FROM violations').fetchone()[0],0)
        self.assertFalse(app.DB_PATH.exists()); self.assertFalse(app.SNAPS.exists())

    def test_storage_health_is_explicit(self):
        result=self.client.get('/api/health')
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.get_json()['storage'],'laptop')
        self.assertTrue(self.client.get('/api/storage/status').get_json()['online'])

    def test_storage_offline_is_explicit_and_no_fallback(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(2)
        response=self.client.get('/api/sites')
        self.assertEqual(response.status_code,503)
        self.assertIn('Laptop storage', response.get_json()['error'])
        self.assertFalse(app.DB_PATH.exists()); self.assertFalse(app.SNAPS.exists())
    def test_wrong_token_and_public_address_fail_closed(self):
        url=os.environ['OCTAVISION_STORAGE_URL']
        self.assertEqual(requests.get(url+'/v1/health').status_code,401)
        with patch.dict(os.environ, {'OCTAVISION_STORAGE_URL':'http://8.8.8.8:5020'}):
            with self.assertRaises(remote_storage.StorageUnavailable): remote_storage.Connection()
    def test_missing_evidence_is_not_storage_failure(self):
        response=self.client.get('/api/snapshots/no_such_image.jpg')
        self.assertEqual(response.status_code,404)
        self.assertFalse(remote_storage.snapshot_exists('no_such_image.jpg'))
        self.assertTrue(self.client.get('/api/storage/status').get_json()['online'])

    def test_remote_transaction_rollback_and_forbidden_attach(self):
        with self.assertRaises(RuntimeError):
            with remote_storage.Connection() as db:
                db.execute("INSERT INTO sites(name,site_type,created_at) VALUES('rollback','road','2026')")
                raise RuntimeError('cancel')
        with sqlite3.connect(self.db) as db:
            self.assertFalse(db.execute("SELECT 1 FROM sites WHERE name='rollback'").fetchone())
        with self.assertRaises(sqlite3.OperationalError):
            with remote_storage.Connection() as db: db.execute("ATTACH DATABASE '/tmp/other.sqlite' AS other")
