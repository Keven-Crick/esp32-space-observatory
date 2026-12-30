# Running on Windows (PowerShell)

**Contributed and tested on a real Windows PC by [@Qpsk1234](https://github.com/qpsk1234) (`qpsk1234` on GitHub).**

**Verification status (honest scope):** Checked on a clean Windows 11 (x64, build 26300) on 30 December 2026: all five decoder build commands with MSYS2 (`UCRT64` and `MINGW64`, GCC 16.2.0, zero warnings, bit-exact sample results matching Linux), demo mode (`/` and `/tv` in Edge, clean `Ctrl+C` exit), and NTFS credential checks (`member_sender.py` and `drive_test.open_private()` on Python 3.11.9 and 3.14.11: create, read, rotate, renew, refusal of real NTFS junctions and symlinks including dangling ones, and other-user ACL isolation). Live reception with a physical board on Windows has only been tried by `@Qpsk1234` (with an M5Stack Unit C6L in Japan). Not tested yet: Windows 10, ARM64 Windows, Python from the Microsoft Store, and Smart App Control enabled.

Everything here stays receive only, just like Linux and macOS.

## What changes on Windows
- `observatory/receiver.py` and `scripts/drive_test.py` launch and check the C decoders with the `.exe` suffix on `win32` (`c6_live_det.exe`, `c6_band_det.exe`, `nr_sync.exe`, `tower_sib1.exe`).
- `decoders/nr/nrmib.py` loads `decoders/nr/polar_scl.dll` instead of `polar_scl.so`.
- `decoders/win_compat.h` supplies the C11 `CMPLXF` macro that MinGW-w64 lacks (force-included with `-include win_compat.h` when compiling the decoders).
- `observatory/member_sender.py` guards POSIX-only APIs (`os.getuid`, `O_NOFOLLOW`, `O_NONBLOCK`, `O_DIRECTORY`, `os.fchmod`, `os.pwrite`), writes station credentials in binary mode (`O_BINARY` + LF only so Windows CRLF translation cannot corrupt them), and explicitly refuses symlinks, NTFS directory junctions, and Windows reparse points (`FILE_ATTRIBUTE_REPARSE_POINT`).
- Prebuilt `.exe` and `.dll` binaries are not committed to this repository. Build them locally (or cross-compile from Linux/WSL) with MinGW-w64.

## 1. Try demo mode first (no compiler, no board)
Open PowerShell in the repository folder with Python 3.11 or newer installed (from python.org or the Microsoft Store):

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
# If script execution is blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
python -m pip install -r requirements.txt
python observatory\server.py --demo
```

Open http://127.0.0.1:8080/ in your browser. Demo mode needs no compiled decoders and no hardware.

## 2. Build the decoders with MinGW-w64
You need a 64-bit MinGW-w64 GCC toolchain (for example MSYS2 UCRT64/MinGW64 on Windows, or `x86_64-w64-mingw32-gcc` when cross-compiling from Linux or WSL).

Static linking (`-static -static-libgcc`) keeps runtime dependencies to Windows system libraries (`KERNEL32` / `msvcrt` / UCRT) so `ctypes.CDLL` can load `polar_scl.dll` without extra DLLs on `PATH`:

```bash
# Run inside decoders/ (use gcc in MSYS2 MinGW64, or x86_64-w64-mingw32-gcc on Linux/WSL)
CC=x86_64-w64-mingw32-gcc
FLAGS="-O3 -std=gnu11 -ffast-math -Wall -Wno-misleading-indentation -Wno-missing-braces -include win_compat.h -static -static-libgcc"

$CC $FLAGS -o c6_live_det.exe c6_live_det.c ltedec.c -lm
$CC $FLAGS -o c6_band_det.exe c6_band_det.c ltedec.c -lm
$CC $FLAGS -o tower_sib1.exe tower_sib1.c ltedec.c -lm
$CC $FLAGS -o nr_sync.exe nr_sync.c -lm
$CC -O3 -std=gnu11 -Wall -Wno-misleading-indentation -Wno-missing-braces -shared -static-libgcc -o nr/polar_scl.dll nr/polar_scl.c -lm
```

Unsigned `.exe` binaries built locally may trigger Windows SmartScreen or Defender prompts on first run, and Windows 11 Smart App Control (enabled by default on many new PCs) can block locally compiled unsigned executables.

## 3. Configure and run with a board
1. Copy `.env.example` to `.env` (keep `.env` private, never publish it):
   ```powershell
   Copy-Item .env.example .env
   ```
2. Find the board's COM port in Device Manager (for example `COM5`) and set it in `.env`:
   ```ini
   SERIAL_PORT=COM5
   LAT=0.0
   LON=0.0
   REGION=US
   SAT_FREQ_MHZ=1992.5
   ANTENNA=1
   ```
   - For a fixed-antenna board such as the M5Stack Unit C6L, read [docs/UNIT_C6L.md](UNIT_C6L.md) first and set `ANTENNA=0`.
   - For Japan multi-carrier rotation, set `REGION=APAC` and `SAT_FREQS_MHZ=2112.5,2132.5,2167.5` (see [docs/REGIONS.md](REGIONS.md#japan-kddi-and-starlink-21125-mhz)).
3. Check the board and start the observatory:
   ```powershell
   python scripts\check_board.py COM5
   python observatory\server.py
   ```
   Then open http://127.0.0.1:8080/. The page has no login and listens on `127.0.0.1` by default; only use `--host 0.0.0.0` on a trusted local network.

## 4. Updating on Windows
`scripts/update.sh` is a POSIX shell script for Linux and macOS. To update a Windows checkout:

1. Stop `observatory\server.py` (`Ctrl+C`).
2. Pull the latest commits in PowerShell:
   ```powershell
   git pull --ff-only
   ```
3. Rebuild the C decoders (`c6_live_det.exe`, `c6_band_det.exe`, `tower_sib1.exe`, `nr_sync.exe`, `nr/polar_scl.dll`) with the MinGW-w64 commands in step 2 whenever files under `decoders/` changed.
4. Start the observatory again (`python observatory\server.py`).

## Security and known Windows caveats
- **Public sharing credentials (`member_sender.py`):** Windows has no POSIX `0600`/`0700` mode bits or `os.getuid()`. Credentials live under `%USERPROFILE%\.config\listentospace\station`, where your Windows user-profile NTFS ACLs provide confidentiality. Because `O_NOFOLLOW` does not exist on Windows, `member_sender.py` explicitly refuses symlinks, NTFS directory junctions, and any reparse point (`FILE_ATTRIBUTE_REPARSE_POINT`) on both the credential directory (and its `.config` ancestors) and key files. Always start sharing from a **normal (non-Administrator) PowerShell**: on Python 3.14+, `mkdir(mode=0o700)` in an Administrator window assigns ownership to `Administrators`, so a later normal run gets `Access is denied` (nothing leaks; to recover, run `icacls "$env:USERPROFILE\.config\listentospace" /reset /T` in an Administrator PowerShell of the same user).
- **Non-ANSI folder names:** `observatory/receiver.py` starts each C decoder in the recording's folder with the bare filename so recordings inside non-ANSI paths (such as Japanese folder names on an English Windows) open cleanly; keep the recording filename itself ASCII (live mode always writes `sat.bin`, `scan.bin`, or `look.bin`).
- **Firmware building:** Option B (`firmware/build.sh`) is a POSIX shell script written for Linux/macOS/WSL with ESP-IDF. For prebuilt XIAO C6 or S3 images, Option A (`esptool` or browser WebSerial) works from Windows. Do **not** flash the prebuilt XIAO C6 image onto an M5Stack Unit C6L ([docs/UNIT_C6L.md](UNIT_C6L.md)).
- **Drive-test NMEA serial ports:** `scripts/drive_test.py` supports `.exe` decoders and skips `os.fchmod` on Windows, while `--no-gps`, `--gpsd`, and `--nmea <file>` work directly. Direct `--nmea COMx` serial detection still calls `os.stat(path)` and has not been adapted for Windows COM devices yet.

---

## 日本語クイックガイド (PowerShell, by @Qpsk1234)

Windows ネイティブ (PowerShell) でホスト側を動かす手順の要点です。

1. Python 3.11 以上をインストール (python.org 版または Microsoft Store 版)。
2. このフォルダで仮想環境を作成してデモ確認:
   ```powershell
   py -m venv .venv
   .venv\Scripts\Activate.ps1
   # 実行ポリシーで弾かれた場合: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
   python -m pip install -r requirements.txt
   python observatory\server.py --demo
   ```
   ブラウザで `http://127.0.0.1:8080/` を開きます。
3. 実機で動かす前に MinGW-w64 で `decoders/*.exe` と `decoders/nr/polar_scl.dll` をビルドします (上記の `gcc -include win_compat.h` コマンド参照。静的リンクで依存はシステム DLL のみ)。未署名 `.exe` が SmartScreen / Defender に止められた場合は内容を確認の上で実行してください。
4. `.env.example` を `.env` にコピーして編集 (`.env` は公開しないこと):
   ```ini
   REGION=APAC
   SAT_FREQS_MHZ=2112.5,2132.5,2167.5
   ANTENNA=0
   SERIAL_PORT=COMx
   ```
   `COMx` はデバイスマネージャーで確認し、`LAT` / `LON` は町レベルを設定します。Unit C6L の場合は書き込み前に必ず 16 MB フルバックアップを取り、[docs/UNIT_C6L.md](UNIT_C6L.md) に従って `NO_RF_SWITCH=1` でビルドしたファームウェアを使ってください。
5. 起動:
   ```powershell
   python observatory\server.py
   ```
   Web 画面にログインはなく、既定は `127.0.0.1` のみです。`--host 0.0.0.0` は信頼できる LAN 内だけで使ってください。
6. 更新方法 (`scripts/update.sh` は Linux/macOS 用): `server.py` を止めて `git pull --ff-only` を実行し、`decoders/` が更新されていれば手順 3 の MinGW-w64 ビルドをやり直してから再起動してください。
