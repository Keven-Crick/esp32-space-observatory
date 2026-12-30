# v1.6.10: Auto-reload open browser tabs after server updates

**No firmware update is needed.** Both verified receive-only firmware images are unchanged from v1.6.4 and are attached here with `FIRMWARE-SHA256SUMS.txt`.

## What changed
- **Automatic browser refresh after updates (`observatory/server.py`, `observatory/static/app.js`):** `/api/state` now includes a short hash (`ui_rev`) of `app.js`, and an open observatory page reloads itself automatically once the restarted server serves a newer `app.js`. Previously, an open tab kept polling `/api/state` every 3 seconds with the old JavaScript still in memory until manually refreshed (hiding newly added carrier names and banner fixes).
- **Clearer `scripts/update.sh` reminder:** notes to reload any open browser tab after restarting.

## How to update
```bash
./scripts/update.sh
```
