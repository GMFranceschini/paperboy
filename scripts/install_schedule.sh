#!/bin/bash
# Install (or reinstall) the daily Paperboy fetch.
#
#   scripts/install_schedule.sh            run daily at 07:00
#   scripts/install_schedule.sh 6 30       run daily at 06:30
#   scripts/install_schedule.sh --remove   uninstall the job
#
# On macOS this is a launchd agent. It runs as you, only while you are logged
# in. If the Mac is asleep at the scheduled time, launchd runs the job once it
# wakes.
#
# On Linux it is a systemd user timer. It runs as you, only while you are
# logged in, unless you enable lingering: loginctl enable-linger "$USER".
# Persistent=true makes systemd run a job it missed while the machine was off.

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LABEL="com.paperboy.daily"
BACKFILL=3

# ------------------------------------------------------------ which scheduler
OS="$(uname -s)"
case "$OS" in
    Darwin)
        SCHEDULER=launchd
        ;;
    Linux)
        if ! command -v systemctl >/dev/null 2>&1; then
            cat >&2 <<'NOSYSTEMD'
This script needs systemd on Linux, and systemctl was not found.

Nothing was installed. Schedule the fetch with whatever your system uses, for
example a cron entry that runs it daily at 07:00:

    0 7 * * * cd /path/to/paperboy && bin/paperboy fetch --backfill 3 --log-file
NOSYSTEMD
            exit 1
        fi
        SCHEDULER=systemd
        ;;
    *)
        cat >&2 <<NOSCHEDULER
Paperboy can only install a schedule on macOS (launchd) and Linux (systemd).
This system reports itself as: $OS

Nothing was installed. Paperboy itself still works here — schedule this
command daily with whatever your system provides:

    cd $ROOT && bin/paperboy fetch --backfill $BACKFILL --log-file
NOSCHEDULER
        exit 1
        ;;
esac

# --------------------------------------------------------------------- remove
uninstall_launchd() {
    local plist="$HOME/Library/LaunchAgents/${LABEL}.plist"
    if [ -f "$plist" ]; then
        launchctl bootout "gui/$(id -u)/${LABEL}" 2>/dev/null || launchctl unload "$plist" 2>/dev/null || true
        rm -f "$plist"
        echo "Removed the daily schedule ($plist)."
    else
        echo "No schedule was installed."
    fi
}

uninstall_systemd() {
    local unit_dir="$HOME/.config/systemd/user"
    if [ -f "$unit_dir/paperboy-fetch.timer" ] || [ -f "$unit_dir/paperboy-fetch.service" ]; then
        systemctl --user disable --now paperboy-fetch.timer 2>/dev/null || true
        rm -f "$unit_dir/paperboy-fetch.timer" "$unit_dir/paperboy-fetch.service"
        systemctl --user daemon-reload
        echo "Removed the daily schedule ($unit_dir/paperboy-fetch.{service,timer})."
    else
        echo "No schedule was installed."
    fi
}

if [ "${1:-}" = "--remove" ] || [ "${1:-}" = "-r" ]; then
    "uninstall_${SCHEDULER}"
    exit 0
fi

# --------------------------------------------------------------------- checks
HOUR="${1:-7}"
MINUTE="${2:-0}"

if ! [[ "$HOUR" =~ ^[0-9]+$ ]] || [ "$HOUR" -gt 23 ]; then
    echo "Hour must be a whole number from 0 to 23. Got: $HOUR" >&2
    exit 1
fi
if ! [[ "$MINUTE" =~ ^[0-9]+$ ]] || [ "$MINUTE" -gt 59 ]; then
    echo "Minute must be a whole number from 0 to 59. Got: $MINUTE" >&2
    exit 1
fi
if [ ! -x "$ROOT/bin/paperboy" ]; then
    echo "Cannot find an executable at $ROOT/bin/paperboy" >&2
    exit 1
fi

# Strip any leading zero, so 08 is not read as octal, then pad for display.
HOUR=$((10#$HOUR))
MINUTE=$((10#$MINUTE))
HH="$(printf '%02d' "$HOUR")"
MM="$(printf '%02d' "$MINUTE")"

mkdir -p "$ROOT/data/logs"

# Fill a template, substituting literally.
#
# Neither sed nor bash replacement is safe here, because a checkout path can
# hold characters they read as syntax. Both sed's s|a|b| and, since bash 5.2,
# the replacement in ${var//pat/rep} treat an unquoted & as the text that
# matched, so /home/alice/R&D/paperboy rendered as /home/alice/R__ROOT__D.
# A | in the path also ended sed's command early.
#
# Prefix and suffix removal has no such rule, so build the string by hand.
replace_all() {
    local haystack="$1" token="$2" value="$3" out=""
    while [[ "$haystack" == *"$token"* ]]; do
        out+="${haystack%%"$token"*}$value"
        haystack="${haystack#*"$token"}"
    done
    printf '%s' "$out$haystack"
}

render() {
    local template="$1" root="$2" hour="$3" minute="$4" content
    content="$(cat "$template")"
    content="$(replace_all "$content" __ROOT__ "$root")"
    content="$(replace_all "$content" __HOUR__ "$hour")"
    content="$(replace_all "$content" __MINUTE__ "$minute")"
    content="$(replace_all "$content" __BACKFILL__ "$BACKFILL")"
    printf '%s\n' "$content"
}

# -------------------------------------------------------------------- install
install_launchd() {
    local plist="$HOME/Library/LaunchAgents/${LABEL}.plist"

    mkdir -p "$HOME/Library/LaunchAgents"

    # Replace an existing job rather than stacking a second one.
    launchctl bootout "gui/$(id -u)/${LABEL}" 2>/dev/null || true

    # The plist is XML, so & < > in the path must be escaped. & goes first.
    local xml_root="${ROOT//&/&amp;}"
    xml_root="${xml_root//</&lt;}"
    xml_root="${xml_root//>/&gt;}"

    render "$ROOT/scripts/com.paperboy.daily.plist.template" \
        "$xml_root" "$HOUR" "$MINUTE" > "$plist"

    launchctl bootstrap "gui/$(id -u)" "$plist"

    printf 'Paperboy will fetch every day at %s:%s.\n\n' "$HH" "$MM"
    echo "  Check it:    launchctl list | grep ${LABEL}"
    echo "  Run it now:  launchctl kickstart -p gui/$(id -u)/${LABEL}"
    echo "  Logs:        $ROOT/data/logs/"
    echo "  Remove it:   scripts/install_schedule.sh --remove"
}

install_systemd() {
    local unit_dir="$HOME/.config/systemd/user"

    mkdir -p "$unit_dir"

    # systemd expands % specifiers in unit values, so a literal % is written %%.
    local unit_root="${ROOT//%/%%}"

    render "$ROOT/scripts/paperboy-fetch.service.template" \
        "$unit_root" "" "" > "$unit_dir/paperboy-fetch.service"

    render "$ROOT/scripts/paperboy-fetch.timer.template" \
        "" "$HH" "$MM" > "$unit_dir/paperboy-fetch.timer"

    systemctl --user daemon-reload
    systemctl --user enable --now paperboy-fetch.timer

    printf 'Paperboy will fetch every day at %s:%s.\n\n' "$HH" "$MM"
    echo "  Check it:    systemctl --user list-timers paperboy-fetch.timer"
    echo "  Run it now:  systemctl --user start --no-block paperboy-fetch.service"
    echo "  Logs:        $ROOT/data/logs/, or journalctl --user -u paperboy-fetch.service"
    echo "  Remove it:   scripts/install_schedule.sh --remove"
    echo
    echo "The timer only runs while you are logged in. To run it when you are not:"
    echo "  loginctl enable-linger \"\$USER\""
}

"install_${SCHEDULER}"
