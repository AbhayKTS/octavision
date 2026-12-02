"""Site policies and conservative detector-label normalization.

Policies are examples and must be configured for the actual site and model.
A missing detection alone never proves that equipment is absent.
"""
SITE_PPE = {
    'general': ('helmet', 'vest'),
    'construction': ('helmet', 'vest', 'gloves'),
    'road': ('helmet', 'vest', 'gloves'),
    'chemical': ('gloves', 'goggles', 'face_shield', 'respirator', 'chemical_suit', 'protective_boots'),
    'mining': ('helmet', 'vest', 'gloves', 'protective_boots', 'respirator'),
}
ALIASES = {
    'person': 'person', 'human': 'person', 'worker': 'person',
    'hardhat': 'helmet', 'hard_hat': 'helmet', 'with_helmet': 'helmet',
    'safety_helmet': 'helmet', 'safety_vest': 'vest', 'with_vest': 'vest',
    'glove': 'gloves', 'safety_gloves': 'gloves',
    'goggle': 'goggles', 'safety_goggles': 'goggles',
    'boots': 'protective_boots', 'safety_boots': 'protective_boots', 'safety_shoes': 'protective_boots',
    'suit': 'chemical_suit', 'no_hardhat': 'no_helmet', 'no_hard_hat': 'no_helmet',
    'without_helmet': 'no_helmet', 'helmet_missing': 'no_helmet',
    'without_vest': 'no_vest', 'vest_missing': 'no_vest', 'no_safety_vest': 'no_vest',
    'no_glove': 'no_gloves', 'without_gloves': 'no_gloves',
    'no_boots': 'no_protective_boots',
}

def normalize(label):
    key = str(label).strip().lower().replace(' ', '_').replace('-', '_')
    return ALIASES.get(key, key)

def supported(names, site_type, required_ppe=None):
    labels = {normalize(n) for n in (names.values() if isinstance(names, dict) else names)}
    required = required_ppe if required_ppe is not None else SITE_PPE.get(site_type, SITE_PPE['construction'])
    res = {}
    for p in required:
        present = p in labels
        # A missed positive detection is not evidence of absence.
        missing = 'no_' + p in labels
        res[p] = {'present': present, 'missing': missing}
    return res


def _boxes_overlap_fraction(box_a, box_b):
    """Fraction of box_a area that is covered by box_b."""
    ax1, ay1, ax2, ay2 = box_a['x1'], box_a['y1'], box_a['x2'], box_a['y2']
    bx1, by1, bx2, by2 = box_b['x1'], box_b['y1'], box_b['x2'], box_b['y2']
    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0
    inter_area = (ix2 - ix1) * (iy2 - iy1)
    a_area = max((ax2 - ax1) * (ay2 - ay1), 1)
    return inter_area / float(a_area)


def _is_gear_on_person(gear_box, person_box, gear_type):
    """
    Check if a piece of PPE (or explicit missing box) belongs to a person.
    """
    px1, py1, px2, py2 = person_box['x1'], person_box['y1'], person_box['x2'], person_box['y2']
    pw = max(px2 - px1, 1)
    ph = max(py2 - py1, 1)
    gx1, gy1, gx2, gy2 = gear_box['x1'], gear_box['y1'], gear_box['x2'], gear_box['y2']
    gcx = (gx1 + gx2) / 2.0
    gcy = (gy1 + gy2) / 2.0

    # Horizontal alignment: gear center within person bounds (+ 15% tolerance)
    if not (px1 - 0.15 * pw <= gcx <= px2 + 0.15 * pw):
        return False

    if gear_type in ('helmet', 'no_helmet'):
        # Head zone: top 45% of person (or up to 20% above head)
        return (py1 - 0.20 * ph <= gcy <= py1 + 0.45 * ph)

    if gear_type in ('vest', 'no_vest'):
        # Torso zone: 10% to 80% of person height
        return (py1 + 0.10 * ph <= gcy <= py1 + 0.80 * ph)

    return _boxes_overlap_fraction(gear_box, person_box) > 0.20


def process_boxes(boxes, names, site_type, required_ppe=None):
    required = required_ppe if required_ppe is not None else SITE_PPE.get(site_type, SITE_PPE['construction'])
    counts = {p: 0 for p in required}
    counts.update({'no_' + p: 0 for p in required})
    counts.update({'person': 0, 'full_ppe': 0})
    detections = []
    for box in boxes or []:
        raw = str(names[int(box.cls.item())])
        label = normalize(raw)
        missing = label.startswith('no_') and label[3:] in required
        if label != 'person' and label not in required and not missing:
            continue
        coords = [int(v) for v in box.xyxy[0].tolist()]
        counts[label] += 1
        item = {
            'class_name': raw,
            'normalized_label': label,
            'confidence': round(float(box.conf.item()), 4),
            'bbox': dict(zip(('x1', 'y1', 'x2', 'y2'), coords)),
            'is_violation': missing,
            'label_text': label.replace('_', ' ').upper(),
        }
        if missing:
            item['violation_type'] = label[3:]
        detections.append(item)

    # A person is compliant only when every required item is visibly associated.
    # Missing positive detections are uncertain, never synthetic violations.
    persons = [d for d in detections if d['normalized_label'] == 'person']
    for person in persons:
        observed = {
            p for p in required
            if any(d['normalized_label'] == p and _is_gear_on_person(d['bbox'], person['bbox'], p)
                   for d in detections)
        }
        explicit_missing = {
            p for p in required
            if any(d['normalized_label'] == 'no_' + p and _is_gear_on_person(d['bbox'], person['bbox'], 'no_' + p)
                   for d in detections)
        }
        person['compliance'] = ('violation' if explicit_missing else
                                'compliant' if set(required).issubset(observed) else 'uncertain')
        if person['compliance'] == 'compliant':
            counts['full_ppe'] += 1

    return counts, detections
