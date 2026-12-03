# Gemini report insights

Reports are local and rule-based by default. The optional Gemini checkbox sends **aggregate event counts, dates, previous-period event count, evidence-reference totals and anonymized zone-issue counts** to Google's Gemini API. It does not send camera/site/zone names, individual events, images or footage. Aggregates can still be sensitive; Google's processing, retention and use depend on the account and API terms. Consult the applicable Gemini terms and [pricing](https://ai.google.dev/gemini-api/docs/pricing) before enabling it. Generated suggestions need human review.

The code never embeds the API key. In the laptop PowerShell backend terminal, stop the existing backend with Ctrl+C, activate the project Python environment as usual, and set:

```powershell
cd "G:\OctaVision V1\OctaVision\backend"
$env:GEMINI_API_KEY = "PASTE_YOUR_GEMINI_API_KEY_HERE"
$env:OCTAVISION_LOCAL_ONLY = "0"
python app.py
```

Then select **Include Gemini insights** in Reports and generate the report. This is an explicit network request. `OCTAVISION_LOCAL_ONLY` defaults to enabled; use `1` or omit it to block cloud insights. Variables set this way last only for the current terminal. Do not commit API keys to Git or place them in frontend code. The default model is `gemini-2.5-flash`; if unavailable for your account, set `OCTAVISION_GEMINI_MODEL` to an accessible GenerateContent model name. A request can fail due to key permissions, quota, model availability, or network. If Gemini is unavailable, the local report remains available and the UI shows an error.

The report counts saved model/adapter events rather than unique people, excludes simulated/API-test events, uses UTC calendar days, checks current zones rather than historical coverage, and does not calculate compliance or accuracy. Evidence totals reflect database references, not a file-existence check. Previous periods are not adjusted for camera monitoring time. Historical uptime, person-based deduplication, human review and corrective-action tracking are not yet available.
