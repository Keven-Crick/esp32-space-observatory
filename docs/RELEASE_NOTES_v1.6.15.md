# v1.6.15: Ceiling projection option for `/tv` sky view

**No firmware update is needed.** Both verified receive-only firmware images are unchanged from v1.6.4 and are attached here with `FIRMWARE-SHA256SUMS.txt`.

Thanks to `@kedlinco` for the bedroom ceiling projection idea!

## What changed
- **Ceiling projection mode for `/tv` (`observatory/static/tv.html`, `observatory/static/tv.js`, `docs/TV_STREAMING.md`):** open `/tv?view=sky&ceiling=1` (or `/tv?ceiling=1`, or press `C` on any `/tv` view) for a pure-black ceiling sky projection. Mirrors east to the left (point the top of the projected picture north so satellites cross your ceiling in the same direction as the real sky overhead) and hides the header, tabs, KPI counters, side lists, legend and footer while keeping the 4-pixel / 3-minute OLED burn-in shift active. All main `/` and `/kiosk` files remain untouched.

## Tested scope
- Verified on Linux `x86_64` with `SHA256SUMS`, `scripts/privacy_audit.py`, transmit audit, `tests/test_network.py`, and headless Chrome (`1920x1080` and `1280x720`, SwiftShader) checking mirrored `E`/`W` sky geometry, hidden chrome, `C` key toggling, and zero console errors. Not tested on a physical ceiling projector.

## How to update
```bash
./scripts/update.sh
```
