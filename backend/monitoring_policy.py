"""Apply camera regions and per-person PPE rules to detector output."""
import json
from roi_service import contains_person, validate_geometry
from site_profiles import SITE_PPE, _is_gear_on_person


def resolve_camera(db, camera_id):
    row = db.execute('SELECT c.id, c.site_id, s.site_type, s.required_ppe FROM cameras c JOIN sites s ON s.id=c.site_id WHERE c.id=? AND s.archived_at IS NULL AND c.archived_at IS NULL', (camera_id,)).fetchone()
    if row is None:
        return None
    site_ppe = json.loads(row['required_ppe']) if row['required_ppe'] is not None else list(SITE_PPE[row['site_type']])
    zones = []
    for z in db.execute('SELECT * FROM zones WHERE site_id=? AND (camera_id IS NULL OR camera_id=?) AND archived_at IS NULL AND enabled=1 AND geometry IS NOT NULL ORDER BY id', (row['site_id'], camera_id)):
        zones.append({'id': z['id'], 'geometry': validate_geometry(json.loads(z['geometry'])), 'required_ppe': z['required_ppe'].split(',') if z['required_ppe'] else []})
    return {'site_id': row['site_id'], 'site_type': row['site_type'], 'required_ppe': site_ppe, 'zones': zones}


def apply_policy(detections, config, width, height):
    """Only associate gear with one in-region person. Unmatched PPE is ignored."""
    persons = [dict(d) for d in detections if d['normalized_label'] == 'person']
    active = []
    for person in persons:
        try:
            matches = [z for z in config['zones'] if contains_person(z['geometry'], person['bbox'], width, height)]
        except (ValueError, TypeError, KeyError):
            continue
        if config['zones'] and not matches:
            continue
        person['zone_ids'] = [z['id'] for z in matches]
        person['required_ppe'] = sorted(set().union(*(set(z['required_ppe']) for z in matches))) if matches else list(config['required_ppe'])
        person['_gear'] = []
        active.append(person)
    for det in detections:
        label = det['normalized_label']
        if label == 'person':
            continue
        gear = label.removeprefix('no_')
        candidates = [p for p in active if gear in p['required_ppe'] and _is_gear_on_person(det['bbox'], p['bbox'], label)]
        if not candidates:
            continue
        # Resolve overlaps deterministically to the nearest person's center.
        bbox = det['bbox']
        cx = (bbox['x1'] + bbox['x2']) / 2
        cy = (bbox['y1'] + bbox['y2']) / 2
        person = min(candidates, key=lambda p: (cx - (p['bbox']['x1'] + p['bbox']['x2']) / 2)**2 + (cy - (p['bbox']['y1'] + p['bbox']['y2']) / 2)**2)
        person['_gear'].append(dict(det))
    result = []
    counts = {'person': len(active), 'full_ppe': 0, 'uncertain': 0}
    all_ppe = set(config['required_ppe']) | {p for z in config['zones'] for p in z['required_ppe']}
    for p in all_ppe:
        counts[p] = counts['no_' + p] = 0
    for person_index, person in enumerate(active):
        gear = person.pop('_gear')
        labels = {d['normalized_label'] for d in gear}
        missing = {p for p in person['required_ppe'] if 'no_' + p in labels}
        person['compliance'] = 'violation' if missing else 'compliant' if set(person['required_ppe']) <= labels else 'uncertain'
        counts['full_ppe'] += person['compliance'] == 'compliant'
        counts['uncertain'] += person['compliance'] == 'uncertain'
        result.append(person)
        for d in gear:
            label = d['normalized_label']
            counts[label] = counts.get(label, 0) + 1
            d['is_violation'] = label.startswith('no_') and label[3:] in missing
            d['zone_ids'] = person['zone_ids']
            d['frame_person_index'] = person_index
            result.append(d)
    return counts, result
