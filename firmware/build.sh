#!/bin/sh
# build.sh [TARGET]: ESP-SDR at the pinned commit + the receive-only extension -> build/esp-sdr/build-c6/esp_sdr.bin. Needs an activated ESP-IDF (see README.md).
# TARGET: esp32c6 (default) or esp32. ESP_SDR_REPO may name a local clone. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only
set -eu
here=$(cd "$(dirname "$0")" && pwd); root=$here/..; t=${1:-esp32c6}; d=$root/build/esp-sdr; b=build-$(echo "$t" | sed 's/^esp32c/c/')
command -v idf.py >/dev/null || { echo "activate ESP-IDF first: . <esp-idf>/export.sh"; exit 1; }
if [ ! -d "$d" ]; then
  mkdir -p "$root/build"; tmp=$(mktemp -d "$root/build/esp-sdr.XXXXXX"); trap 'rm -rf "$tmp"' EXIT
  git clone -q "${ESP_SDR_REPO:-https://github.com/ESPARGOS/esp-sdr}" "$tmp"; git -C "$tmp" checkout -q 3ab3b65b
  git -C "$tmp" submodule update -q --init; git -C "$tmp" apply "$here/esp-sdr-3ab3b65b.patch"
  mv "$tmp" "$d"; trap - EXIT
fi
cp "$here"/*.h "$d/main/common/"
idf.py -C "$d" -B "$d/$b" -DIDF_TARGET="$t" -DSDKCONFIG="$d/$b/sdkconfig" -DSDKCONFIG_DEFAULTS="$d/sdkconfig.defaults.$t" build
case $t in esp32c6) python3 "$root/scripts/firmware_tx_audit.py" "$d/$b/esp_sdr.elf";; esac
