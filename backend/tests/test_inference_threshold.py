import unittest
from unittest.mock import patch
import numpy as np
import app


class ConfidenceThresholdTests(unittest.TestCase):
    def test_requested_threshold_is_passed_to_model(self):
        class Result:
            boxes = []
            names = {0: 'person'}
            orig_shape = (100, 100)
        class Model:
            def __init__(self): self.thresholds = []
            def predict(self, **kwargs):
                self.thresholds.append(kwargs['conf'])
                return [Result()]
        model = Model()
        with patch.object(app, '_get_model', return_value=(model, 'mock.pt', None)):
            for value in (0.0, 0.1, 0.25, 0.8):
                result, error = app._run_inference(np.zeros((100, 100, 3), dtype=np.uint8), conf=value)
                self.assertIsNone(error)
                self.assertIsNotNone(result)
        self.assertEqual(model.thresholds, [0.0, 0.1, 0.25, 0.8])
