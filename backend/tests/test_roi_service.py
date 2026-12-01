import unittest

from roi_service import contains_person, contains_point, validate_geometry


class RoiServiceTests(unittest.TestCase):
    def test_rectangle_membership_scales_with_resolution(self):
        roi = validate_geometry({'type': 'rectangle', 'x': .25, 'y': .25, 'width': .5, 'height': .5})
        self.assertTrue(contains_person(roi, {'x1': 40, 'x2': 60, 'y2': 70}, 100, 100))
        self.assertTrue(contains_person(roi, {'x1': 80, 'x2': 120, 'y2': 140}, 200, 200))
        self.assertFalse(contains_person(roi, {'x1': 0, 'x2': 20, 'y2': 70}, 100, 100))
        self.assertTrue(contains_point(roi, .25, .75))

    def test_concave_polygon_and_edge(self):
        roi = validate_geometry({'type': 'polygon', 'points': [[0, 0], [1, 0], [1, 1], [.5, .5], [0, 1]]})
        self.assertTrue(contains_point(roi, .5, .25))
        self.assertFalse(contains_point(roi, .5, .75))
        self.assertTrue(contains_point(roi, .25, .75))

    def test_invalid_geometries(self):
        cases = [None, {'type': 'rectangle', 'x': 0, 'y': 0, 'width': 0, 'height': 1},
                 {'type': 'rectangle', 'x': .5, 'y': 0, 'width': .6, 'height': 1},
                 {'type': 'rectangle', 'x': True, 'y': 0, 'width': .5, 'height': 1},
                 {'type': 'polygon', 'points': [[0, 0], [1, 1], [0, 1], [1, 0]]},
                 {'type': 'polygon', 'points': [[0, 0], [1, 0], [1, 0]]}]
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ValueError):
                validate_geometry(case)


if __name__ == '__main__':
    unittest.main()
