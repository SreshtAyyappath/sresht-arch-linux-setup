#!/usr/bin/env python3
import ctypes
import importlib.util
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from audio_routing import playback_devices, select_output

ctypes.CDLL("libgtk4-layer-shell.so")
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, GLib, Gtk, Gtk4LayerShell as LayerShell, Pango

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("quick_settings", HERE / "quick-settings.py")
network = importlib.util.module_from_spec(spec)
spec.loader.exec_module(network)
SINK = "@DEFAULT_AUDIO_SINK@"


def read(*args):
    result = network.run(*args)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "Control unavailable.")
    return result.stdout.strip()


def audio():
    value = read("wpctl", "get-volume", SINK)
    match = re.search(r"Volume:\s+([\d.]+)", value)
    if match is None:
        raise RuntimeError("No audio output available.")
    return round(float(match[1]) * 100), "[MUTED]" in value


def battery():
    for path in sorted(Path("/sys/class/power_supply").glob("BAT*")):
        try:
            percent = (path / "capacity").read_text().strip()
            state = (path / "status").read_text().strip()
        except OSError:
            continue
        return f"Battery {percent}% · {state}"
    return ""


def output_rows():
    current = read("pactl", "get-default-sink")
    sinks = playback_devices()
    rows = []
    for sink in sinks:
        name = sink["name"]
        title = sink.get("description", name)
        label = f"{'✓' if name == current else '○'}   {title}"
        rows.append((label, lambda name=name, index=sink["index"]: select_output(name, index)))
    return current, rows


def profile_rows():
    current = read("powerprofilesctl", "get")
    profiles = re.findall(r"^\s*\*?\s*(performance|balanced|power-saver):",
                          read("powerprofilesctl", "list"), flags=re.MULTILINE)
    rows = [(f"{'✓' if profile == current else '○'}   {profile.replace('-', ' ').title()}",
             lambda profile=profile: read("powerprofilesctl", "set", profile))
            for profile in profiles]
    return current.replace("-", " ").title(), rows


def label(text, style=None):
    widget = Gtk.Label(label=text, xalign=0)
    widget.set_ellipsize(Pango.EllipsizeMode.END)
    if style:
        widget.add_css_class(style)
    return widget


def box(vertical=False, spacing=0):
    orientation = Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL
    return Gtk.Box(orientation=orientation, spacing=spacing)


def button(text, callback, style="compact"):
    widget = Gtk.Button(label=text)
    widget.add_css_class(style)
    widget.connect("clicked", lambda *_: callback())
    return widget


class ControlCenter(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Control Center", decorated=False)
        self.set_default_size(390, -1)
        self.set_resizable(False)
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.pending = {}
        self.closed = False
        self.detail_key = None
        self.refreshing = False
        self.syncing = False

        if LayerShell.is_supported():
            LayerShell.init_for_window(self)
            LayerShell.set_namespace(self, "control-center")
            LayerShell.set_layer(self, LayerShell.Layer.OVERLAY)
            LayerShell.set_anchor(self, LayerShell.Edge.TOP, True)
            LayerShell.set_anchor(self, LayerShell.Edge.RIGHT, True)
            LayerShell.set_margin(self, LayerShell.Edge.TOP, 52)
            LayerShell.set_margin(self, LayerShell.Edge.RIGHT, 12)
            LayerShell.set_exclusive_zone(self, -1)
            LayerShell.set_keyboard_mode(self, LayerShell.KeyboardMode.ON_DEMAND)

        provider = Gtk.CssProvider()
        provider.load_from_path(str(HERE / "control-center.css"))
        Gtk.StyleContext.add_provider_for_display(self.get_display(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.key_pressed)
        self.add_controller(keys)
        self.connect("close-request", self.cleanup)

        panel = box(vertical=True, spacing=10)
        panel.add_css_class("panel")
        self.set_child(panel)

        header = box(spacing=10)
        heading = label("Control Center", "heading")
        heading.set_hexpand(True)
        header.append(heading)
        close = button("✕", self.close)
        close.set_tooltip_text("Close Control Center")
        header.append(close)
        panel.append(header)

        self.status = label(battery(), "muted")
        panel.append(self.status)
        self.subtitles = {}
        self.detail_sources = {
            "Wi-Fi": network.wifi_rows, "Bluetooth": network.bluetooth_rows,
            "Sound output": output_rows, "Power mode": profile_rows,
        }
        services = box(spacing=8)
        services.set_homogeneous(True)
        services.append(self.tile("Wi-Fi", "network-wireless-symbolic", lambda: self.show_detail("Wi-Fi")))
        services.append(self.tile("Bluetooth", "bluetooth-symbolic", lambda: self.show_detail("Bluetooth")))
        panel.append(services)

        modes = box(spacing=8)
        modes.set_homogeneous(True)
        modes.append(self.tile("Do Not Disturb", "notifications-disabled-symbolic",
                               lambda: self.act(lambda: read("dunstctl", "set-paused", "toggle"))))
        modes.append(self.tile("Power mode", "battery-level-70-symbolic",
                               lambda: self.show_detail("Power mode")))
        panel.append(modes)

        self.sliders = {}
        panel.append(self.slider_card("Volume", "volume", lambda value: read(
            "wpctl", "set-volume", "-l", "1", SINK, f"{value}%"), self.toggle_mute))
        panel.append(self.slider_card("Laptop brightness", "brightness", lambda value: read(
            "brightnessctl", "-c", "backlight", "-n2", "set", f"{value}%")))

        self.detail = box(vertical=True, spacing=6)
        self.detail.add_css_class("detail")
        self.detail.set_visible(False)
        panel.append(self.detail)

        footer = box(spacing=8)
        footer.append(button("Sound output", lambda: self.show_detail("Sound output")))
        footer.append(button("Audio settings", lambda: self.launch("pavucontrol")))
        footer.append(button("Lock", lambda: self.launch("hyprlock")))
        panel.append(footer)
        self.refresh()
        self.poll = GLib.timeout_add_seconds(3, self.refresh)

    def tile(self, title, icon, action):
        child = box(spacing=9)
        image = Gtk.Image.new_from_icon_name(icon)
        image.add_css_class("tile-icon")
        child.append(image)
        words = box(vertical=True, spacing=2)
        words.set_hexpand(True)
        words.append(label(title, "tile-title"))
        self.subtitles[title] = label("…", "status")
        words.append(self.subtitles[title])
        child.append(words)
        control = Gtk.Button(child=child, hexpand=True)
        control.add_css_class("tile")
        control.connect("clicked", lambda *_: action())
        return control

    def slider_card(self, title, key, apply, mute=None):
        card = box(vertical=True, spacing=6)
        card.add_css_class("card")
        heading = box(spacing=6)
        text = label(title, "tile-title")
        text.set_hexpand(True)
        heading.append(text)
        value = label("…", "status")
        heading.append(value)
        if mute:
            heading.append(button("Mute", mute))
            self.mute_button = heading.get_last_child()
        card.append(heading)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        scale.set_draw_value(False)
        scale.set_sensitive(False)
        scale.set_tooltip_text(title)
        scale.connect("value-changed", self.queue_slider, key, value, apply)
        card.append(scale)
        self.sliders[key] = (scale, value)
        return card

    def key_pressed(self, _controller, keyval, *_):
        if keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def cleanup(self, *_):
        self.closed = True
        GLib.source_remove(self.poll)
        for timer, apply, value in self.pending.values():
            GLib.source_remove(timer)
            self.worker.submit(apply, value)
        self.worker.shutdown(wait=False)
        return False

    def task(self, work, done):
        def completed(future):
            def update():
                if not self.closed:
                    try:
                        done(future.result())
                    except Exception as error:
                        self.status.set_text(str(error).replace("\n", " "))
                return False
            GLib.idle_add(update)
        self.worker.submit(work).add_done_callback(completed)

    def refresh(self):
        if self.refreshing:
            return True
        self.refreshing = True

        def collect():
            controls = {
                "Wi-Fi": lambda: network.wifi_rows()[0],
                "Bluetooth": lambda: network.bluetooth_rows()[0],
                "Do Not Disturb": lambda: "On" if read("dunstctl", "is-paused") == "true" else "Off",
                "Power mode": lambda: read("powerprofilesctl", "get").replace("-", " ").title(),
                "volume": audio,
                "brightness": lambda: int(read("brightnessctl", "-c", "backlight", "-m")
                                          .splitlines()[0].split(",")[3].rstrip("%")),
            }
            values = {}
            for key, query in controls.items():
                try:
                    values[key] = query()
                except (RuntimeError, ValueError, IndexError, subprocess.TimeoutExpired):
                    values[key] = None
            return values

        def update(values):
            self.refreshing = False
            self.status.set_text(battery())
            for name, subtitle in self.subtitles.items():
                subtitle.set_text(values[name] or "Unavailable")
            self.syncing = True
            for key, (scale, value) in self.sliders.items():
                result = values[key]
                if key in self.pending:
                    continue
                scale.set_sensitive(result is not None)
                if result is None:
                    value.set_text("Unavailable")
                elif key == "volume":
                    level, muted = result
                    scale.set_value(level)
                    value.set_text("Muted" if muted else f"{level}%")
                    self.mute_button.set_label("Unmute" if muted else "Mute")
                else:
                    scale.set_value(result)
                    value.set_text(f"{result}%")
            self.syncing = False

        self.task(collect, update)
        return True

    def queue_slider(self, scale, key, value_label, apply):
        if self.syncing:
            return
        value = round(scale.get_value())
        value_label.set_text(f"{value}%")
        if key in self.pending:
            GLib.source_remove(self.pending[key][0])

        def send():
            self.pending.pop(key, None)
            self.task(lambda: apply(value), lambda _: None)
            return False

        self.pending[key] = (GLib.timeout_add(65, send), apply, value)

    def toggle_mute(self):
        self.act(lambda: read("wpctl", "set-mute", SINK, "toggle"))

    def act(self, action):
        def update(_):
            self.refresh()
            if self.detail_key:
                self.show_detail(self.detail_key, refresh=True)
        self.task(action, update)

    def show_detail(self, key, refresh=False):
        if key == self.detail_key and not refresh:
            self.detail_key = None
            self.detail.set_visible(False)
            return
        self.detail_key = key
        self.detail.set_visible(True)
        child = self.detail.get_first_child()
        while child:
            self.detail.remove(child)
            child = self.detail.get_first_child()
        self.detail.append(label(key, "tile-title"))
        placeholder = label("Loading…", "muted")
        self.detail.append(placeholder)

        def load():
            try:
                return self.detail_sources[key]()
            except (RuntimeError, subprocess.TimeoutExpired) as error:
                return str(error), []

        def display(result):
            if self.detail_key != key or placeholder.get_parent() != self.detail:
                return
            status, rows = result
            self.detail.remove(placeholder)
            if not rows:
                self.detail.append(label(status or "Nothing available", "muted"))
                return
            listing = box(vertical=True, spacing=4)
            scroller = Gtk.ScrolledWindow()
            scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            scroller.set_propagate_natural_height(True)
            scroller.set_max_content_height(164)
            scroller.set_child(listing)
            self.detail.append(scroller)
            for title, action in rows:
                item = button(title, lambda action=action: self.act(action), "row")
                item.get_child().set_ellipsize(Pango.EllipsizeMode.END)
                item.get_child().set_xalign(0)
                listing.append(item)

        self.task(load, display)

    def launch(self, program):
        subprocess.Popen([program])
        self.close()


def activate(app):
    window = app.get_active_window()
    if window:
        window.close()
    else:
        ControlCenter(app).present()


if __name__ == "__main__":
    app = Gtk.Application(application_id="local.hypr.ControlCenter")
    app.connect("activate", activate)
    app.run(None)
