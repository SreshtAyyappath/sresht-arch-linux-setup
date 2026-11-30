#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C

exec 9>"$XDG_RUNTIME_DIR/hypr-desktop-controls.lock"
flock 9

case "${1:-}" in
    volume-up|volume-down|mute|mic-mute)
        sink=@DEFAULT_AUDIO_SINK@
        label=Volume
        icon=audio-volume-high-symbolic
        case "$1" in
            volume-up) wpctl set-volume -l 1 "$sink" 5%+ ;;
            volume-down) wpctl set-volume "$sink" 5%- ;;
            mute) wpctl set-mute "$sink" toggle ;;
            mic-mute)
                sink=@DEFAULT_AUDIO_SOURCE@
                label=Microphone
                icon=audio-input-microphone-symbolic
                wpctl set-mute "$sink" toggle
                ;;
        esac
        level=$(wpctl get-volume "$sink")
        percent=$(awk '{printf "%.0f", $2 * 100}' <<< "$level")
        if [[ $level == *'[MUTED]'* ]]; then
            percent=0
            message="$label muted"
        else
            message="$label · $percent%"
        fi
        ;;
    brightness-up|brightness-down)
        step=5%+
        [[ $1 != brightness-down ]] || step=5%-
        level=$(brightnessctl -c backlight -m -e4 -n2 set "$step")
        IFS=, read -r _ _ _ percent _ <<< "$level"
        percent=${percent%%%}
        icon=display-brightness-symbolic
        message="Brightness · $percent%"
        ;;
    *) exit 2 ;;
esac

notify-send -a 'Desktop controls' -i "$icon" -t 1400 \
    -h string:x-dunst-stack-tag:desktop-controls -h "int:value:$percent" -- "$message"
