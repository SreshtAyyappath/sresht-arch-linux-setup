#!/usr/bin/env bash
set -euo pipefail

config="$(dirname -- "${BASH_SOURCE[0]}")/../headphones.local"
[[ -f "$config" ]] || exit 0
address=$(<"$config")
[[ $address =~ ^([[:xdigit:]]{2}:){5}[[:xdigit:]]{2}$ ]] || exit 1
sleep 5
exec bluetoothctl --timeout 12 connect "$address"
