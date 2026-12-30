# v1.6.13: Honor kiosk band and decode visibility switches on `/tv`

**No firmware update is needed.** Both verified receive-only firmware images are unchanged from v1.6.4 and are attached here with `FIRMWARE-SHA256SUMS.txt`.

## What changed
- **Honor `show_bands` and `show_decodes` independently across all `/tv` views (`observatory/static/tv.html`, `observatory/static/tv.js`):** fixed a bug in `v1.6.12` where `/tv` forced panels visible outside `Wall` and rendered recent decodes in `Wall` when both switches were disabled. Disabling `show_bands` now hides the spectrum and waterfall in `Wall`, replaces the `Spectrum` plots with a clear hidden-by-settings notice, and hides the `Bands swept` KPI card in `Decodes`; disabling `show_decodes` hides and clears `Recent Decodes` in both `Wall` (showing `Overhead Now` cleanly in its place, matching `/kiosk`) and `Decodes` (expanding `Overhead Now` across the full width). All main `/` and `/kiosk` files remain untouched.

## Tested scope
- Verified on Linux `x86_64` with full `scripts/test_repo.sh` and headless Chrome (`1920x1080`, SwiftShader) checking all four `(show_bands, show_decodes)` combinations across all four `/tv` views (`wall`, `sky`, `spectrum`, `decodes`).

## How to update
```bash
./scripts/update.sh
```
