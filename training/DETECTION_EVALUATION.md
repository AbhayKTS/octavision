# Local detection evaluation (phase 2)

This evaluates **the same BuildVision inference and full-frame PPE/person association used by the app**, not only raw model boxes. It uses a fixed confidence threshold and class-specific one-to-one box matching. It reports per-class true positives, false positives, false negatives, support, precision, recall, and F1. It is **not mAP**, an incident-level alert test, or a measure of site compliance. ROI filtering, tracking, live camera/alert latency, and evidence storage require separate tests.

Use held-out, manually labelled frames from the actual camera/site that were not used for training or threshold selection. Split by source video, shift or location to avoid near-duplicate leakage. Include varied lighting, distance, camera angles, occlusion, PPE present and genuinely missing, and frames with nobody. Secure permission to record workers. Metrics are only valid if every object in every evaluated class is exhaustively annotated in every frame, including images without that class. Do not silently omit hard or uncertain examples; document exclusions and review disputed labels. Do not infer missing PPE from an unclear image. Label the visible head/torso/hand area for missing classes, consistently with the checkpoint's bounding-box conventions. For association to work, the system must detect the person too.

Create a JSON manifest next to your local test images. Boxes are **pixel coordinates** (`x1,y1,x2,y2`, left/top/right/bottom), not normalized coordinates. Names are the app's normalized labels. Example structure only (use actual images and verified annotations):

```json
{
  "annotations_complete": true,
  "site_type": "construction",
  "required_ppe": ["helmet", "vest"],
  "evaluated_classes": ["person", "helmet", "no_helmet", "vest", "no_vest"],
  "frames": [
    {"image": "images/example.jpg", "objects": [
      {"label": "person", "bbox": {"x1": 20, "y1": 10, "x2": 200, "y2": 400}},
      {"label": "no_helmet", "bbox": {"x1": 60, "y1": 15, "x2": 140, "y2": 80}},
      {"label": "vest", "bbox": {"x1": 45, "y1": 100, "x2": 170, "y2": 250}}
    ]},
    {"image": "images/empty.jpg", "objects": []}
  ]
}
```

The entire image is evaluated, with **no ROI**; annotate all visible instances of every declared class in every frame. Include `person` when you want a person metric; it is still detected for PPE association if not listed. Classes not listed are not scored. `required_ppe` defines which PPE classes the application can return; an unsupported model class is marked as such in the report. Do not include uncertain or incompletely annotated classes as evaluated classes. The script validates image dimensions, duplicate paths, labels and box coordinates, but **cannot verify annotation completeness**.

On Windows, with the project's Python environment active and the verified checkpoint installed:

```powershell
cd "G:\OctaVision V1\OctaVision"
python tools/evaluate_detection.py --manifest "G:\my-test-data\manifest.json" --output "evaluation_results\heldout-01.json" --confidence 0.25
```

Each report path must be new; reruns never overwrite prior results. `--match-iou` defaults to 0.50 for matching annotation boxes, while `--nms-iou` defaults to 0.45 for the detector. Precision/recall at this chosen confidence are **not** AP/mAP. No labelled examples yields `null` recall, and no predictions yields `null` precision. The report records checkpoint and manifest SHA-256, parameters, support and mean inference time including first-frame load; this timing excludes camera acquisition, network and UI. No images or paths are written into the report. Images are read locally; the tool has no upload step. Keep footage, annotations and result reports out of Git and any cloud-synced folder.

Choose confidence on a separate validation set, then run the chosen value on the held-out set once. For reproducibility document source, consent, collection dates, split method, annotation quality, device/software and sample counts separately; hashes alone do not establish representative coverage. Run formal model mAP and on-site real-time/ROI/incident evaluations separately before claiming readiness.
