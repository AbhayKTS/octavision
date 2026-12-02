import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import app


class SiteManagementTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_db = app.DB_PATH
        app.DB_PATH = Path(self.tmp.name) / 'test.db'
        app.init_db()
        self.client = app.app.test_client()
        with app.dbconn() as db:
            self.site = db.execute('SELECT id FROM sites LIMIT 1').fetchone()[0]
            self.camera = db.execute('SELECT id FROM cameras WHERE site_id=? LIMIT 1', (self.site,)).fetchone()[0]
            self.zone = db.execute('SELECT id FROM zones WHERE site_id=? LIMIT 1', (self.site,)).fetchone()[0]
            db.execute("INSERT INTO violations(event_key,site_id,camera_id,zone_id,ppe_type,occurred_at) VALUES('keep',?,?,?,'helmet',?)", (self.site,self.camera,self.zone,app.now()))
            db.commit()
    def tearDown(self):
        app.DB_PATH = self.old_db
        app.violation_service.db_path = self.old_db
        self.tmp.cleanup()
    def test_edit_validates_and_preserves_other_settings(self):
        self.assertEqual(self.client.patch(f'/api/sites/{self.site}', json={'name':'  New name  ', 'site_type':'road', 'location':'North'}).status_code, 200)
        self.assertEqual(self.client.patch(f'/api/sites/{self.site}', json={'name':'   '}).status_code, 400)
        self.assertEqual(self.client.patch(f'/api/sites/{self.site}', json={'site_type':'invalid'}).status_code, 400)
        with app.dbconn() as db:
            row = db.execute('SELECT * FROM sites WHERE id=?', (self.site,)).fetchone()
            self.assertEqual((row['name'],row['site_type'],row['location']), ('New name','road','North'))
            self.assertEqual(db.execute('SELECT COUNT(*) FROM cameras WHERE site_id=?', (self.site,)).fetchone()[0], 2)
    def test_remove_and_restore_keep_history_and_block_monitoring(self):
        self.assertEqual(self.client.delete(f'/api/sites/{self.site}').status_code, 200)
        self.assertFalse(any(s['id']==self.site for s in self.client.get('/api/sites').get_json()))
        self.assertFalse(any(c['site_id']==self.site for c in self.client.get('/api/cameras').get_json()))
        self.assertFalse(any(z['site_id']==self.site for z in self.client.get('/api/zones').get_json()))
        self.assertEqual(len(self.client.get('/api/violations').get_json()), 1)
        self.assertEqual(self.client.post('/api/detections', json={'site_id':self.site,'camera_id':self.camera,'class_name':'no_helmet','confidence':.9}).status_code, 409)
        with patch.object(app, '_decode_image_from_request', return_value=(np.zeros((10,10,3), dtype=np.uint8), None)):
            self.assertEqual(self.client.post('/api/model/infer', json={'camera_id':self.camera}).status_code, 404)
        self.assertEqual(self.client.post(f'/api/sites/{self.site}/restore').status_code, 200)
        self.assertTrue(any(s['id']==self.site for s in self.client.get('/api/sites').get_json()))
        with app.dbconn() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM violations WHERE event_key="keep"').fetchone()[0],1)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM zones WHERE id=?',(self.zone,)).fetchone()[0],1)
