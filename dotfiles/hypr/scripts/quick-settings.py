#!/usr/bin/env python3
import os
import re
import subprocess
import sys
from pathlib import Path

THEME = Path(__file__).resolve().parents[1] / "quick-settings.rasi"
ENV = dict(os.environ, LC_ALL="C.UTF-8")


def run(*args, timeout=8):
    return subprocess.run(args, capture_output=True, text=True, env=ENV, timeout=timeout)


def choose(title, rows):
    result = subprocess.run(
        ["rofi", "-theme", str(THEME), "-dmenu", "-p", title, "-format", "i", "-no-custom"],
        input="\n".join(label for label, _ in rows), text=True, stdout=subprocess.PIPE,
    )
    if result.returncode == 0 and result.stdout.strip().isdigit():
        _, action = rows[int(result.stdout)]
        action()


def notify(title, message):
    subprocess.run(["notify-send", "--", title, message], check=False)


def change(title, *args):
    result = run(*args, timeout=20)
    if result.returncode:
        notify(title, result.stderr.strip() or result.stdout.strip() or "Could not apply the change.")


def display_name(name):
    return "".join(char if char.isprintable() else " " for char in name)


def connect_wifi(ssid, security):
    args = ("nmcli", "--wait", "12", "device", "wifi", "connect", ssid)
    try:
        result = run(*args, timeout=14)
    except subprocess.TimeoutExpired:
        notify("Wi-Fi", f"Connection to {display_name(ssid)} timed out.")
        return
    if result.returncode == 0:
        notify("Wi-Fi", f"Connected to {display_name(ssid)}")
    elif security:
        subprocess.Popen(["kitty", "--hold", "--title", "Connect to Wi-Fi",
                          "nmcli", "--ask", "--wait", "30", "device", "wifi", "connect", ssid])
    else:
        notify("Wi-Fi", result.stderr.strip() or "Connection failed.")


def wifi_rows():
    state = run("nmcli", "radio", "wifi")
    if state.returncode:
        return "Unavailable", []

    powered = state.stdout.strip() == "enabled"
    toggle = "off" if powered else "on"
    rows = [(f"   Turn Wi-Fi {toggle}", lambda: change("Wi-Fi", "nmcli", "radio", "wifi", toggle))]
    if powered:
        scan = run("nmcli", "-t", "-e", "yes", "-f", "IN-USE,SSID,SIGNAL,SECURITY",
                   "device", "wifi", "list", "--rescan", "no")
        networks = {}
        for line in scan.stdout.splitlines():
            parsed = []
            field = ""
            escaped = False
            for char in line:
                if escaped:
                    field += char
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == ":":
                    parsed.append(field)
                    field = ""
                else:
                    field += char
            parsed.append(field)
            if len(parsed) != 4:
                continue
            active, ssid, signal, security = parsed
            if not ssid or not signal.isdigit():
                continue
            candidate = (active == "*", int(signal), security)
            if ssid not in networks or candidate[:2] > networks[ssid][:2]:
                networks[ssid] = candidate
        for ssid, (active, signal, security) in sorted(networks.items(), key=lambda item: item[1][:2], reverse=True):
            name = display_name(ssid)
            label = f"{'✓' if active else ''}   {name}    ·    {signal}%{'  ·  Secured' if security else ''}"
            action = (lambda: None) if active else (lambda ssid=ssid, security=security: connect_wifi(ssid, security))
            rows.append((label, action))
        if not networks:
            rows.append(("󰑐   Scan for networks", lambda: change("Wi-Fi", "nmcli", "device", "wifi", "rescan")))
    rows.append(("󰒓   Network settings", lambda: subprocess.Popen(["nm-connection-editor"])))
    current = next((display_name(ssid) for ssid, (active, _, _) in networks.items() if active), None) if powered else None
    return (current or ("Not connected" if powered else "Off")), rows


def bluetooth_devices(status):
    result = run("bluetoothctl", "devices", status)
    devices = {}
    for line in result.stdout.splitlines():
        match = re.fullmatch(r"Device ([0-9A-Fa-f:]{17}) (.+)", line)
        if match:
            address, name = match.groups()
            devices[address] = display_name(name)
    return devices


def bluetooth_charge(address):
    try:
        result = run("bluetoothctl", "info", address, timeout=2)
    except subprocess.TimeoutExpired:
        return None
    match = re.search(r"Battery Percentage:\s+(?:0x[0-9a-fA-F]+\s+\()?([0-9]{1,3})\b", result.stdout)
    if match and int(match[1]) <= 100:
        return int(match[1])
    return None


def bluetooth_rows():
    state = run("bluetoothctl", "show")
    if state.returncode or "Powered:" not in state.stdout:
        return "Unavailable", []

    powered = "Powered: yes" in state.stdout
    toggle = "off" if powered else "on"
    rows = [(f"   Turn Bluetooth {toggle}",
             lambda: change("Bluetooth", "bluetoothctl", "power", toggle))]
    if powered:
        connected = bluetooth_devices("Connected")
        for address, name in connected.items():
            charge = bluetooth_charge(address)
            if charge is not None:
                connected[address] = f"{name} · {charge}%"
        devices = bluetooth_devices("Paired") | connected
        for address, name in sorted(devices.items(), key=lambda item: (item[0] not in connected, item[1].casefold())):
            verb = "disconnect" if address in connected else "connect"
            label = f"{'✓' if address in connected else ''}   {name}    ·    {verb.capitalize()}"
            rows.append((label, lambda address=address, verb=verb:
                         change("Bluetooth", "bluetoothctl", verb, address)))
        rows.append(("＋   Pair a device", lambda: subprocess.Popen(["/usr/bin/bluedevil-wizard"])))
    rows.append(("󰒓   Bluetooth settings",
                 lambda: subprocess.Popen(["/usr/bin/kcmshell6", "kcm_bluetooth"])))
    summary = ", ".join(connected.values()) or "On" if powered else "Off"
    return summary, rows


if __name__ == "__main__":
    try:
        title, get_rows = {"wifi": ("Wi-Fi", wifi_rows), "bluetooth": ("Bluetooth", bluetooth_rows)}[sys.argv[1]]
        status, rows = get_rows()
        if rows:
            choose(title, rows)
        else:
            notify(title, status)
    except subprocess.TimeoutExpired:
        notify("Quick settings", "The device did not respond in time.")
