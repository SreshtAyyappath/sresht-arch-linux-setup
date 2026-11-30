#!/usr/bin/env bash
set -euo pipefail

config="$HOME/.config/hypr/hyprpaper.conf"
instance="$XDG_RUNTIME_DIR/hypr/$HYPRLAND_INSTANCE_SIGNATURE"

# Let a new daemon load the config, or update the daemon already in this session.
if /usr/bin/flock -n -E 75 "$instance/wallpaper.lock" /usr/bin/hyprpaper -c "$config"; then
    exit 0
else
    status=$?
fi
if [[ $status != 75 ]]; then
    exit "$status"
fi

wallpaper=$(sed -nE 's/^[[:space:]]*path[[:space:]]*=[[:space:]]*//p' "$config")
[[ -f "$wallpaper" ]] || exit 1
/usr/bin/hyprctl hyprpaper wallpaper ",$wallpaper,cover"
