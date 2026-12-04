# Full Pi backend with laptop-only database and evidence

This is the intended Pi/laptop split. **Run `backend/pi_backend.py` on the Pi**, not `app.py` and not the older Pi inference-only worker. The Pi backend owns API, inference and monitoring; the laptop runs only `backend/laptop_storage_server.py` for the existing SQLite database and evidence files. The browser frontend still runs on the laptop. No database or evidence snapshot is written to the Pi by this mode. The Pi must reach the laptop storage server at startup; after a disconnect it returns an error and does not queue unsaved events on the Pi. Any event not saved while disconnected is lost. A lost connection during a commit may leave its result unknown; do not blindly retry an event without checking the laptop.

**Prototype / trusted private LAN only.** Storage uses an authenticated HTTP connection; the token, SQL, camera frames and evidence are not encrypted on the local network. The Pi application API has no user authentication. Keep both services off public networks and the internet, and restrict their ports to the two devices using the operating-system firewall. Do not use this as a production safety system. Camera and model performance, connectivity and storage failures must be tested on the actual hardware.

## 1. Laptop: update code and check existing data

Stop the old laptop Flask process. In PowerShell:

```powershell
cd "G:\OctaVision V1\OctaVision"
git pull --ff-only origin main
Test-Path .\backend\data\octavision.db
```

The last command must return `True`. The service will refuse to create a missing database, so make sure this is your actual existing database. The default evidence folder is `backend\data\snapshots`. Keep a backup of the SQLite database and snapshots before migration, with the old backend stopped. Do not delete, move or reinitialize them. If using a nonstandard location, set `OCTAVISION_LAPTOP_DB` and `OCTAVISION_LAPTOP_SNAPSHOTS` to those absolute laptop paths before starting the service.

## 2. Laptop: start storage service

The storage service uses Python's standard library, so Flask, OpenCV and Ultralytics are not required on the laptop for storage. In the same laptop terminal, choose a private random token of **at least 24 characters** and set it without displaying it. Use exactly the same token on the Pi. Do not share it or commit it. For example, generate one locally with `python -c "import secrets; print(secrets.token_urlsafe(32))"`, copy it privately, and then:

```powershell
cd "G:\OctaVision V1\OctaVision\backend"
$storageSecret = Read-Host "Enter new storage token" -AsSecureString
$storagePtr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($storageSecret)
try { $env:OCTAVISION_STORAGE_TOKEN = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($storagePtr) }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($storagePtr) }
$env:OCTAVISION_STORAGE_HOST = "0.0.0.0"
python laptop_storage_server.py
```

Leave this terminal running. Use `ipconfig` in another PowerShell window to find the laptop's current private IPv4 address. Allow port 5020 only on the trusted private network and only to the Pi if the firewall blocks it. Never expose it to the internet. Do not run the old laptop `app.py` simultaneously against the same database.

## 3. Pi: start the full backend

SSH into the Pi. Stop the older `pi_inference_server.py` worker with Ctrl+C. Update and activate the existing CPU-only environment; use the same private storage token (input hidden):

```bash
cd ~/octavision
git pull --ff-only origin main
source .venv/bin/activate
cd backend
read -rsp 'Enter the same laptop storage token: ' OCTAVISION_STORAGE_TOKEN; echo
export OCTAVISION_STORAGE_TOKEN
export OCTAVISION_STORAGE_URL='http://LAPTOP_PRIVATE_IP:5020'
export OCTAVISION_PI_BACKEND_HOST='0.0.0.0'
python pi_backend.py
```

Replace `LAPTOP_PRIVATE_IP` with the numeric IPv4 from `ipconfig`, e.g. `172.20.10.5`. The launcher forces remote storage and disables the old remote-inference URL. It will not start if storage authentication or connection fails. It checks/migrates the existing laptop DB; it does not migrate or copy the database to Pi. Keep this terminal open. Variables need to be set again in a new terminal.

## 4. Laptop: point the frontend at the Pi

In a separate PowerShell terminal:

```powershell
cd "G:\OctaVision V1\OctaVision\frontend"
$env:VITE_API_BASE = "http://PI_PRIVATE_IP:5000"
npm run dev
```

Use the Pi's current numeric IPv4, from `hostname -I`. Open the frontend on the laptop at the address printed by Vite. It can use the browser's laptop webcam while the page is open; a background backend webcam index refers to a webcam attached to the **Pi**, not the laptop. For independent/background laptop or mobile camera feeds, use a local HTTP/MJPEG stream source. The Pi and camera streams must be mutually reachable on the same network. Per-camera worker rates and actual Pi CPU performance require testing.

Check that `/api/health` on Pi says `storage: laptop`; create a non-destructive test event and verify it appears in the laptop database and evidence gallery. Then stop the storage service and verify the Pi reports storage offline and does not save local DB/photos. Restart the storage service and retry; events missed during the outage are not recovered. Do not delete either device's data during verification. The older `pi_inference_server.py` split is a separate legacy setup; do not use both at the same time.
