# Background monitoring with laptop and mobile cameras

## Pi backend: laptop webcam relay

With the full backend on the Pi, a `webcam` index refers to a device attached to the Pi, not the Windows laptop. On Windows, update the project and install `opencv-python` in a Python environment, then run from the project root:

```powershell
python -m pip install opencv-python
python tools\laptop_camera_relay.py --allow-ip 172.20.10.7
```

Use the Pi's current private IPv4. Keep this terminal running. Register a **Local network camera (HTTP/MJPEG)** using `http://LAPTOP_IP:8085/video` and start its monitor. The relay serves only the specified Pi address and localhost; the connection is unauthenticated, unencrypted HTTP. Use a trusted private LAN and restrict Windows firewall port 8085 to the Pi. Frames are held in memory, not saved by the relay. OpenCV must be allowed to use the webcam; close other camera applications first. A camera or IP can change after reboot; the relay and monitoring do not automatically restart. Backend inference, Pi load, and actual laptop/phone camera operation need verification on the hardware.

Stop existing monitoring before editing a source. Editing the source disables and clears affected camera-specific and shared zone boundaries; review the application warning and redraw/enable affected boundaries before monitoring. Adding new cameras avoids changing the existing records.

The backend runs one in-memory capture/inference worker per camera. Workers continue after leaving the page or closing the dashboard, **only while the backend process remains running**. Restarting the backend stops monitoring; start cameras again manually. Source-specific policies and zones are loaded for each inference. The existing 20-second camera/PPE cooldown is not person tracking, and simultaneous people can still be grouped or suppressed. Alerts and evidence are saved on the laptop by the existing service. If an alert is created without a saved image, the corresponding card displays an evidence warning until the worker is restarted.

## Laptop webcam

1. If the backend runs on the laptop, add a camera with type **Laptop / USB webcam**. For a Pi backend, use the relay above instead. The backend opens webcam index `0` by default; enter `1`, `2`, etc. for other physical USB cameras. Indices are assigned by the operating system and can change. The browser's camera list is not a reliable way to identify the backend index.
2. On **Live Monitoring → Multiple cameras**, choose the starting confidence and press **Start monitoring** on that camera. Stop the legacy browser webcam first; two applications usually cannot own one physical webcam at the same time.
3. In **Hazard Zones**, configure the correct camera and boundary. For webcam preview you may need to stop its background worker first to let the browser use the device, draw/save the boundary, stop preview and restart background monitoring.

## Mobile on local Wi-Fi

1. Connect phone and laptop to the same trusted private Wi-Fi. Use a phone camera application that **serves an HTTP MJPEG stream locally**. Confirm its exact URL in the phone app and that it keeps streaming with its screen/power settings. Do not select any cloud relay or upload feature. A URL ending in `/video` is only an example; the actual path depends on the app. Some Wi-Fi/hotspot networks isolate clients.
2. In **Sites & Cameras**, add **Local network camera (HTTP/MJPEG)** and enter the stream URL, e.g. `http://192.168.1.20:8080/video`. Use a numeric private LAN IP and no embedded username/password. HTTP only; no HTTPS, hostnames or redirects. RTSP is not supported by this worker. Transport is unencrypted, so use a trusted local network and never expose the backend/stream to the internet.
3. Start this camera in **Live Monitoring → Multiple cameras**. In Hazard Zones choose the same site/camera; its boundary preview uses its latest analysed background frame, so keep the worker running while drawing. Save the boundary and confirm the green outline on the right camera.
4. Both camera cards can be started independently. Monitor the status, last analysed time, detections and warnings for each camera. Violation events appear in Alert Center and Violations. A status of connecting/offline/stalled/error means it is not currently confirmed as monitoring. No detections do not prove compliance.

A physical webcam, an actual phone MJPEG application and the Raspberry Pi have not been verified in automated tests. Measure the inference rate, CPU load and alert delays with the intended hardware and sample footage; multiple streams can be slow. The Pi inference split remains optional and still needs the previously interrupted dependency installation. The backend defaults to local-only reports and the AI checkbox is off. Do not set `OCTAVISION_LOCAL_ONLY=0` if data must stay local. No live monitoring or unsaved event queue survives laptop/backend shutdown.
