import importlib.util
import tempfile
import unittest
from pathlib import Path
import cv2
import numpy as np

spec = importlib.util.spec_from_file_location('evaluate_detection', Path(__file__).resolve().parents[2] / 'tools' / 'evaluate_detection.py')
eval_tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eval_tool)

class DetectionEvaluationTests(unittest.TestCase):
    def test_confidence_order_and_one_to_one_matching(self):
        bbox = {'x1':0,'y1':0,'x2':50,'y2':50}
        truth = [{'label':'no_helmet','bbox':bbox}]
        predictions = [{'normalized_label':'no_helmet','confidence':.9,'bbox':bbox},
                       {'normalized_label':'no_helmet','confidence':.8,'bbox':bbox}]
        result = eval_tool.match_frame(truth, predictions, ['no_helmet'], .5)
        self.assertEqual(result['no_helmet'], {'tp':1, 'fp':1, 'fn':0})
        self.assertEqual(eval_tool.match_frame(truth, [], ['no_helmet'], .5)['no_helmet']['fn'], 1)

    def test_inference_policy_and_unsupported_class_are_explicit(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            cv2.imwrite(str(base/'frame.jpg'), np.zeros((100,100,3), dtype=np.uint8))
            box = {'x1':5,'y1':5,'x2':35,'y2':35}
            manifest = {'annotations_complete':True,'site_type':'construction','required_ppe':['helmet','gloves'],
                        'evaluated_classes':['no_helmet','no_gloves'],
                        'frames':[{'image':'frame.jpg','objects':[{'label':'no_helmet','bbox':box}]}]}
            seen = []
            def fake_infer(image, **kwargs):
                seen.append(kwargs)
                return {'detections':[{'normalized_label':'no_helmet','confidence':.7,'bbox':box}]}, None
            report = eval_tool.evaluate(manifest, base, fake_infer, {'no_helmet'}, .25, .5, .45)
            self.assertEqual(seen[0]['config'], {'required_ppe':['helmet','gloves'],'zones':[]})
            self.assertEqual(report['classes']['no_helmet']['recall'], 1)
            self.assertFalse(report['classes']['no_gloves']['model_class_supported'])
            self.assertIsNone(report['classes']['no_gloves']['recall'])

    def test_rejects_incomplete_annotations_and_invalid_boxes(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            cv2.imwrite(str(base/'frame.jpg'), np.zeros((20,20,3), dtype=np.uint8))
            manifest = {'annotations_complete':False,'site_type':'road','required_ppe':['helmet'],
                        'evaluated_classes':['no_helmet'], 'frames':[{'image':'frame.jpg','objects':[]}]}
            with self.assertRaises(ValueError): eval_tool.validate_manifest(manifest, base)
            manifest['annotations_complete'] = True
            manifest['frames'][0]['objects'] = [{'label':'no_helmet','bbox':{'x1':0,'y1':0,'x2':21,'y2':1}}]
            with self.assertRaises(ValueError): eval_tool.validate_manifest(manifest, base)
            manifest['frames'][0]['objects'] = []
            manifest['frames'].append(manifest['frames'][0])
            with self.assertRaises(ValueError): eval_tool.validate_manifest(manifest, base)
