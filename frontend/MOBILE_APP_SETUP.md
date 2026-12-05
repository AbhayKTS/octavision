# OctaVision mobile installation

OctaVision can be installed as a browser app (PWA) on Android and iPhone. It is not an APK, IPA or app-store distribution. It uses the existing backend and polls while open; it does not provide background push notifications. The service worker never caches API results or evidence. Camera monitoring, alerts and photos still depend on the running Pi backend, laptop storage and network. The install is a shortcut to the hosted dashboard, not a separate copy of the backend.

## Network and security

The current Pi API has no user authentication. Use this only on a trusted private LAN, restrict the dashboard/API and laptop storage ports to the intended devices, and do not expose them to the internet. The Vite server is for development/demo, not hardened production hosting. HTTPS protects the phone-to-dashboard connection. The dashboard proxy below reaches the Pi over local HTTP, so that network segment is not encrypted. The laptop and Pi IPs may change. iOS camera access, notification permissions and browser features depend on the browser and OS.

## Trusted HTTPS on the laptop

Android Chrome requires a secure context for PWA installation; browser camera permissions also require one. A private IP over plain HTTP is not a secure context. Use a locally trusted TLS certificate that covers the laptop IP, and install/trust its CA certificate on each phone. A self-signed certificate warning or bypass is not sufficient for reliable PWA installation. The following example uses `mkcert`, installed separately from its official instructions (https://github.com/FiloSottile/mkcert); no cloud endpoint is required. If certificates or phone trust are not already configured, complete that setup before installing the app.

1. On Windows, install mkcert, run `mkcert -install`, and create a local certificate for the laptop's current private IPv4. Save the resulting certificate/key outside the repository. For example from a private directory: `mkcert -cert-file octavision-cert.pem -key-file octavision-key.pem 172.20.10.5`. Use the actual laptop address from `ipconfig`. Keep the private key private.
2. Install and explicitly trust **only the mkcert root CA certificate** on each phone using its OS instructions. `mkcert -CAROOT` shows the folder; the certificate is `rootCA.pem`. **Never transfer `rootCA-key.pem` or the dashboard private key** to the phones. Devices will trust certificates issued by this CA, so only do this on devices you control.
3. Keep the Pi backend and laptop storage server running. From a new Windows PowerShell in the project frontend directory, start the local HTTPS dashboard, adjusting all paths and IPs:

```powershell
cd "G:\OctaVision V1\OctaVision\frontend"
$env:OCTAVISION_TLS_CERT = "C:\path\to\octavision-cert.pem"
$env:OCTAVISION_TLS_KEY = "C:\path\to\octavision-key.pem"
$env:OCTAVISION_PROXY_TARGET = "http://172.20.10.7:5000"
npm run dev -- --host 0.0.0.0
```

Allow TCP 5173 only from intended phones on the private network. Never expose this server to public networks. Open `https://LAPTOP_IP:5173/` on the phones; the certificate must cover this exact IP and be trusted. HTTPS automatically sends `/api` to the same origin, which proxies it to the Pi. Do not use an HTTPS frontend with a direct HTTP `VITE_API_BASE`: browsers block mixed content. On a new shell, re-enter the environment variables. IP changes require updating the proxy or regenerating the certificate and installing from the new address.

4. Android: open the dashboard in Chrome and use Install app from the top bar or browser menu. iPhone: open it in Safari, tap Share, then Add to Home Screen. The top-bar action provides guidance where the browser cannot show an install prompt. Verify the installed app can load the dashboard and a newly created alert and its evidence while services remain online.

The frontend currently has browser audio only; reliable alerts when the app is closed would require a separately designed notification system and user permission. Do not rely on the PWA as a safety alarm. If the backend is offline, existing UI should show that state rather than cached safety records.
