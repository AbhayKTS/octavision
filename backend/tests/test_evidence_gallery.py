import tempfile
import unittest
from pathlib import Path
import app

class EvidenceGalleryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.old_db=app.DB_PATH; self.old_snaps=app.SNAPS
        app.DB_PATH=Path(self.tmp.name)/'db.sqlite'; app.SNAPS=Path(self.tmp.name)/'snapshots'; app.SNAPS.mkdir(); app.init_db()
        self.client=app.app.test_client()
        with app.dbconn() as d:
            site=d.execute('SELECT id FROM sites LIMIT 1').fetchone()[0]
            zone=d.execute('SELECT id FROM zones LIMIT 1').fetchone()[0]
            for key, path in [('one','/api/snapshots/one.jpg'),('missing','/api/snapshots/missing.jpg'),('external','https://elsewhere.example/x.jpg'),('traversal','/api/snapshots/../secret.jpg'),('test','/api/snapshots/test.svg')]:
                d.execute("INSERT INTO violations(event_key,site_id,zone_id,ppe_type,occurred_at,snapshot_path,source) VALUES(?,?,?,'helmet',?,?,?)", (key,site,zone,app.now(),path,'simulated' if key=='test' else 'model'))
            d.commit()
        (app.SNAPS/'one.jpg').write_bytes(b'test image')
        (app.SNAPS/'test.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
    def tearDown(self):
        app.DB_PATH=self.old_db; app.SNAPS=self.old_snaps; app.violation_service.db_path=self.old_db; self.tmp.cleanup()
    def test_paginated_local_references_missing_and_source(self):
        page=self.client.get('/api/evidence?limit=2').get_json()
        self.assertIsNotNone(page['next_before'])
        other=self.client.get(f"/api/evidence?limit=2&before={page['next_before']}").get_json()
        data=page['items']+other['items']
        self.assertEqual({x['snapshot_path'] for x in data}, {'/api/snapshots/one.jpg','/api/snapshots/missing.jpg','/api/snapshots/test.svg'})
        self.assertFalse(next(x for x in data if x['snapshot_path'].endswith('missing.jpg'))['available'])
        self.assertTrue(next(x for x in data if x['snapshot_path'].endswith('one.jpg'))['available'])
        self.assertEqual(next(x for x in data if x['snapshot_path'].endswith('test.svg'))['source'],'simulated')
        self.assertIsNone(other['next_before'])
    def test_rejects_invalid_paging(self):
        for query in ('limit=0','limit=101','limit=x','before=-1','before=x'):
            self.assertEqual(self.client.get('/api/evidence?'+query).status_code,400)
