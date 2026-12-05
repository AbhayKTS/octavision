import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

# Setup test DB
tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["OCTAVISION_TEST_DB"] = str(Path(tmp.name) / "test.db")

import app as octa_app
octa_app.DB_PATH = Path(os.environ["OCTAVISION_TEST_DB"])
octa_app.violation_service.db_path = octa_app.DB_PATH
octa_app.app.config["TESTING"] = True
octa_app.init_db()


class ViolationServiceTests(unittest.TestCase):
    def setUp(self):
        self.client = octa_app.app.test_client()
        with octa_app.dbconn() as db:
            db.execute("DELETE FROM alerts")
            db.execute("DELETE FROM violations")
            db.execute("DELETE FROM zones")
            db.execute("DELETE FROM cameras")
            db.execute("DELETE FROM sites")
            now = octa_app.now()
            db.execute("INSERT INTO sites(name,site_type,location,created_at) VALUES('Alpha Site','construction','Sector 4',?)", (now,))
            self.site_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
            db.execute("INSERT INTO cameras(site_id,name,source_type,status,created_at) VALUES(?, 'Camera 01 · Live Detection','simulated','Active',?)", (self.site_id, now))
            self.camera_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
            db.execute("INSERT INTO zones(site_id,camera_id,name,required_ppe,created_at) VALUES(?,?, 'Zone 1','helmet,vest',?)", (self.site_id, self.camera_id, now))
            self.zone_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
            db.commit()

        # Clear cooldowns between tests
        octa_app.violation_service._cooldowns.clear()

    def test_live_inference_violation_with_cooldown(self):
        # Frame with both no_helmet and no_vest
        payload = {
            "site_id": self.site_id,
            "camera_id": self.camera_id,
            "zone_id": self.zone_id,
            "detections": [
                {"normalized_label": "no_helmet", "confidence": 0.94, "is_violation": True, "bbox": {"x1": 10, "y1": 10, "x2": 50, "y2": 50}},
                {"normalized_label": "no_vest", "confidence": 0.88, "is_violation": True, "bbox": {"x1": 10, "y1": 50, "x2": 50, "y2": 120}},
                {"normalized_label": "person", "confidence": 0.96, "is_violation": False, "bbox": {"x1": 5, "y1": 5, "x2": 60, "y2": 150}},
            ]
        }

        # 1st call: should create both helmet and vest violations
        with patch('violation_service.hardware.notify') as notify:
            res1 = self.client.post("/api/violations/from-inference", json=payload)
            self.assertEqual(notify.call_count, 2)
            res2 = self.client.post("/api/violations/from-inference", json=payload)
            self.assertEqual(notify.call_count, 2)
        self.assertEqual(res1.status_code, 201)
        data1 = res1.get_json()
        self.assertEqual(len(data1["created"]), 2)
        self.assertEqual(data1["suppressed"], 0)

        # 2nd immediate call: should be suppressed by cooldown (no duplicates in 20s)
        self.assertEqual(res2.status_code, 201)
        data2 = res2.get_json()
        self.assertEqual(len(data2["created"]), 0)
        self.assertEqual(data2["suppressed"], 2)

    def test_invalid_site_camera_and_zone_are_rejected(self):
        base = {"site_id": self.site_id, "camera_id": self.camera_id, "detections": []}
        for values in ({"site_id": 999999}, {"camera_id": 999999}, {"zone_id": "bad"}, {"zone_id": 999999}):
            response = self.client.post("/api/violations/from-inference", json={**base, **values})
            self.assertIn(response.status_code, (400, 404))
        self.assertEqual(self.client.get("/api/violations").get_json(), [])

    def test_combined_kit_and_cooldown(self):
        payload = {'site_id': self.site_id, 'camera_id': self.camera_id, 'detections': [
            {'normalized_label':'no_helmet','confidence':.6,'is_violation':True,'frame_person_index':0},
            {'normalized_label':'no_vest','confidence':.9,'is_violation':True,'frame_person_index':0}]}
        with patch('violation_service.hardware.notify') as notify:
            first = self.client.post('/api/violations/from-inference', json=payload).get_json()
            second = self.client.post('/api/violations/from-inference', json=payload).get_json()
            self.assertEqual(notify.call_count, 1)
        self.assertEqual(len(first['created']), 1)
        self.assertEqual(first['created'][0]['violation']['ppe_type'], 'ppe_kit')
        self.assertEqual(first['created'][0]['violation']['confidence'], .6)
        self.assertIn('PPE kit missing (helmet + vest)', first['created'][0]['alert']['message'])
        self.assertEqual(second['suppressed'], 1)

    def test_different_people_are_not_combined(self):
        payload = {'site_id': self.site_id, 'camera_id': self.camera_id, 'detections': [
            {'normalized_label':'no_helmet','confidence':.7,'is_violation':True,'frame_person_index':0},
            {'normalized_label':'no_vest','confidence':.8,'is_violation':True,'frame_person_index':1}]}
        result = self.client.post('/api/violations/from-inference', json=payload).get_json()
        self.assertEqual({item['violation']['ppe_type'] for item in result['created']}, {'helmet', 'vest'})

    def test_invalid_detections_and_wrong_site_ppe_are_rejected(self):
        base = {"site_id": self.site_id, "camera_id": self.camera_id}
        for detections in ("bad", [None], [{"normalized_label": "no_helmet", "confidence": float("nan"), "is_violation": True}], [{"normalized_label": "no_chemical_suit", "confidence": .9, "is_violation": True}]):
            response = self.client.post("/api/violations/from-inference", json={**base, "detections": detections})
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get("/api/violations").get_json(), [])

    def test_violation_resolution_lifecycle(self):
        payload = {
            "site_id": self.site_id,
            "camera_id": self.camera_id,
            "detections": [
                {"normalized_label": "no_helmet", "confidence": 0.95, "is_violation": True, "bbox": {"x1": 0, "y1": 0, "x2": 20, "y2": 20}}
            ]
        }
        res = self.client.post("/api/violations/from-inference", json=payload)
        vid = res.get_json()["created"][0]["violation"]["id"]

        # Check detail
        detail = self.client.get(f"/api/violations/{vid}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.get_json()["status"], "Open")

        # Resolve
        resolve_res = self.client.patch(f"/api/violations/{vid}", json={"status": "Resolved"})
        self.assertEqual(resolve_res.status_code, 200)
        self.assertEqual(resolve_res.get_json()["status"], "Resolved")

        # Alerts should be acknowledged automatically upon resolution
        alerts = self.client.get("/api/alerts").get_json()
        matching_alert = next((a for a in alerts if a["violation_id"] == vid), None)
        self.assertIsNotNone(matching_alert)
        self.assertEqual(matching_alert["status"], "Acknowledged")


if __name__ == "__main__":
    unittest.main()

