import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
import app

class SiteTrendsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.previous = app.DB_PATH
        app.DB_PATH = Path(self.temp.name)/'data.db'; app.init_db(); self.client = app.app.test_client()
        with app.dbconn() as db:
            self.site1=db.execute('SELECT id FROM sites ORDER BY id LIMIT 1').fetchone()[0]
            self.site2=db.execute("INSERT INTO sites(name,site_type,created_at) VALUES('Empty site','road',?)",(app.now(),)).lastrowid
            self.site3=db.execute("INSERT INTO sites(name,site_type,created_at,archived_at) VALUES('Archived site','road',?,?)",(app.now(),app.now())).lastrowid
            def event(key, site, day, source):
                stamp=(datetime.now(timezone.utc)-timedelta(days=day)).isoformat()
                db.execute("INSERT INTO violations(event_key,site_id,ppe_type,occurred_at,source) VALUES(?,?,'helmet',?,?)",(key,site,stamp,source))
            event('one',self.site1,0,'model'); event('test',self.site1,0,'simulated'); event('older',self.site1,12,'adapter'); event('archived',self.site3,1,'model'); db.commit()
    def tearDown(self):
        app.DB_PATH=self.previous; app.violation_service.db_path=self.previous; self.temp.cleanup()
    def test_weekly_site_isolation_test_counts_and_zero_days(self):
        response=self.client.get('/api/reports/site-trends?period=weekly')
        self.assertEqual(response.status_code,200); data=response.get_json()
        sites={x['site_id']:x for x in data['sites']}
        self.assertEqual(set(sites),{self.site1,self.site2,self.site3})
        self.assertEqual(sites[self.site1]['total_events'],2); self.assertEqual(sites[self.site1]['test_events'],1)
        self.assertEqual(sum(x['count'] for x in sites[self.site1]['days']),2)
        self.assertEqual(sites[self.site2]['total_events'],0); self.assertEqual(len(sites[self.site2]['days']),7)
        self.assertTrue(sites[self.site3]['archived']); self.assertEqual(data['timezone'],'UTC')
    def test_monthly_and_site_filter(self):
        data=self.client.get(f'/api/reports/site-trends?period=monthly&site_id={self.site1}').get_json()
        self.assertEqual(len(data['sites']),1); self.assertEqual(len(data['sites'][0]['days']),30)
        self.assertEqual(data['sites'][0]['total_events'],3); self.assertEqual(data['sites'][0]['test_events'],1)
        self.assertEqual(self.client.get('/api/reports/site-trends?period=year').status_code,400)
        self.assertEqual(self.client.get('/api/reports/site-trends?site_id=-1').status_code,400)
        self.assertEqual(self.client.get('/api/reports/site-trends?site_id=999999').status_code,404)
    def test_trends_do_not_change_report_test_exclusion(self):
        report=self.client.get(f'/api/reports/analysis?period=weekly&site_id={self.site1}').get_json()
        self.assertEqual(report['total_events'],1); self.assertEqual(report['excluded_test_events'],1)

    def test_daily_hourly_and_site_equipment(self):
        data=self.client.get(f'/api/reports/site-trends?period=daily&site_id={self.site1}').get_json()
        self.assertEqual(data['granularity'], 'hour')
        self.assertEqual(len(data['sites'][0]['days']), 24)
        self.assertEqual(data['sites'][0]['total_events'], 2)
        self.assertEqual(data['sites'][0]['test_events'], 1)
        report=self.client.get(f'/api/reports/analysis?period=daily&site_id={self.site1}').get_json()
        self.assertEqual(report['total_events'], 1)
        self.assertEqual(report['by_site_equipment'][0]['equipment'], 'helmet')
        self.assertEqual(report['by_site_equipment'][0]['count'], 1)
