# v1.6.21: Non-ANSI Windows path fix for C decoders and clean Windows 11 verification

**No firmware update is needed.** Both verified receive-only firmware images are unchanged from v1.6.4 and are attached here with `FIRMWARE-SHA256SUMS.txt`.

## What changed
- **Fix C decoders failing on non-ANSI parent folders on Windows (`observatory/receiver.py`, `tests/test_multiband_win_compat.py`):** `receiver.tool()` now starts each compiled C decoder (`c6_live_det`, `c6_band_det`, `nr_sync`, `tower_sib1`) with `cwd` set to the recording's directory and passes only the bare filename (`sat.bin`, `scan.bin`, `look.bin`). Because the C decoders use narrow `fopen()`, running in the recording directory lets non-ANSI paths (such as Japanese folder names on an English Windows installation) open cleanly.
- **Clean Windows 11 (x64) verification & guide updates (`README.md`, `docs/FIRST_STATION.md`, `docs/WINDOWS.md`):**
  - Updated Windows verification status after a clean Windows 11 (x64, build 26300) check on 30 December 2026: all five MSYS2 (`UCRT64` and `MINGW64`, GCC 16.2.0) decoder builds compiled with zero warnings and matched Linux sample outputs, demo mode served `/` and `/tv` cleanly in Edge with clean `Ctrl+C` exit, and real NTFS credential checks (`member_sender.py` and `drive_test.open_private()` on Python 3.11.9 and 3.14.11) passed including refusal of real NTFS junctions and symlinks and other-user ACL isolation. Live reception with a physical board on Windows remains verified by `@Qpsk1234` only.
  - Added guidance in `docs/WINDOWS.md` to run sharing from a normal (non-Administrator) PowerShell (with `icacls` recovery if an earlier Administrator run on Python 3.14+ changed folder ownership) and noted Windows 11 Smart App Control behavior for unsigned local `.exe` builds.

## Tested scope
- Verified on Linux `x86_64` with `SHA256SUMS`, `scripts/privacy_audit.py`, transmit audit (`0` hits), `tests/test_multiband_win_compat.py` (including real `c6_band_det` inside a Unicode folder), `tests/test_drive_test.py`, and `tests/test_attribution_cal.py`, plus the clean Windows 11 (x64) verification run on `e107f60`.

## How to update
```bash
./scripts/update.sh
```
On Windows, see [Updating on Windows](WINDOWS.md#4-updating-on-windows).
