#!/bin/sh
# install-service.sh [options]: the observatory day and night, as the systemd service space-observatory. It starts with the computer, and again if it ends.
#   --host ADDRESS  --port N  --region NAME  --share-listentospace-public  --share-coarse-grid GRID  --share-reception-history
#   --share-gnss-satellites  --share-siriusxm  --preview-listentospace-public  --allow-listentospace    all of these as for observatory/server.py; .env counts, too
#   --user NAME    who runs it; you, if left out          --venv FOLDER  a virtual environment other than .venv
#   --print        only shows the file of the service     --dry-run      shows the file and every command, and runs none
# To change an option, run it again. Needs Linux with systemd. Only the last steps, writing the file and starting it, need sudo.
# Copyright (C) 2026 Keven Crick. SPDX-License-Identifier: GPL-3.0-only
set -eu
stop() { echo "$*" >&2; exit 2; }
nl='
'
cr=$(printf '\r')
no_ctl() { case $1 in *"$nl"* | *"$cr"*) stop "line breaks are not allowed in $2" ;; esac; }
percent() { printf '%s\n' "$1" | sed 's/%/%%/g'; }                               # systemd puts something else in the place of a single %
quote() {                                                                       # escape \, ", % and quote for systemd ExecStart=
    q=$(printf '%s\n' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' -e 's/%/%%/g')
    case $1 in *[[:space:]]* | *\"* | *\'* | *\\*) printf '"%s"' "$q" ;; *) printf '%s' "$q" ;; esac
}
repo=$(cd "$(dirname "$0")/.." && pwd); venv=$repo/.venv user=$(id -un) options= only= dry=
no_ctl "$repo" "repository path"
while [ $# -gt 0 ]; do
    case $1 in
    --host | --port | --region | --share-coarse-grid) val=${2:?needs a value}; no_ctl "$val" "$1"; options="$options $1 $(quote "$val")"; shift ;;
    --share-listentospace-public | --share-reception-history | --share-gnss-satellites | --share-siriusxm | --preview-listentospace-public | --allow-listentospace) options="$options $1" ;;
    --user) user=${2:?needs a name}; no_ctl "$user" "$1"; shift ;;
    --venv) val=${2:?needs a folder}; no_ctl "$val" "$1"; case $val in /*) venv=$val ;; *) venv=$(pwd)/$val ;; esac; shift ;;
    --print) only=1 ;;
    --dry-run) dry=1 ;;
    *) sed -n '2,7s/^# //p' "$0" >&2; stop "not known: $1" ;;
    esac
    shift
done
case $user in "" | *[!A-Za-z0-9_.-]* | [!A-Za-z_]*) stop "not a valid user name: $user" ;; esac
unit() {
    cat << EOF
# Written by scripts/install-service.sh, which writes it anew each time. For changes of your own: sudo systemctl edit space-observatory
[Unit]
Description=ESP32 Space Observatory
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$user
SupplementaryGroups=dialout
WorkingDirectory=$(percent "$repo")
ExecStart=$(quote "$venv/bin/python3") -u $(quote "$repo/observatory/server.py")$options
Restart=always
RestartSec=5
# Only the program itself is told to stop. It waits for the decoder that still works on the last look; otherwise that one is ended, too, and the look is lost
KillMode=mixed

[Install]
WantedBy=multi-user.target
EOF
}
if [ -n "$only" ]; then unit; exit; fi
run() { echo "+ $*"; [ -n "$dry" ] || "$@"; }

if [ -z "$dry" ]; then
    command -v systemctl > /dev/null || stop "This needs Linux with systemd"
    if [ "$(id -u)" = 0 ] && [ -n "${SUDO_USER:-}" ]; then stop "Please run this without sudo. It asks for your password when it needs it"; fi
    if ! systemctl is-active -q space-observatory; then
        p=$(ps -eo pid=,args= | sed -n 's|^ *\([0-9][0-9]*\) .*python[^ ]* .*observatory/server[.]py.*|\1|p')
        [ -z "$p" ] || stop "The observatory is running already, started by hand. It holds the board and the page, so stop it first:  kill" $p
    fi
fi
cd "$repo"
python=$venv/bin/python3
if ! "$python" -c 'from serial import Serial' 2> /dev/null; then
    if [ -L "$python" ] && [ ! -e "$python" ]; then run rm -f "$venv/bin/python" "$python"; fi      # links to a Python that is gone, for example after an upgrade
    run python3 -m venv "$venv"; run "$python" -m pip install pyserial
fi
run make -C decoders
file=/etc/systemd/system/space-observatory.service
if [ -n "$dry" ]; then
    echo "+ sudo install -m 644 /dev/stdin $file"
    unit
else
    tmpu=$(mktemp); trap 'rm -f "$tmpu"' EXIT; trap 'exit 130' INT; trap 'exit 143' TERM
    unit > "$tmpu"
    run sudo install -m 644 "$tmpu" "$file.tmp.$$"
    run sudo mv -f "$file.tmp.$$" "$file"
    rm -f "$tmpu"; trap - EXIT INT TERM
fi
run sudo systemctl daemon-reload
run sudo systemctl enable space-observatory
start=$(date "+%F %T"); run sudo systemctl restart space-observatory      # "enable --now" would leave one that runs already on its old options
cat << EOF

From now on:
  sudo systemctl status space-observatory       # how is it?
  sudo systemctl restart space-observatory
  sudo systemctl stop space-observatory
  sudo systemctl start space-observatory
  journalctl -u space-observatory -f            # what it says, live. Ctrl+C ends only the view
  scripts/update.sh                             # the newest version, with a restart

EOF
if [ -n "$dry" ]; then exit; fi
echo "What it has said so far:"; sleep 3; sudo journalctl --no-pager -o cat -u space-observatory --since "$start"      # "status" would leave out what a program said that ended at once
systemctl is-active -q space-observatory || stop "The service does not run, for the reason above. It tries again every 5 seconds"
