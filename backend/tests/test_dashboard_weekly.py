import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
import app


class DashboardWeeklyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.previous_db = app.DB_PATH
        app.DB_PATH = Path(self.tmp.name) / 'dashboard.db'
        app.init_db()
        self.client = app.app.test_client()
        with app.dbconn() as db:
            self.site = db.execute('SELECT id FROM sites LIMIT 1').fetchone()[0]

    def tearDown(self):
        app.DB_PATH = self.previous_db
        app.violation_service.db_path = self.previous_db
        self.tmp.cleanup()

    def test_last_seven_utc_days_and_test_events(self):
        now = datetime.now(timezone.utc)
        def event(day, source, key):
            stamp = (now - timedelta(days=day)).replace(hour=0, minute=1, second=0, microsecond=0).isoformat()
            return (key, self.site, 'helmet', stamp, source)
        with app.dbconn() as db:
            db.executemany("INSERT INTO violations(event_key,site_id,ppe_type,occurred_at,source) VALUES(?,?,?,?,?)", [event(6, 'model', 'a'), event(6, 'simulated', 'b'), event(7, 'model', 'c'), event(0, 'api_test', 'd')])
            db.commit()
        rows = self.client.get('/api/dashboard').get_json()['daily_counts']
        self.assertEqual(sum(row['count'] for row in rows), 3)
        self.assertEqual(sum(row['model_count'] for row in rows), 1)
        self.assertEqual(sum(row['test_count'] for row in rows), 2)
        self.assertEqual(rows[0]['count'], 2)
