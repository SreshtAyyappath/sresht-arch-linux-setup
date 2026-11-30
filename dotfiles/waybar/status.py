#!/usr/bin/env python3
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def cpu_temperature():
    for sensor in sorted(Path("/sys/class/hwmon").glob("hwmon*")):
        try:
            if (sensor / "name").read_text().strip() in {"k10temp", "coretemp", "zenpower"}:
                return f" · {round(int((sensor / 'temp1_input').read_text()) / 1000)}°C"
        except (OSError, ValueError):
            continue
    return ""


def system_stats():
    load = os.getloadavg()[0]
    memory = {}
    for key, data in (line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines()):
        if key in {"MemTotal", "MemAvailable"}:
            memory[key] = int(data.split()[0]) / 1024**2
    used = memory["MemTotal"] - memory["MemAvailable"]
    disk = shutil.disk_usage(Path.home())
    return {
        "text": "󰒓",
        "tooltip": (
            "<b>Control Center</b> · Super+Shift+Space\n"
            f"CPU · Load {load:.2f}{cpu_temperature()}\n"
            f"RAM · {used:.1f} / {memory['MemTotal']:.1f} GiB\n"
            f"Disk · {disk.free / 1024**3:.0f} GiB free"
        ),
    }


def dnd_status():
    try:
        paused = subprocess.run(["dunstctl", "is-paused"], capture_output=True,
                                text=True, timeout=2, check=True)
    except (subprocess.SubprocessError, OSError):
        return {"text": ""}
    if paused.stdout.strip() == "true":
        return {"text": "󰖔", "tooltip": "Do Not Disturb is on · Click to turn off"}
    return {"text": ""}


if __name__ == "__main__":
    print(json.dumps({"system": system_stats, "dnd": dnd_status}[sys.argv[1]]()))
