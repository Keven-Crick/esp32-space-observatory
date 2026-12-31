#!/bin/sh
# update.sh [--no-pull] [--dry-run]: the newest version of this folder, ready to run: git pull, pyserial in .venv if it is missing, the C decoders,
# and a restart if the observatory runs as a service (install-service.sh). --no-pull: without the download. --dry-run: only says what it would do.
# Only the restart needs sudo. The firmware of the board, .env and data/ stay as they are. macOS: CC=gcc-16 NATIVE=-mcpu=native scripts/update.sh
# Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only
set -eu
pull=1 dry=
for a; do case $a in
    --no-pull) pull= ;;
    --dry-run) dry=1 ;;
    *) echo "usage: scripts/update.sh [--no-pull] [--dry-run]" >&2; exit 2 ;;
esac; done
if [ "$(id -u)" = 0 ] && [ -n "${SUDO_USER:-}" ]; then echo "Please run this without sudo. It asks for your password when it needs it" >&2; exit 2; fi
run() { echo "+ $*"; [ -n "$dry" ] || "$@"; }
cd "$(dirname "$0")/.."; repo=$(pwd); python=$repo/.venv/bin/python3

if [ -n "$pull" ]; then
    run git pull --ff-only
    [ -n "$dry" ] || exec sh scripts/update.sh --no-pull    # the script that has just come does the rest
fi
if ! "$python" -c 'from serial import Serial' 2> /dev/null; then
    if [ -L "$python" ] && [ ! -e "$python" ]; then run rm -f .venv/bin/python .venv/bin/python3; fi      # links to a Python that is gone, for example after an upgrade
    run python3 -m venv .venv; run "$python" -m pip install pyserial
fi
run make -C decoders

if command -v systemctl > /dev/null && systemctl cat space-observatory > /dev/null 2>&1; then
    # { path=/usr/bin/python3 ; argv[]=/usr/bin/python3 -u FOLDER/observatory/server.py --host 0.0.0.0 ; ...      or a script of your own: that is only started again
    start=$(systemctl show -p ExecStart --value space-observatory); python=${start#*path=}; python=${python%% ;*} wrong=
    case $start in *observatory/server.py*)
        case $start in *" $repo/observatory/server.py"* | *"\"$repo/observatory/server.py\""* | *" observatory/server.py"* | *"\"observatory/server.py\""*) ;; *) wrong="another folder" ;; esac
        case $python in */python*) "$python" -c 'from serial import Serial' 2> /dev/null || wrong="a Python without pyserial" ;; esac
        if [ -n "$wrong" ]; then
            options=${start#*observatory/server.py}; options=${options#\"}; options=${options%% ;*}
            echo "The new version is ready, but the service starts $wrong. Type this once, it writes the service anew:"
            echo "  scripts/install-service.sh$options"; exit 1
        fi ;;
    esac
    run sudo systemctl restart space-observatory; echo "The service starts again with this version. Reload any open browser tab. What it says: journalctl -u space-observatory -f"
else
    echo "Ready. Stop the observatory if it is running, start it again, and reload any open browser tab:"; echo "  cd \"$repo\" && .venv/bin/python3 observatory/server.py"
    echo "To keep it running day and night: scripts/install-service.sh"
fi
