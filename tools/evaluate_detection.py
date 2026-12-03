#!/usr/bin/env python3
"""Local, held-out, fixed-threshold evaluation of the application's full-frame policy."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
import cv2
from site_profiles import SITE_PPE, normalize


def box_iou(a, b):
    x1 = max(a['x1'], b['x1']); y1 = max(a['y1'], b['y1'])
    x2 = min(a['x2'], b['x2']); y2 = min(a['y2'], b['y2'])
    overlap = max(0, x2-x1) * max(0, y2-y1)
    area_a = (a['x2']-a['x1']) * (a['y2']-a['y1'])
    area_b = (b['x2']-b['x1']) * (b['y2']-b['y1'])
    union = area_a + area_b - overlap
    return overlap / union if union > 0 else 0.0


def match_frame(ground_truth, predictions, classes, threshold):
    """Greedily match same-class boxes by descending prediction confidence."""
    totals = {label: {'tp': 0, 'fp': 0, 'fn': 0} for label in classes}
    for label in classes:
        truth = [x for x in ground_truth if x['label'] == label]
        predicted = sorted((x for x in predictions if x['normalized_label'] == label),
                           key=lambda x: x['confidence'], reverse=True)
        used = set()
        for prediction in predicted:
            choices = [(box_iou(prediction['bbox'], expected['bbox']), i)
                       for i, expected in enumerate(truth) if i not in used]
            score, index = max(choices, default=(0.0, -1))
            if index >= 0 and score >= threshold:
                used.add(index); totals[label]['tp'] += 1
            else:
                totals[label]['fp'] += 1
        totals[label]['fn'] = len(truth) - len(used)
    return totals


def validate_manifest(data, base):
    if not isinstance(data, dict) or data.get('annotations_complete') is not True:
        raise ValueError('Set annotations_complete to true only after all evaluated classes are exhaustively labelled in every frame.')
    site_type = data.get('site_type')
    if site_type not in SITE_PPE:
        raise ValueError('Invalid site_type.')
    required = data.get('required_ppe')
    catalog = set().union(*SITE_PPE.values())
    if not isinstance(required, list) or any(not isinstance(x, str) or x not in catalog for x in required) or len(set(required)) != len(required):
        raise ValueError('required_ppe must be a unique list of known equipment identifiers.')
    classes = data.get('evaluated_classes')
    allowed = {'person'} | set(required) | {'no_' + x for x in required}
    if not isinstance(classes, list) or not classes or any(not isinstance(x, str) or x not in allowed for x in classes) or len(set(classes)) != len(classes):
        raise ValueError('evaluated_classes must be a unique non-empty list of person and/or required PPE classes.')
    frames = data.get('frames')
    if not isinstance(frames, list) or not frames:
        raise ValueError('At least one annotated frame is required.')
    seen = set(); validated = []
    for index, frame in enumerate(frames):
        if not isinstance(frame, dict) or not isinstance(frame.get('image'), str) or not frame['image'].strip():
            raise ValueError(f'Frame {index + 1} requires an image path.')
        path = (base / frame['image']).resolve()
        if path in seen: raise ValueError('Duplicate image path in manifest.')
        seen.add(path)
        if not path.is_file(): raise ValueError(f'Frame {index + 1} image does not exist.')
        image = cv2.imread(str(path))
        if image is None: raise ValueError(f'Frame {index + 1} image could not be decoded.')
        h, w = image.shape[:2]
        labels = frame.get('objects')
        if not isinstance(labels, list): raise ValueError(f'Frame {index + 1} requires an objects list, empty if none.')
        for obj in labels:
            if not isinstance(obj, dict) or obj.get('label') not in classes or not isinstance(obj.get('bbox'), dict):
                raise ValueError(f'Frame {index + 1} contains an invalid or unevaluated class.')
            box = obj['bbox']
            if set(box) != {'x1','y1','x2','y2'} or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in box.values()):
                raise ValueError(f'Frame {index + 1} has invalid bounding-box coordinates.')
            if not (0 <= box['x1'] < box['x2'] <= w and 0 <= box['y1'] < box['y2'] <= h):
                raise ValueError(f'Frame {index + 1} bounding box lies outside the image.')
        validated.append((path, labels))
    return site_type, required, classes, validated


def evaluate(data, base, infer, supported_classes, conf, match_iou, nms_iou):
    site_type, required, classes, frames = validate_manifest(data, base)
    totals = {label: {'tp':0, 'fp':0, 'fn':0} for label in classes}
    times = []
    for path, expected in frames:
        image = cv2.imread(str(path))
        start = time.perf_counter()
        result, error = infer(image, site_type=site_type, conf=conf, iou=nms_iou,
                              config={'required_ppe': required, 'zones': []})
        times.append(time.perf_counter() - start)
        if error: raise RuntimeError(error)
        for label, counts in match_frame(expected, result['detections'], classes, match_iou).items():
            for key in counts: totals[label][key] += counts[key]
    results = {}
    for label, counts in totals.items():
        tp, fp, fn = counts['tp'], counts['fp'], counts['fn']
        precision = tp / (tp + fp) if tp + fp else None
        recall = tp / (tp + fn) if tp + fn else None
        results[label] = {**counts, 'support': tp + fn, 'model_class_supported': label in supported_classes,
                          'precision': precision, 'recall': recall,
                          'f1': (2 * precision * recall / (precision + recall)) if precision is not None and recall is not None and precision + recall else (0.0 if precision is not None and recall is not None else None)}
    return {'site_type':site_type, 'required_ppe':required, 'frames':len(frames),
            'confidence_threshold':conf, 'matching_iou':match_iou, 'nms_iou':nms_iou,
            'mean_inference_seconds_including_first_frame':sum(times)/len(times), 'classes':results,
            'limitations':['Fixed-threshold full-frame application detections, not mAP.',
                           'No ROI, event persistence, person tracking, camera, alert or end-to-end latency evaluation.',
                           'Scores are valid only if all evaluated objects were exhaustively labelled and the set is held out and representative.',
                           'No positive examples means recall is unavailable; no predictions means precision is unavailable.',
                           'Results are frame-level box matches, not incident rates or site-wide compliance.']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True, help='New JSON report path; never overwrites an existing file')
    parser.add_argument('--confidence', type=float, default=.25)
    parser.add_argument('--match-iou', type=float, default=.5)
    parser.add_argument('--nms-iou', type=float, default=.45)
    args = parser.parse_args()
    if any(not math.isfinite(v) or not 0 < v <= 1 for v in (args.confidence,args.match_iou,args.nms_iou)):
        parser.error('thresholds must be greater than 0 and at most 1')
    try:
        raw = args.manifest.read_bytes(); manifest = json.loads(raw)
        validate_manifest(manifest, args.manifest.resolve().parent)
        if args.output.exists(): raise ValueError('Output already exists; choose a new file.')
        import app
        model, path, error = app._get_model()
        if error: raise RuntimeError(error)
        names = model.names.values() if isinstance(model.names, dict) else model.names
        result = evaluate(manifest, args.manifest.resolve().parent, app._run_inference,
                          {normalize(name) for name in names}, args.confidence, args.match_iou, args.nms_iou)
        result.update({'generated_at_utc':datetime.now(timezone.utc).isoformat(),
                       'checkpoint_sha256':hashlib.sha256(Path(path).read_bytes()).hexdigest(),
                       'manifest_sha256':hashlib.sha256(raw).hexdigest(),
                       'model_name':'BuildVision v0.3', 'policy':'full-frame; same PPE association as live inference'})
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x', encoding='utf-8') as stream:
            json.dump(result, stream, indent=2, allow_nan=False)
        print(f'Evaluated {result["frames"]} frames. Report saved locally to {args.output}.')
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f'Evaluation failed: {exc}', file=sys.stderr); return 1
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
