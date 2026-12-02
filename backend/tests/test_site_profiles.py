import unittest
from site_profiles import process_boxes, supported

class Value:
    def __init__(self, value): self.value = value
    def item(self): return self.value
    def tolist(self): return self.value

class Box:
    def __init__(self, index):
        self.cls = Value(index)
        self.conf = Value(.9)
        self.xyxy = [Value([0, 0, 20, 20])]

class SiteProfileTests(unittest.TestCase):
    def test_road_filters_chemical_and_keeps_explicit_missing_gloves(self):
        counts, detections = process_boxes([Box(0), Box(1), Box(2)], {0: 'person', 1: 'chemical_suit', 2: 'no-gloves'}, 'road')
        self.assertEqual([x['normalized_label'] for x in detections], ['person', 'no_gloves'])
        self.assertTrue(detections[1]['is_violation'])
        self.assertEqual(counts['no_gloves'], 1)

    def test_person_alone_does_not_create_a_violation(self):
        _, detections = process_boxes([Box(0)], {0: 'person'}, 'construction')
        self.assertFalse(detections[0]['is_violation'])

    def test_public_model_class_aliases(self):
        caps = supported({0: 'Hard_hat', 1: 'No-Helmet', 2: 'Glove', 3: 'No-Glove', 4: 'Vest', 5: 'No-Vest', 6: 'Worker'}, 'road')
        for item in ('helmet', 'vest', 'gloves'):
            self.assertEqual(caps[item], {'present': True, 'missing': True})

    def test_positive_only_model_does_not_claim_missing_support(self):
        capabilities = supported({0: 'person', 1: 'gloves'}, 'chemical')
        self.assertTrue(capabilities['gloves']['present'])
        self.assertFalse(capabilities['gloves']['missing'])
        self.assertFalse(capabilities['respirator']['present'])

if __name__ == '__main__': unittest.main()

class ConservativeComplianceTests(unittest.TestCase):
    def test_large_person_does_not_generate_synthetic_missing_ppe(self):
        person = Box(0)
        person.xyxy = [Value([0, 0, 100, 200])]
        counts, detections = process_boxes([person], {0: 'person'}, 'construction')
        self.assertEqual(counts['no_helmet'], 0)
        self.assertEqual(counts['no_vest'], 0)
        self.assertEqual(detections[0]['compliance'], 'uncertain')
        self.assertFalse(any(d['is_violation'] for d in detections))

    def test_positive_helmet_is_not_absence_capability(self):
        self.assertFalse(supported({0: 'person', 1: 'helmet'}, 'general')['helmet']['missing'])

class BuildVisionClassTests(unittest.TestCase):
    def test_model_labels_map_to_supported_equipment(self):
        names = {0:'person', 1:'hardhat', 2:'no-hardhat', 3:'safety vest', 4:'no-safety vest', 5:'gloves', 6:'safety shoes', 7:'goggles', 8:'no-goggles', 9:'no-gloves'}
        caps = supported(names, 'construction', ['helmet', 'vest', 'gloves', 'goggles', 'protective_boots'])
        for item in ('helmet', 'vest', 'gloves', 'goggles'):
            self.assertEqual(caps[item], {'present': True, 'missing': True})
        self.assertEqual(caps['protective_boots'], {'present': True, 'missing': False})
        _, detections = process_boxes([Box(4), Box(6)], names, 'construction', ['vest','protective_boots'])
        self.assertEqual([d['normalized_label'] for d in detections], ['no_vest', 'protective_boots'])
        self.assertTrue(detections[0]['is_violation'])
