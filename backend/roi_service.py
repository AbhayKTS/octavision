"""Validation and spatial membership for normalized camera regions.

Coordinates are relative to the original frame, not the displayed preview.
Points on a region's boundary count as inside.
"""
import math


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError('coordinates must be finite numbers between 0 and 1')
    return float(value)


def _cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(a, b, p):
    return abs(_cross(a, b, p)) < 1e-12 and min(a[0], b[0]) - 1e-12 <= p[0] <= max(a[0], b[0]) + 1e-12 and min(a[1], b[1]) - 1e-12 <= p[1] <= max(a[1], b[1]) + 1e-12


def _intersects(a, b, c, d):
    x, y, z, w = _cross(a, b, c), _cross(a, b, d), _cross(c, d, a), _cross(c, d, b)
    return ((x > 0 > y or y > 0 > x) and (z > 0 > w or w > 0 > z)) or any((_on_segment(a, b, c), _on_segment(a, b, d), _on_segment(c, d, a), _on_segment(c, d, b)))


def validate_geometry(geometry):
    """Return a canonical geometry or raise ValueError for invalid input."""
    if not isinstance(geometry, dict):
        raise ValueError('geometry must be an object')
    if geometry.get('type') == 'rectangle':
        try:
            x, y, width, height = (_number(geometry[k]) for k in ('x', 'y', 'width', 'height'))
        except KeyError as exc:
            raise ValueError('rectangle requires x, y, width and height') from exc
        if width <= 0 or height <= 0 or x + width > 1 or y + height > 1:
            raise ValueError('rectangle must have positive area and fit within the frame')
        return {'type': 'rectangle', 'x': x, 'y': y, 'width': width, 'height': height}
    if geometry.get('type') != 'polygon':
        raise ValueError('geometry type must be rectangle or polygon')
    points = geometry.get('points')
    if not isinstance(points, list) or len(points) < 3 or len(points) > 256:
        raise ValueError('polygon requires 3 to 256 points')
    if any(not isinstance(p, (list, tuple)) or len(p) != 2 for p in points):
        raise ValueError('each polygon point must contain two coordinates')
    points = [(_number(p[0]), _number(p[1])) for p in points]
    if len(set(points)) != len(points):
        raise ValueError('polygon points must be distinct')
    n = len(points)
    area = abs(sum(points[i][0] * points[(i + 1) % n][1] - points[(i + 1) % n][0] * points[i][1] for i in range(n)))
    if area < 1e-12:
        raise ValueError('polygon must have positive area')
    for i in range(n):
        for j in range(i + 1, n):
            if j == i + 1 or (i == 0 and j == n - 1):
                continue
            if _intersects(points[i], points[(i + 1) % n], points[j], points[(j + 1) % n]):
                raise ValueError('polygon must not intersect itself')
    return {'type': 'polygon', 'points': [list(p) for p in points]}


def contains_point(geometry, x, y):
    """Test a normalized point against a validated region."""
    x, y = _number(x), _number(y)
    if geometry['type'] == 'rectangle':
        return geometry['x'] <= x <= geometry['x'] + geometry['width'] and geometry['y'] <= y <= geometry['y'] + geometry['height']
    points = geometry['points']
    inside = False
    for i, a in enumerate(points):
        b = points[(i + 1) % len(points)]
        if _on_segment(a, b, (x, y)):
            return True
        if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]:
            inside = not inside
    return inside


def contains_person(geometry, bbox, frame_width, frame_height):
    """Use the bottom center of a person's bounding box as the ground point."""
    if frame_width <= 0 or frame_height <= 0:
        raise ValueError('frame dimensions must be positive')
    return contains_point(geometry, (bbox['x1'] + bbox['x2']) / (2 * frame_width), bbox['y2'] / frame_height)
