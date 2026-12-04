# Raspberry Pi and site-specific detection update

See [PI_SETUP.md](PI_SETUP.md) for the current setup, model requirements, site-specific behavior and limitations. Some earlier starter notes below are historical.

# OctaVision Local Starter — Milestone 2

React + Flask + SQLite dashboard with simulated events plus a model-independent detection ingestion API and an optional YOLO adapter scaffold.

## Requirements
- Windows 10/11
- Python 3.10+
- Node.js 18+ and npm
- VS Code

## Start backend
Open the project folder in VS Code, then Terminal → New Terminal:

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

If PowerShell blocks activation, run:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

Backend: http://127.0.0.1:5000  
Health check: http://127.0.0.1:5000/api/health

## Start frontend
Open a second VS Code terminal, leaving Flask running:

```powershell
cd frontend
npm install
npm run dev
```

Open the URL printed by Vite, usually http://localhost:5173.

## New endpoint: POST /api/detections

The endpoint is model-independent. It accepts normalized predictions from any detector. Only `no_helmet` creates a violation and alert; `helmet` is accepted as a non-violation observation.

Example PowerShell test (with backend running). Use IDs from the seeded demo site/camera; the starter normally seeds site ID `1` and camera ID `1` in a fresh database:

```powershell
$body = @{
  site_id = 1
  camera_id = 1
  class_name = "no_helmet"
  confidence = 0.93
  event_key = "manual-test-no-helmet-001"
  source = "api_test"
} | ConvertTo-Json

Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:5000/api/detections" -ContentType "application/json" -Body $body
```

Repeat the exact request to verify duplicate handling: it should return `duplicate = true` instead of creating another violation.

Test the helmet class by changing `class_name` to `"helmet"` and using a new `event_key`. It should not create a violation or alert.

The API also validates site/camera/optional zone IDs, class names, confidence (`0`–`1`), timestamp format and source. Use the same `event_key` for retries of one detection event to prevent duplicate violations.

## Automated API tests
In the backend terminal with the virtual environment active:

```powershell
python -m unittest discover -s tests -v
```

The tests use a temporary SQLite database and cover no-helmet violation creation, helmet non-violation handling, duplicate-event idempotency, and invalid confidence rejection.

## Optional YOLO adapter (only once weights are trained)
The API itself does not require Ultralytics. Install adapter dependencies separately:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements-model.txt
```

When you have a trained `best.pt` and a test image, run from the `backend` folder:

```powershell
python model_adapter\yolo_adapter.py --image "C:\path\to\test.jpg" --weights "C:\path\to\best.pt" --site-id 1 --camera-id 1
```

Optional zone:
```powershell
python model_adapter\yolo_adapter.py --image "C:\path\to\test.jpg" --weights "C:\path\to\best.pt" --site-id 1 --camera-id 1 --zone-id 1
```

Before running it, edit `backend\model_adapter\yolo_adapter.py` → `CLASS_MAP` to match the exact class names shown by your model. For example, if your dataset classes are `helmet` and `no-helmet`, add `"no-helmet": "no_helmet"` to the map. The adapter currently handles a single image, not webcam or RTSP streams.

## Start chemical site model workflow
You can now select model type from the frontend Live Monitoring page (`construction`, `chemical`, `road`, `mining`, `general`).

For chemical PPE, prepare a YOLO dataset and train a separate model run (example):

```powershell
cd backend
.\.venv\Scripts\Activate.ps1

# Example only: replace with your chemical dataset YAML
yolo detect train data="..\datasets\chemical-ppe\data.yaml" model="..\weights\yolo26n.pt" epochs=80 imgsz=640 project="..\runs\detect\runs\octavision" name="chemical_v1"
```

After training, set the chemical weights path in model registry (SQLite) to the generated `best.pt`:

```powershell
t:/octa/OctaVision/.venv/Scripts/python.exe -c "import sqlite3;db='t:/octa/OctaVision/backend/data/octavision.db';w='t:/octa/OctaVision/runs/detect/runs/octavision/chemical_v1/weights/best.pt';con=sqlite3.connect(db);cur=con.cursor();cur.execute('UPDATE model_registry SET version=?, status=?, weights_path=? WHERE site_type=?',('chemical_v1','Connected',w,'chemical'));con.commit();con.close();print('chemical model connected')"
```

Once saved, frontend image upload and live camera inference can run with `Site model = Chemical`.

## Existing dashboard workflow
- Dashboard → **Simulate violation** still works.
- Events are saved to SQLite and create alerts.
- Check Violations and Alert Center; resolve/acknowledge items.
- Add sites, cameras and hazard zones under Configuration.
- Reports displays daily totals from SQLite.

## Important scope notes
- Existing simulated workflow remains available.
- The API records a missing-helmet event as a violation and creates an alert; a helmet-present prediction does not.
- The YOLO adapter is a scaffold until model weights are trained and class labels are confirmed.
- Image evidence is not uploaded by this adapter yet; `snapshot_path` is only an optional reference field.
- No live webcam/RTSP processing, authentication, polygon zone drawing, PDF export, or production security yet.
- Flask listens on localhost only.

### Zone cameras and analysis reports

Each camera belongs to one site. For a new site, open **Hazard Zones → Configure boundary** and use **Add laptop webcam** if no camera is registered, or register the desired source under **Sites & Cameras** first. Select that camera, start its preview, and draw and save the boundary for that view. A browser webcam requires permission and a secure context (HTTPS or localhost); an RTSP source is not supported by the zone preview.

**Reports** generates weekly (last seven UTC calendar days) or monthly (last 30 UTC calendar days) analyses for all sites or a selected site. The report counts saved `model` and `adapter` violation events, excludes `simulated` and `api_test` events, and checks the current zone configuration. Rule-based recommendations are always included. Optional OpenAI insights are disabled by default; enabling them requires `OCTAVISION_LOCAL_ONLY=0` and `OPENAI_API_KEY` in the backend environment; `OCTAVISION_OPENAI_MODEL` can override the default `gpt-4.1-mini`. The API receives aggregate counts and anonymized current zone-issue counts, not site names, evidence or individual events. AI requests may incur charges; users can disable them in the report form. If the API is unavailable, the rule-based report remains available. Current zone checks do not prove historical monitoring or camera connectivity; recorded events do not establish compliance rates or model accuracy. Use the browser's Print / Save PDF option to export. The endpoint is `GET /api/reports/analysis?period=weekly|monthly&site_id=<optional id>`.

### BuildVision construction PPE model (optional)

For all site profiles, [BuildVision v0.3](https://huggingface.co/constructelligence/construction-site-safety-hazards) can be installed and explicitly activated using the project Python environment:

```bash
python tools/install_construction_model.py --activate
```

Start the backend once before running this command so the local database and model registry exist; stop it before activating and restart it afterward. The installer downloads a revision-pinned checkpoint, verifies SHA-256, keeps existing model files, and records the previous construction registry entry in `weights/construction-registry-backup-*.json`. The installer updates the construction registry entry, while inference uses this one verified checkpoint for every site type. On Windows, run the command with your project's active virtual environment. Install `backend/requirements-model.txt` if Ultralytics is not already installed.

The checkpoint is a third-party, pretrained model, not a model trained by this project. Its weights are AGPL-3.0 licensed. Model card results are not guarantees for your cameras; validate class-wise performance using representative, held-out footage. This model does not cover all chemical or mining PPE. `no-mask` is intentionally ignored, and unsupported or missed detections must not be taken as proof of safety. Model weights and registry backups remain local and are ignored by Git.


### Shared BuildVision model and new sites

The same verified BuildVision v0.3 construction-trained checkpoint is used for every site profile; old registry paths and legacy weights are not used for inference. It is not a validated chemical or mining detector, and unsupported PPE cannot be verified. Each camera is registered to one site. When a new site has no camera, Live Monitoring offers **Add laptop webcam to this site**; then select it and configure that camera's boundary under Hazard Zones. Configure the boundary on the correct view and keep the person's bottom-center inside it. If detection is missing, check the live **Detection check** message and confidence threshold. RTSP live detection remains unsupported.

For independent background laptop webcam and local HTTP/MJPEG camera monitoring, see [MULTI_CAMERA_SETUP.md](MULTI_CAMERA_SETUP.md).

The **Database** page lists database-linked local evidence in worksite/zone groups, with capture dates and times shown in the browser's local timezone. Images are served by the existing backend from `backend/data/snapshots`; no upload is performed by this page. Missing files are marked unavailable, and simulated/API-test records are labelled. Records are loaded in pages of 60; search and source filters apply to records already loaded. Orphan files without database references are not included.

The Reports page also shows live per-site daily trends for the selected 7- or 30-day UTC window. These charts count all recorded events, including simulated/API-test events, which are separately identified; the generated rule-based report continues to exclude those test sources. Empty active sites display zero counts, while archived sites appear if they have events in the selected period. Charts refresh while the Reports page is open; zero events do not prove safety or camera uptime.

For the full Pi backend with the existing laptop-only database and evidence service, see [LOCAL_PI_SETUP.md](LOCAL_PI_SETUP.md).
