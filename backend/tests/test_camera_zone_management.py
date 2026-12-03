import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import app
from monitoring_policy import resolve_camera

class CameraZoneManagementTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.previous = app.DB_PATH
        app.DB_PATH = Path(self.tmp.name) / 'test.db'
        app.init_db()
        self.client = app.app.test_client()
        with app.dbconn() as d:
            self.cam = d.execute("SELECT id FROM cameras WHERE source_type='simulated'").fetchone()[0]
            self.zone = d.execute('SELECT id FROM zones WHERE camera_id=?', (self.cam,)).fetchone()[0]
            self.site = d.execute('SELECT site_id FROM cameras WHERE id=?', (self.cam,)).fetchone()[0]
            d.execute("INSERT INTO violations(event_key,site_id,camera_id,zone_id,ppe_type,occurred_at) VALUES('keep',?,?,?,'helmet',?)", (self.site, self.cam, self.zone, app.now()))
            d.commit()
        self.roi = {'type':'rectangle','x':0,'y':0,'width':.5,'height':1}
        self.client.patch(f'/api/zones/{self.zone}/configuration', json={'geometry': self.roi})

    def tearDown(self):
        app.DB_PATH = self.previous
        app.violation_service.db_path = self.previous
        self.tmp.cleanup()

    def test_camera_archive_restore_preserves_history_and_zone(self):
        self.assertEqual(self.client.delete(f'/api/cameras/{self.cam}').status_code, 200)
        self.assertNotIn(self.cam, [c['id'] for c in self.client.get('/api/cameras').get_json()])
        self.assertNotIn(self.zone, [z['id'] for z in self.client.get('/api/zones').get_json()])
        with app.dbconn() as d:
            self.assertIsNone(resolve_camera(d, self.cam))
            self.assertEqual(d.execute("SELECT COUNT(*) FROM violations WHERE event_key='keep' AND camera_id=? AND zone_id=?", (self.cam,self.zone)).fetchone()[0], 1)
        with patch.object(app, '_decode_image_from_request', return_value=(np.zeros((10,10,3), dtype=np.uint8), None)):
            self.assertEqual(self.client.post('/api/model/infer', json={'camera_id':self.cam}).status_code, 404)
        self.assertEqual(self.client.post(f'/api/cameras/{self.cam}/restore').status_code, 200)
        with app.dbconn() as d:
            self.assertEqual(len(resolve_camera(d, self.cam)['zones']), 1)

    def test_zone_rename_archive_restore_and_report(self):
        self.assertEqual(self.client.patch(f'/api/zones/{self.zone}', json={'name':'  Loading bay  '}).status_code, 200)
        self.assertEqual(self.client.patch(f'/api/zones/{self.zone}', json={'name':'  '}).status_code, 400)
        self.assertEqual(self.client.delete(f'/api/zones/{self.zone}').status_code, 200)
        with app.dbconn() as d:
            self.assertEqual(resolve_camera(d, self.cam)['zones'], [])
            self.assertEqual(d.execute('SELECT COUNT(*) FROM violations WHERE zone_id=?', (self.zone,)).fetchone()[0], 1)
        report = self.client.get('/api/reports/analysis?period=weekly').get_json()
        self.assertNotIn(self.zone, [z['zone_id'] for z in report['zone_checks']])
        self.assertEqual(self.client.post(f'/api/zones/{self.zone}/restore').status_code, 200)
        with app.dbconn() as d:
            self.assertEqual(resolve_camera(d, self.cam)['zones'][0]['geometry'], self.roi)

    def test_source_change_clears_archived_boundaries(self):
        self.client.delete(f'/api/zones/{self.zone}')
        self.assertEqual(self.client.patch(f'/api/cameras/{self.cam}', json={'name':'New camera'}).status_code, 200)
        with app.dbconn() as d:
            self.assertEqual(json.loads(d.execute('SELECT geometry FROM zones WHERE id=?', (self.zone,)).fetchone()[0]), self.roi)
        result = self.client.patch(f'/api/cameras/{self.cam}', json={'source_type':'webcam'})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.get_json()['zones_requiring_reconfiguration'], 1)
        self.client.post(f'/api/zones/{self.zone}/restore')
        with app.dbconn() as d:
            row = d.execute('SELECT enabled,geometry FROM zones WHERE id=?', (self.zone,)).fetchone()
            self.assertEqual((row['enabled'],row['geometry']), (0,None))

    def test_source_change_invalidates_shared_boundaries(self):
        with app.dbconn() as d:
            d.execute("INSERT INTO zones(site_id,camera_id,name,required_ppe,created_at,geometry,enabled) VALUES(?,NULL,'Shared','helmet',?,?,1)", (self.site, app.now(), json.dumps(self.roi)))
            shared = d.execute('SELECT last_insert_rowid()').fetchone()[0]
            d.commit()
        self.assertEqual(self.client.patch(f'/api/cameras/{self.cam}', json={'source_type':'webcam'}).status_code, 200)
        with app.dbconn() as d:
            row = d.execute('SELECT enabled, geometry FROM zones WHERE id=?', (shared,)).fetchone()
            self.assertEqual((row['enabled'], row['geometry']), (0, None))

    def test_restore_zone_requires_camera_and_invalid_edits_fail(self):
        self.assertEqual(self.client.patch(f'/api/cameras/{self.cam}', json={'source_type':'rtsp','source_url':''}).status_code, 400)
        self.assertEqual(self.client.patch(f'/api/cameras/{self.cam}', json={'site_id':999}).status_code, 400)
        self.client.delete(f'/api/zones/{self.zone}')
        self.client.delete(f'/api/cameras/{self.cam}')
        self.assertEqual(self.client.post(f'/api/zones/{self.zone}/restore').status_code, 409)
        self.client.post(f'/api/cameras/{self.cam}/restore')
        self.assertEqual(self.client.post(f'/api/zones/{self.zone}/restore').status_code, 200)
