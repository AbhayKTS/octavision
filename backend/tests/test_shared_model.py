import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import app


class SharedModelTests(unittest.TestCase):
    def test_every_site_uses_only_the_verified_model(self):
        with tempfile.TemporaryDirectory() as directory:
            model_path = Path(directory) / 'buildvision-hazards-v0.3.pt'
            model_path.write_bytes(b'verified checkpoint')
            digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
            loads = []
            fake_yolo = lambda path: loads.append(path) or object()
            with patch.object(app, 'BUILDVISION_MODEL', model_path), patch.object(app, 'BUILDVISION_SHA256', digest), patch.dict('sys.modules', {'ultralytics': SimpleNamespace(YOLO=fake_yolo)}), patch.dict(app.MODEL_RUNTIME, {'instances': {}}):
                results = [app._get_model(site) for site in ('construction', 'road', 'general', 'chemical', 'mining')]
                self.assertTrue(all(error is None and path == str(model_path.resolve()) for _, path, error in results))
                self.assertTrue(all(model is results[0][0] for model, _, _ in results))
                self.assertEqual(len(loads), 1)
    def test_missing_or_tampered_model_does_not_load_old_weights(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'buildvision-hazards-v0.3.pt'
            with patch.object(app, 'BUILDVISION_MODEL', path), patch.dict(app.MODEL_RUNTIME, {'instances': {}}):
                model, _, error = app._get_model('road')
                self.assertIsNone(model)
                self.assertIn('not installed', error)
                path.write_bytes(b'bad model')
                model, _, error = app._get_model('road')
                self.assertIsNone(model)
                self.assertIn('checksum mismatch', error)
