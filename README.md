# Free Channels combined guide

One TV guide for the Free Channels playlist, rebuilt every night by GitHub.

- `channels.json` – which guide IDs come from which source (Claude regenerates this when channels change)
- `build_epg.py` – the builder (no need to touch it)
- `.github/workflows/build.yml` – the nightly schedule

Guide link for TiviMate: `[https://raw.githubusercontent.com/<your-username>/free-epg/guide/guide.xml.gz](https://raw.githubusercontent.com/%3Cyour-username%3E/free-epg/guide/guide.xml.gz)`

Each build writes `build_report.txt` next to the guide, showing how many channels each source gave.
