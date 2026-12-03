import base64
import os
import unittest
from unittest.mock import patch
import cv2
import numpy as np
import app
import pi_inference_server

class PiWorkerTests(unittest.TestCase):
    def setUp(self):
        self.client = pi_inference_server.server.test_client()

    def test_authentication_and_missing_key(self):
        with patch.dict(os.environ, {'OCTAVISION_PI_TOKEN': ''}):
            self.assertEqual(self.client.get('/status').status_code, 503)
        with patch.dict(os.environ, {'OCTAVISION_PI_TOKEN': 'secret'}):
            self.assertEqual(self.client.get('/status').status_code, 401)
            self.assertEqual(self.client.get('/status', headers={'Authorization': 'Bearer wrong'}).status_code, 401)

    def test_memory_inference_receives_policy(self):
        _, frame = cv2.imencode('.jpg', np.zeros((100, 100, 3), dtype=np.uint8))
        config = {'required_ppe': ['helmet'], 'zones': []}
        payload = {'image': base64.b64encode(frame).decode('ascii'), 'site_type': 'construction', 'config': config}
        with patch.dict(os.environ, {'OCTAVISION_PI_TOKEN': 'secret'}), patch.object(pi_inference_server, '_run_inference', return_value=({'counts': {'person': 1}}, None)) as run:
            response = self.client.post('/infer', json=payload, headers={'Authorization': 'Bearer secret'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(run.call_args.args[4], config)
        self.assertEqual(run.call_args.args[0].shape, (100, 100, 3))

    def test_rejects_public_host_and_missing_token(self):
        with patch.dict(os.environ, {'OCTAVISION_PI_WORKER_URL': 'http://8.8.8.8:5010', 'OCTAVISION_PI_TOKEN': 'x'}):
            with self.assertRaises(ValueError):
                app._pi_worker_request('/status')
        with patch.dict(os.environ, {'OCTAVISION_PI_WORKER_URL': 'http://192.168.1.5:5010', 'OCTAVISION_PI_TOKEN': ''}):
            with self.assertRaises(ValueError):
                app._pi_worker_request('/status')

    def test_reports_are_local_only_by_default(self):
        env = dict(os.environ)
        env.pop('OCTAVISION_LOCAL_ONLY', None)
        with patch.dict(os.environ, env, clear=True), patch.object(app, 'generate_ai_insights') as ai:
            response = app.app.test_client().post('/api/reports/ai-insights', json={})
        self.assertEqual(response.status_code, 403)
        ai.assert_not_called()

    def test_local_only_disables_ai_report(self):
        with patch.dict(os.environ, {'OCTAVISION_LOCAL_ONLY': '1'}), patch.object(app, 'generate_ai_insights') as ai:
            response = app.app.test_client().post('/api/reports/ai-insights', json={})
        self.assertEqual(response.status_code, 403)
        ai.assert_not_called()
