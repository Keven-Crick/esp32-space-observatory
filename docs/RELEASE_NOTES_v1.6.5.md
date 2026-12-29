# v1.6.5: Brazilian carrier names, live-page network labels, and Brazil region guide

**No firmware update is needed.** Both verified receive-only firmware images are unchanged from v1.6.4 and are attached here with `FIRMWARE-SHA256SUMS.txt` so every release stays self-contained.

## What changed
- **Brazil mobile network names (`724-*`):** added ITU/Anatel terrestrial operator codes for TIM (`724-02`, `724-03`, `724-04`), Claro (`724-05`, `724-12`, `724-38`, `724-39`), Vivo (`724-06`, `724-10`, `724-11`, `724-23`), Algar (`724-32`, `724-33`, `724-34`) and Ligue (`724-21`) in both `observatory/survey.py` and the standalone C library `lib/esp32_cell_reader.c`.
- **Network names on the live page:** the `Network` column on the live page now displays known terrestrial carrier names for Brazil, Argentina, the US, the UK, Japan and Australia (for example `724-05 Claro`) instead of showing Australian codes only, with zero layout changes to the page.
- **Brazil region guidance:** documented in `README.md` and `docs/REGIONS.md` that Brazil's LTE bands in reach of the board (Bands 3, 1 and 7) match `--region EU`, so stations in Brazil do not miss Band 3 by leaving the default `US` setting.

## How to update
```bash
./scripts/update.sh
```
