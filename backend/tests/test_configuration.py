import json
import tempfile
import unittest
from pathlib import Path
import app


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.previous_db = app.DB_PATH
        app.DB_PATH = Path(self.tmp.name) / 'test.db'
        app.init_db()
        self.client = app.app.test_client()
        with app.dbconn() as db:
            self.site = db.execute('SELECT id FROM sites LIMIT 1').fetchone()[0]
            self.camera = db.execute('SELECT id FROM cameras WHERE site_id=? LIMIT 1', (self.site,)).fetchone()[0]
            self.zone = db.execute('SELECT id FROM zones WHERE camera_id=? LIMIT 1', (self.camera,)).fetchone()[0]

    def tearDown(self):
        app.DB_PATH = self.previous_db
        app.violation_service.db_path = self.previous_db
        self.tmp.cleanup()

    def test_geometry_persists_and_blocks_unenforced_ingestion(self):
        geometry = {'type': 'rectangle', 'x': .1, 'y': .1, 'width': .5, 'height': .5}
        response = self.client.patch(f'/api/zones/{self.zone}/configuration', json={'geometry': geometry})
        self.assertEqual(response.status_code, 200)
        app.init_db()
        with app.dbconn() as db:
            self.assertEqual(json.loads(db.execute('SELECT geometry FROM zones WHERE id=?', (self.zone,)).fetchone()[0]), geometry)
        res = self.client.post('/api/detections', json={'site_id': self.site, 'camera_id': self.camera, 'class_name': 'no_helmet', 'confidence': .9})
        self.assertEqual(res.status_code, 409)
        res = self.client.post('/api/violations/from-inference', json={'site_id': self.site, 'camera_id': self.camera, 'detections': []})
        self.assertEqual(res.status_code, 409)

    def test_invalid_geometry_does_not_replace_saved_configuration(self):
        response = self.client.patch(f'/api/zones/{self.zone}/configuration', json={'geometry': {'type': 'rectangle', 'x': 0, 'y': 0, 'width': 0, 'height': 1}})
        self.assertEqual(response.status_code, 400)
        with app.dbconn() as db:
            self.assertIsNone(db.execute('SELECT geometry FROM zones WHERE id=?', (self.zone,)).fetchone()[0])

    def test_site_policy_validates_and_blocks_unenforced_monitoring(self):
        self.assertEqual(self.client.patch(f'/api/sites/{self.site}/policy', json={'required_ppe': ['invalid']}).status_code, 400)
        self.assertEqual(self.client.patch(f'/api/sites/{self.site}/policy', json={'required_ppe': ['goggles', 'respirator']}).status_code, 200)
        with app.dbconn() as db:
            self.assertTrue(app._pending_configuration(db, self.camera))

    def test_reassign_camera_requires_same_site_and_new_geometry(self):
        with app.dbconn() as db:
            db.execute("INSERT INTO sites(name,site_type,created_at) VALUES('Other', 'general', ?)", (app.now(),))
            other = db.execute('SELECT last_insert_rowid()').fetchone()[0]
            db.execute("INSERT INTO cameras(site_id,name,created_at) VALUES(?, 'Other cam', ?)", (other, app.now()))
            other_camera = db.execute('SELECT last_insert_rowid()').fetchone()[0]
            db.execute("INSERT INTO cameras(site_id,name,source_type,created_at) VALUES(?, 'Webcam', 'webcam', ?)", (self.site, app.now()))
            webcam = db.execute('SELECT last_insert_rowid()').fetchone()[0]
            db.commit()
        url = f'/api/zones/{self.zone}/configuration'
        roi = {'type':'rectangle', 'x':0, 'y':0, 'width':.5, 'height':1}
        self.assertEqual(self.client.patch(url, json={'camera_id': other_camera, 'geometry': roi}).status_code, 400)
        self.assertEqual(self.client.patch(url, json={'camera_id': webcam}).status_code, 400)
        self.assertEqual(self.client.patch(url, json={'camera_id': True, 'geometry': roi}).status_code, 400)
        response = self.client.patch(url, json={'camera_id': webcam, 'geometry': roi})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['camera_id'], webcam)

    def test_current_editor_payload_saves_without_unknown_field(self):
        roi = {'type': 'rectangle', 'x': .1, 'y': .1, 'width': .7, 'height': .7}
        response = self.client.patch(f'/api/zones/{self.zone}/configuration', json={
            'camera_id': self.camera, 'geometry': roi, 'enabled': True,
            'required_ppe': ['helmet', 'vest'],
        })
        self.assertEqual(response.status_code, 200)
        saved = response.get_json()
        self.assertEqual(saved['camera_id'], self.camera)
        self.assertEqual(json.loads(saved['geometry']), roi)
        self.assertEqual(saved['required_ppe'], 'helmet,vest')
