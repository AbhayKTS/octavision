# Local reports and optional Gemini explanations

Local reports load from the laptop database without contacting Google. Selecting **Generate Gemini report** makes a separate request to Google with anonymous aggregate counts, dates, previous-period totals, evidence-reference totals and zone-issue counts. It does not send site, camera or zone names, individual events, photographs or footage. Aggregates may still be sensitive. Review the generated explanation: it is not a verified compliance or accuracy report.

For the Pi backend, keep the laptop storage service running. In the SSH terminal used to launch `pi_backend.py`, set the same storage URL and token as usual, then add:

```bash
export OCTAVISION_ALLOW_GEMINI=1
read -rsp 'Gemini API key: ' GEMINI_API_KEY; echo
export GEMINI_API_KEY
python pi_backend.py
```

The token entry is hidden. Do not paste keys in chat or put them in source control. This flag permits only the Gemini endpoint; it does not turn off the global local-only protection for other cloud integrations. A request is sent only when the Gemini button is pressed. To disable it, unset `OCTAVISION_ALLOW_GEMINI` and restart the backend. Keep the laptop database and snapshots as they are. If model access, key, quota or internet access is unavailable, the local report remains usable.

The default model is `gemini-2.5-flash`; set `OCTAVISION_GEMINI_MODEL` on the Pi if another supported model is required. Reports use UTC calendar periods, exclude simulated/test events, and describe recorded events rather than unique people. Zone checks reflect current configuration; evidence counts reflect references rather than verified files. Previous-period comparisons do not adjust for monitoring time.
