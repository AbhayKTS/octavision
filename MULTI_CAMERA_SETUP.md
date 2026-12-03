# Background monitoring with laptop and mobile cameras

The backend runs one in-memory capture/inference worker per camera. Workers continue after leaving the page or closing the dashboard, **only while the laptop backend process remains running**. Restarting the backend stops monitoring; start cameras again manually. Source-specific policies and zones are loaded for each inference. The existing 20-second camera/PPE cooldown is not person tracking, and simultaneous people can still be grouped or suppressed. Alerts and evidence are saved on the laptop by the existing service. If an alert is created without a saved image, the corresponding card displays an evidence warning until the worker is restarted.

## Laptop webcam

1. In **Sites & Cameras**, add a camera with type **Laptop / USB webcam**. The backend opens webcam index `0` by default; enter `1`, `2`, etc. for other physical USB cameras. Indices are assigned by the operating system and can change. The browser's camera list is not a reliable way to identify the backend index.
2. On **Live Monitoring → Multiple cameras**, choose the starting confidence and press **Start monitoring** on that camera. Stop the legacy browser webcam first; two applications usually cannot own one physical webcam at the same time.
3. In **Hazard Zones**, configure the correct camera and boundary. For webcam preview you may need to stop its background worker first to let the browser use the device, draw/save the boundary, stop preview and restart background monitoring.

## Mobile on local Wi-Fi

1. Connect phone and laptop to the same trusted private Wi-Fi. Use a phone camera application that **serves an HTTP MJPEG stream locally**. Confirm its exact URL in the phone app and that it keeps streaming with its screen/power settings. Do not select any cloud relay or upload feature. A URL ending in `/video` is only an example; the actual path depends on the app. Some Wi-Fi/hotspot networks isolate clients.
2. In **Sites & Cameras**, add **Local network camera (HTTP/MJPEG)** and enter the stream URL, e.g. `http://192.168.1.20:8080/video`. Use a numeric private LAN IP and no embedded username/password. HTTP only; no HTTPS, hostnames or redirects. RTSP is not supported by this worker. Transport is unencrypted, so use a trusted local network and never expose the backend/stream to the internet.
3. Start this camera in **Live Monitoring → Multiple cameras**. In Hazard Zones choose the same site/camera; its boundary preview uses its latest analysed background frame, so keep the worker running while drawing. Save the boundary and confirm the green outline on the right camera.
4. Both camera cards can be started independently. Monitor the status, last analysed time, detections and warnings for each camera. Violation events appear in Alert Center and Violations. A status of connecting/offline/stalled/error means it is not currently confirmed as monitoring. No detections do not prove compliance.

A physical webcam, an actual phone MJPEG application and the Raspberry Pi have not been verified in automated tests. Measure the inference rate, CPU load and alert delays with the intended hardware and sample footage; multiple streams can be slow. The Pi inference split remains optional and still needs the previously interrupted dependency installation. The backend defaults to local-only reports and the AI checkbox is off. Do not set `OCTAVISION_LOCAL_ONLY=0` if data must stay local. No live monitoring or unsaved event queue survives laptop/backend shutdown.
