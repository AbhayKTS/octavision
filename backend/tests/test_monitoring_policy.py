import unittest
from monitoring_policy import apply_policy


def det(label, bbox):
    return {'normalized_label': label, 'bbox': dict(zip(('x1','y1','x2','y2'), bbox)), 'confidence': .9, 'is_violation': label.startswith('no_')}


class PolicyTests(unittest.TestCase):
    def test_missing_equipment_is_assigned_to_the_same_person(self):
        config = {'required_ppe':['helmet','vest'], 'zones':[]}
        detections = [det('person',(10,10,90,90)), det('no_helmet',(30,10,50,25)), det('no_vest',(20,40,80,60))]
        _, result = apply_policy(detections, config, 100, 100)
        missing = [d for d in result if d['normalized_label'].startswith('no_')]
        self.assertEqual(len(missing), 2)
        self.assertEqual({d['frame_person_index'] for d in missing}, {0})

    def test_outside_worker_and_their_missing_helmet_are_excluded(self):
        config = {'required_ppe': ['helmet'], 'zones': [{'id': 1, 'required_ppe': ['helmet'], 'geometry': {'type':'rectangle', 'x':0, 'y':0, 'width':.5, 'height':1}}]}
        detections = [det('person', (5, 10, 35, 90)), det('person', (60, 10, 90, 90)), det('no_helmet', (65, 10, 85, 25))]
        counts, result = apply_policy(detections, config, 100, 100)
        self.assertEqual(counts['person'], 1)
        self.assertFalse(any(d['is_violation'] for d in result))
        self.assertEqual(result[0]['compliance'], 'uncertain')

    def test_overlapping_zones_combine_requirements(self):
        zone = {'type':'rectangle', 'x':0, 'y':0, 'width':1, 'height':1}
        config = {'required_ppe': ['vest'], 'zones': [{'id': 1, 'required_ppe':['helmet'], 'geometry':zone}, {'id':2, 'required_ppe':['gloves'], 'geometry':zone}]}
        counts, result = apply_policy([det('person', (10, 10, 90, 90)), det('no_helmet', (30, 10, 50, 25)), det('no_vest', (20, 40, 80, 60))], config, 100, 100)
        self.assertEqual(result[0]['required_ppe'], ['gloves', 'helmet'])
        self.assertEqual(result[0]['zone_ids'], [1, 2])
        self.assertEqual(counts['no_helmet'], 1)
        self.assertNotIn('no_vest', [d['normalized_label'] for d in result])
        self.assertEqual(result[0]['compliance'], 'violation')

    def test_legacy_no_zone_uses_site_policy(self):
        counts, result = apply_policy([det('person', (10, 10, 90, 90))], {'required_ppe':['goggles'], 'zones':[]}, 100, 100)
        self.assertEqual(counts['uncertain'], 1)
        self.assertEqual(result[0]['required_ppe'], ['goggles'])

class InferenceIntegrationTests(unittest.TestCase):
    def test_registered_camera_uses_site_and_excludes_outside_event(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import app
        import numpy as np
        from test_site_profiles import Box, Value
        tmp = tempfile.TemporaryDirectory()
        previous = app.DB_PATH
        app.DB_PATH = Path(tmp.name) / 'integration.db'
        try:
            app.init_db()
            with app.dbconn() as db:
                camera = db.execute('SELECT id FROM cameras WHERE source_type="simulated" LIMIT 1').fetchone()[0]
                zone = db.execute('SELECT id FROM zones WHERE camera_id=?', (camera,)).fetchone()[0]
            client = app.app.test_client()
            client.patch(f'/api/zones/{zone}/configuration', json={'geometry': {'type':'rectangle','x':0,'y':0,'width':.5,'height':1}, 'required_ppe':['helmet']})
            person, missing = Box(0), Box(1)
            person.xyxy = [Value([60,10,90,90])]
            missing.xyxy = [Value([65,10,85,25])]
            class Result:
                boxes = [person, missing]
                names = {0:'person', 1:'no_helmet'}
                orig_shape = (100,100)
            class Model:
                def predict(self, **kwargs): return [Result()]
            with patch.object(app, '_get_model', return_value=(Model(), '/demo.pt', None)), patch.object(app, '_decode_image_from_request', return_value=(np.zeros((100,100,3),dtype=np.uint8), None)):
                result = client.post('/api/model/infer', json={'camera_id':camera, 'site_type':'chemical'}).get_json()
            self.assertEqual(result['site_type'], 'construction')
            self.assertEqual(result['counts']['person'], 0)
            self.assertEqual(result['diagnostics']['raw_person_detections'], 1)
            self.assertEqual(result['diagnostics']['persons_inside'], 0)
            self.assertEqual(result['diagnostics']['active_zones'], 1)
            self.assertTrue(result['diagnostics']['person_class_supported'])
            self.assertEqual(len(result['zones']), 1)
            self.assertFalse(result['has_violation'])
            self.assertEqual(result['recorded_violations'], [])
            person.xyxy = [Value([5,10,35,90])]
            missing.xyxy = [Value([10,10,30,25])]
            with patch.object(app, '_get_model', return_value=(Model(), '/demo.pt', None)), patch.object(app, '_decode_image_from_request', return_value=(np.zeros((100,100,3),dtype=np.uint8), None)):
                response = client.post('/api/model/infer', json={'camera_id':camera, 'site_type':'chemical'})
            self.assertEqual(response.status_code, 200)
            result = response.get_json()
            self.assertTrue(result['has_violation'])
            self.assertEqual(result['counts']['person'], 1)
            self.assertEqual(result['diagnostics']['persons_inside'], 1)
            self.assertEqual(len(result['recorded_violations']), 1)
            self.assertEqual(result['recorded_violations'][0]['violation']['zone_id'], zone)
        finally:
            app.DB_PATH = previous
            app.violation_service.db_path = previous
            tmp.cleanup()
