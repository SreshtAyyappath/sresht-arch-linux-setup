#!/usr/bin/env python3
import fcntl
import json
import os
import select
import subprocess
import time
from pathlib import Path

try:
    PREFERRED_ADDRESS = (Path(__file__).resolve().parents[1] / "headphones.local").read_text().strip().upper()
except FileNotFoundError:
    PREFERRED_ADDRESS = ""
PREFERRED_NODE_PREFIX = "bluez_output." + PREFERRED_ADDRESS.replace(":", "_")
EVENTS = (b" on sink #", b" on sink-input #", b" on server #")
ENV = dict(os.environ, LC_ALL="C")


def pactl(*args):
    return subprocess.run(["pactl", *args], env=ENV, capture_output=True, text=True, timeout=3)


def read_pactl(*args):
    result = pactl(*args)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Audio service unavailable.")
    return result.stdout.strip()


def playback_devices():
    return json.loads(read_pactl("--format=json", "list", "sinks"))


def select_output(name, sink_index):
    if read_pactl("get-default-sink") != name:
        read_pactl("set-default-sink", name)
    streams = json.loads(read_pactl("--format=json", "list", "sink-inputs"))
    failures = 0
    for stream in streams:
        if stream["sink"] == sink_index:
            continue
        result = pactl("move-sink-input", str(stream["index"]), name)
        if result.returncode and "No such entity" not in result.stderr:
            failures += 1
    if failures:
        raise RuntimeError(f"Output selected, but {failures} playback stream(s) could not move.")


def find_headphones(devices):
    other_headset = None
    for sink in devices:
        name = sink["name"]
        if not name.startswith("bluez_output."):
            continue
        props = sink.get("properties", {})
        if PREFERRED_ADDRESS and (name.startswith(PREFERRED_NODE_PREFIX + ".")
                                  or props.get("api.bluez5.address", "").upper() == PREFERRED_ADDRESS):
            return sink
        form = props.get("device.form_factor", "").lower()
        icon = props.get("device.icon_name", "")
        if form in {"headphone", "headphones", "headset"} or icon.startswith(("audio-headphones", "audio-headset")):
            other_headset = other_headset or sink
    return other_headset


def route_headphones():
    sink = find_headphones(playback_devices())
    if sink:
        select_output(sink["name"], sink["index"])


def reconcile():
    try:
        route_headphones()
    except (RuntimeError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return False
    return True


def watch_connection(session_socket):
    with subprocess.Popen(
        ["stdbuf", "-oL", "pactl", "subscribe"], env=ENV,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    ) as subscription:
        try:
            needs_retry = not reconcile()
            pending = b""
            while session_socket.exists():
                ready, _, _ = select.select([subscription.stdout], [], [], 2)
                if not ready:
                    if needs_retry:
                        needs_retry = not reconcile()
                    continue
                data = os.read(subscription.stdout.fileno(), 8192)
                if not data:
                    return
                *lines, pending = (pending + data).split(b"\n")
                if any(topic in line for line in lines for topic in EVENTS):
                    needs_retry = not reconcile()
        finally:
            if subscription.poll() is None:
                subscription.terminate()


def watch():
    instance = Path(os.environ["XDG_RUNTIME_DIR"]) / "hypr" / os.environ["HYPRLAND_INSTANCE_SIGNATURE"]
    session_socket = instance / ".socket.sock"
    if not session_socket.exists():
        return
    with (instance / "headphone-routing.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        while session_socket.exists():
            watch_connection(session_socket)
            if session_socket.exists():
                time.sleep(2)


if __name__ == "__main__":
    watch()
