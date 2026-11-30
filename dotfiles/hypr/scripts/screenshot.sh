#!/usr/bin/env bash
set -euo pipefail

case "${1:-}" in
    preview|screen-preview)
        temp_dir=$(mktemp -d)
        trap 'rm -rf -- "$temp_dir"' EXIT
        if [[ $1 == preview ]]; then
            geometry=$(slurp -b '#080d1488' -c '#74d6f6' -w 2) || exit 0
            grim -g "$geometry" "$temp_dir/capture.png"
        else
            grim "$temp_dir/capture.png"
        fi
        python "$HOME/.config/hypr/scripts/screenshot-preview.py" "$temp_dir/capture.png"
        ;;
    area)
        geometry=$(slurp) || exit 0
        grim -g "$geometry" - | wl-copy --type image/png
        notify-send "Screenshot copied"
        ;;
    full)
        pictures=$(xdg-user-dir PICTURES)
        folder="$pictures/Screenshots"
        mkdir -p -- "$folder"
        file=$(mktemp --suffix=.png "$folder/$(date +%F_%H-%M-%S)-XXXXXX")
        if ! grim "$file"; then
            rm -f -- "$file"
            exit 1
        fi
        notify-send "Screenshot saved" "$file"
        ;;
esac
