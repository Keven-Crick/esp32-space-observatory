#!/bin/sh
# build.sh [TARGET]: ESP-SDR at the pinned commit + the receive-only extension -> build/esp-sdr/build-c6/esp_sdr.bin. Needs an activated ESP-IDF (see README.md).
# TARGET: esp32c6 (default), esp32s3 (-> build-s3) or esp32. Set NO_RF_SWITCH=1 for fixed-antenna C6 boards (e.g. M5Stack Unit C6L -> build-c6-noswitch) or UART_CONSOLE=1 for UART0-only S3 boards (-> build-s3-uart). Makes TARGET-space-observatory-rx-only-merged.bin beside it: the one file for address 0x0. ESP_SDR_REPO may name a local clone. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only
set -eu
here=$(cd "$(dirname "$0")" && pwd); root=$here/..; t=${1:-esp32c6}
case $t in esp32c6|esp32s3|esp32) ;; *) echo "unknown target: $t (expected esp32c6, esp32s3, or esp32)" >&2; exit 2 ;; esac
d=$root/build/esp-sdr; b=build-$(echo "$t" | sed 's/^esp32\(.\)/\1/'); out="$t-space-observatory-rx-only-merged.bin"
command -v idf.py >/dev/null || { echo "activate ESP-IDF first: . <esp-idf>/export.sh"; exit 1; }
if [ ! -d "$d" ]; then
  mkdir -p "$root/build"; tmp=$(mktemp -d "$root/build/.esp-sdr.XXXXXX"); trap 'rm -rf "$tmp"' EXIT; trap 'exit 130' INT; trap 'exit 143' TERM
  git clone -q "${ESP_SDR_REPO:-https://github.com/ESPARGOS/esp-sdr}" "$tmp"; git -C "$tmp" checkout -q 3ab3b65b
  git -C "$tmp" submodule update -q --init; git -C "$tmp" apply "$here/esp-sdr-3ab3b65b.patch"; cp "$here/esp-sdr-3ab3b65b.patch" "$tmp/.applied"
  mv "$tmp" "$d"; trap - EXIT INT TERM
fi
cmp -s "$here/esp-sdr-3ab3b65b.patch" "$d/.applied" || { echo "build/esp-sdr was made with another version of the patch: delete that folder and run this again"; exit 1; }
cp "$here"/*.h "$d/main/common/"
rm -f "$d/main/common/fs_board_opts.h"
# NO_RF_SWITCH=1: for fixed-antenna esp32c6 boards (such as M5Stack Unit C6L, where GPIO3 is an IO-expander INT line),
# disable the XIAO GPIO3/GPIO14 RF-switch code so FS_SWITCH=0 and FSID reports has_rf_switch=0.
if [ "$t" = esp32c6 ] && [ "${NO_RF_SWITCH:-0}" = 1 ]; then
  printf '#define FS_NO_RF_SWITCH 1\n' > "$d/main/common/fs_board_opts.h"
  b="$b-noswitch"; out="$t-noswitch-space-observatory-rx-only-merged.bin"
fi
defaults="$d/sdkconfig.defaults.$t"
# UART_CONSOLE=1: for esp32s3, move the console from the native USB serial/JTAG
# unit to UART0 (firmware/sdkconfig.defaults.uart-console), for boards whose
# only link to the computer is a USB-to-UART bridge.
if [ "$t" = esp32s3 ] && [ "${UART_CONSOLE:-0}" = 1 ]; then
  defaults="$defaults;$here/sdkconfig.defaults.uart-console"
  b="$b-uart"; out="$t-uart-space-observatory-rx-only-merged.bin"
fi
idf.py -C "$d" -B "$d/$b" -DIDF_TARGET="$t" -DSDKCONFIG="$d/$b/sdkconfig" -DSDKCONFIG_DEFAULTS="$defaults" build
case $t in esp32c6|esp32s3) python3 "$root/scripts/firmware_tx_audit.py" "$d/$b/esp_sdr.elf"
  (cd "$d/$b" && python3 -m esptool --chip "$t" merge-bin -o "$out" @flash_args > /dev/null) && echo "one file for address 0x0: $b/$out";; esac
