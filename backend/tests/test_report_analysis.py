import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
import app


class ReportAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = app.DB_PATH
        app.DB_PATH = Path(self.tmp.name) / 'reports.db'
        app.init_db()
        self.client = app.app.test_client()
        with app.dbconn() as db:
            self.site = db.execute('SELECT id FROM sites LIMIT 1').fetchone()[0]
            self.zone = db.execute('SELECT id FROM zones LIMIT 1').fetchone()[0]
            def add(key, days, source):
                ts = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
                db.execute("INSERT INTO violations(event_key,site_id,zone_id,ppe_type,status,occurred_at,source) VALUES(?,?,?,'helmet','Open',?,?)", (key,self.site,self.zone,ts,source))
            add('model-recent', 1, 'model')
            add('model-month', 12, 'model')
            add('test', 1, 'simulated')
            db.commit()
    def tearDown(self):
        app.DB_PATH = self.old
        app.violation_service.db_path = self.old
        self.tmp.cleanup()
    def test_weekly_monthly_exclude_tests_and_check_zone(self):
        weekly = self.client.get('/api/reports/analysis?period=weekly').get_json()
        monthly = self.client.get('/api/reports/analysis?period=monthly').get_json()
        self.assertEqual((weekly['total_events'], monthly['total_events']), (1,2))
        self.assertEqual(weekly['excluded_test_events'], 1)
        self.assertEqual(weekly['method'], 'rule_based')
        self.assertTrue(any('Boundary is not configured.' in z['issues'] for z in weekly['zone_checks']))
    def test_breakdowns_previous_period_and_evidence_references(self):
        with app.dbconn() as db:
            camera = db.execute('SELECT id FROM cameras WHERE site_id=? LIMIT 1', (self.site,)).fetchone()[0]
            db.execute("UPDATE violations SET camera_id=?, snapshot_path='/api/snapshots/example.jpg' WHERE event_key='model-recent'", (camera,))
            db.commit()
        report = self.client.get(f'/api/reports/analysis?period=weekly&site_id={self.site}').get_json()
        self.assertEqual(sum(item['count'] for item in report['daily_trend']), 1)
        self.assertEqual(len(report['daily_trend']), 7)
        self.assertEqual(report['by_location'][0]['camera_id'], camera)
        self.assertEqual(report['evidence_references'], {'linked':1, 'missing':0})
        self.assertEqual(report['previous_period']['total_events'], 1)
        self.assertEqual(report['excluded_test_events'], 1)

    def test_invalid_scope(self):
        self.assertEqual(self.client.get('/api/reports/analysis?period=yearly').status_code, 400)
        self.assertEqual(self.client.get('/api/reports/analysis?site_id=999999').status_code, 404)
        self.assertEqual(self.client.get('/api/reports/analysis?site_id=abc').status_code, 400)

    def test_ai_report_endpoint_falls_back_when_key_missing(self):
        from unittest.mock import patch
        import os
        with patch.dict(os.environ, {'OPENAI_API_KEY': '', 'OCTAVISION_LOCAL_ONLY': '0'}):
            response = self.client.post('/api/reports/ai-insights', json={'period':'weekly', 'site_id':self.site})
        self.assertEqual(response.status_code, 503)
        self.assertIn('not configured', response.get_json()['error'])
        self.assertEqual(self.client.get('/api/reports/analysis?period=weekly').status_code, 200)
