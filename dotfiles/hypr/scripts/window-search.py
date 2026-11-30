#!/usr/bin/env python3
import json
import re
import subprocess
from pathlib import Path

THEME = Path(__file__).resolve().parents[1] / "rofi.rasi"


def notify(message):
    subprocess.run(["notify-send", "Window search", message], check=False)


def visible_label(value):
    return " ".join("".join(char if char.isprintable() else " " for char in value).split())


def main():
    clients = subprocess.run(["hyprctl", "-j", "clients"], capture_output=True, text=True)
    if clients.returncode:
        notify("Could not read the open windows.")
        return
    windows = [
        window for window in json.loads(clients.stdout)
        if window.get("mapped", True) and re.fullmatch(r"0x[0-9a-fA-F]+", window.get("address", ""))
    ]
    if not windows:
        notify("No open windows.")
        return

    def focus_order(window):
        rank = window.get("focusHistoryID", -1)
        return rank if rank > 0 else float("inf")

    windows.sort(key=focus_order)
    rows = []
    for window in windows:
        app = visible_label(window.get("class") or window.get("initialClass") or "Window")
        title = visible_label(window.get("title") or "")
        workspace = visible_label(window.get("workspace", {}).get("name", ""))
        if workspace == "special:magic":
            workspace = "Scratchpad"
        name = f"{app} · {title}" if title and title.casefold() != app.casefold() else app
        rows.append(f"[{workspace or '?'}]  {name}")

    selection = subprocess.run(
        ["rofi", "-theme", str(THEME), "-dmenu", "-p", "Windows", "-i", "-format", "i", "-no-custom"],
        input="\n".join(rows), text=True, stdout=subprocess.PIPE,
    )
    index = selection.stdout.strip()
    if selection.returncode or not index.isdigit() or int(index) >= len(windows):
        return
    address = windows[int(index)]["address"]
    result = subprocess.run(
        ["hyprctl", "dispatch", f'hl.dsp.focus({{ window = "address:{address}" }})'],
        capture_output=True, text=True,
    )
    if result.returncode:
        notify("Could not focus that window. It may have closed.")


if __name__ == "__main__":
    main()
