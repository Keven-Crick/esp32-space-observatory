#!/bin/sh
# run_all.sh [ELF]: every offline check. Needs gcc, python3 with numpy; about one minute. ELF is c6_sdio_sdr/build/c6_sdio_sdr.elf; without it the check of the built image is left out.
# Touches no radio, no SDIO and no device. Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only
set -eu
here=$(cd "$(dirname "$0")" && pwd); root=$here/..; tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
export OMP_NUM_THREADS=1
inc="-I$root/protocol -I$root/c6_sdio_sdr/main -I$root/pi5_sdio_driver"
gcc -std=gnu17 -O2 -Wall -Wextra $inc -o "$tmp/sim" "$here/sim_core.c" -lm
gcc -std=gnu17 -O2 -Wall -Wextra -Wno-unused-function -fsanitize=address,undefined $inc -o "$tmp/link" "$here/link_test.c"
gcc -std=gnu17 -O2 -Wall -Wextra -fsanitize=address,undefined $inc -o "$tmp/c6_sdio_read" "$root/pi5_sdio_driver/c6_sdio_read.c"
echo "== firmware core against a model of the radio"; "$tmp/sim" "$tmp"
echo "== driver link layer against the firmware's transmit queue"; "$tmp/link"
echo "== reader and verifier, good and damaged streams"; python3 -B "$root/pi5_sdio_driver/c6_sdio_verify.py" selftest --reader "$tmp/c6_sdio_read" --frames "$tmp"
if [ $# -gt 0 ]; then echo "== hot code of the built image, interpreted"; python3 -B "$here/rv32_check.py" "$1"; fi
echo "ALL PASS on $(uname -m)"
