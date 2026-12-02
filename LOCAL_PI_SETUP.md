# Local Pi inference with laptop-only storage (first phase)

This phase runs the BuildVision inference worker on the Pi and the existing API/storage process on the laptop. The browser still requests live inference from the laptop API, which forwards each frame and camera policy to the Pi. Violations, SQLite, and evidence images are saved by the laptop process. No database or evidence snapshot is deliberately written by the Pi worker. The laptop must stay online: there is no Pi disk queue and unsaved events cannot be recovered after a disconnect. Model files and software are installed on the Pi, separate from evidence.

This is not yet continuous independent background monitoring or simultaneous multiple-camera support. Existing 20-second camera/PPE cooldown still applies. The worker and API use unauthenticated HTTP for video data apart from their shared bearer token: use only a trusted private LAN, never port-forward these services, and do not expose the worker to the internet. The bearer token authenticates requests; it does not encrypt traffic.

## 1. On the Pi

Copy the project and the verified `weights/buildvision-hazards-v0.3.pt` model to the Pi (the model file is not included in Git). Install Python dependencies in a virtual environment as described in `PI_SETUP.md`. The checkpoint SHA-256 is validated by the existing loader. In a terminal on the Pi, from the project directory:

```bash
cd backend
source ../.venv/bin/activate  # adjust if your Pi virtual environment is elsewhere
export OCTAVISION_PI_TOKEN='choose-a-long-random-private-token'
export OCTAVISION_PI_WORKER_HOST='0.0.0.0'
python pi_inference_server.py
```

Find the Pi's local IP with `hostname -I`. Limit TCP port 5010 to the laptop on the Pi firewall if available. Do not share the token or commit it to Git.

## 2. On the Windows laptop

In the backend PowerShell terminal (activate the usual Python environment first):

```powershell
cd "G:\OctaVision V1\OctaVision\backend"
$env:OCTAVISION_PI_WORKER_URL = "http://PI_PRIVATE_IP:5010"
$env:OCTAVISION_PI_TOKEN = "the-same-private-token"
$env:OCTAVISION_LOCAL_ONLY = "1"
python app.py
```

Replace `PI_PRIVATE_IP` with the actual private numeric IP and use the same token as on the Pi. The URL must be HTTP on a private numeric IP; redirects and environment proxies are disabled. Local-only mode blocks the OpenAI insights endpoint. Leave the laptop app and browser running, start a camera and live detection, and check model status and saved evidence. If the Pi worker becomes unavailable, requests fail rather than falling back to laptop inference or queueing on the Pi. Restarting a terminal requires setting its environment variables again.

The current camera setup and inference loop remain browser-driven. Phone camera setup, a two-stream background monitor, a storage-offline indicator on the Pi, tracking-based deduplication, and GPIO buzzer/LED integration are future work. Validate with the actual Pi and cameras before relying on the setup. Existing `PI_SETUP.md` contains historical instructions that may describe different model and relay configurations; use this file for the split above.
