#!/usr/bin/env python3
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, Gtk


def show_preview(app, source):
    texture = Gdk.Texture.new_from_filename(str(source))
    settings = Gtk.Settings.get_default()
    settings.set_property("gtk-application-prefer-dark-theme", True)

    window = Gtk.ApplicationWindow(application=app, title="Screenshot")
    window.set_default_size(860, 580)
    header = Gtk.HeaderBar()
    window.set_titlebar(header)

    picture = Gtk.Picture.new_for_paintable(texture)
    picture.set_content_fit(Gtk.ContentFit.CONTAIN)
    for side in ("top", "bottom", "start", "end"):
        getattr(picture, f"set_margin_{side}")(12)
    window.set_child(picture)

    saved = None

    def copy():
        with source.open("rb") as image:
            result = subprocess.run(["wl-copy", "--type", "image/png"], stdin=image)
        if result.returncode == 0:
            copy_button.set_label("Copied")
        else:
            subprocess.run(["notify-send", "Could not copy screenshot"], check=False)

    def save():
        nonlocal saved
        if saved is None:
            pictures = subprocess.check_output(["xdg-user-dir", "PICTURES"], text=True).strip()
            folder = Path(pictures) / "Screenshots"
            try:
                folder.mkdir(parents=True, exist_ok=True)
                stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
                with tempfile.NamedTemporaryFile(
                    dir=folder, prefix=f"Screenshot_{stamp}-", suffix=".png", delete=False
                ) as output:
                    target = Path(output.name)
                    try:
                        with source.open("rb") as image:
                            shutil.copyfileobj(image, output)
                    except OSError:
                        target.unlink(missing_ok=True)
                        raise
            except OSError as error:
                subprocess.run(["notify-send", "Could not save screenshot", str(error)], check=False)
                return
            saved = target
        save_button.set_label("Saved")
        return saved

    def annotate():
        target = save()
        if target:
            subprocess.Popen(["kolourpaint", str(target)])

    def action(name, label, callback, shortcut=None, suggested=False):
        item = Gio.SimpleAction.new(name, None)
        item.connect("activate", lambda *_: callback())
        window.add_action(item)
        if shortcut:
            app.set_accels_for_action(f"win.{name}", [shortcut])
        button = Gtk.Button(label=label, action_name=f"win.{name}")
        if suggested:
            button.add_css_class("suggested-action")
        header.pack_start(button)
        return button

    copy_button = action("copy", "Copy", copy, "<Control>c", suggested=True)
    save_button = action("save", "Save", save, "<Control>s")
    action("annotate", "Save & Annotate", annotate)
    window.present()


if __name__ == "__main__":
    app = Gtk.Application(
        application_id="local.hypr.ScreenshotPreview",
        flags=Gio.ApplicationFlags.NON_UNIQUE,
    )
    app.connect("activate", show_preview, Path(sys.argv[1]))
    sys.exit(app.run([sys.argv[0]]))
