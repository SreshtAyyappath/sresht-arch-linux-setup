#!/usr/bin/env python3
import stat
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Poppler", "0.18")
gi.require_foreign("cairo")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango, Poppler

STYLE = Path(__file__).with_suffix(".css")
TEXT_LIMIT = 256 * 1024
IMAGE_LIMIT = 64 * 1024 * 1024
TEXT_TYPES = {"application/json", "application/xml", "application/toml", "application/x-shellscript"}


def load_text(path):
    with path.open("rb") as handle:
        content = handle.read(TEXT_LIMIT + 1)
    if b"\0" in content:
        raise ValueError("This file contains binary data.")
    text = content[:TEXT_LIMIT].decode("utf-8", errors="replace")
    if len(content) > TEXT_LIMIT:
        text += "\n\n[Preview truncated]"
    return text


def image_preview(path, size):
    if size > IMAGE_LIMIT:
        raise ValueError("This image is too large for a quick preview.")
    picture = Gtk.Picture.new_for_paintable(Gdk.Texture.new_from_filename(str(path)))
    picture.set_content_fit(Gtk.ContentFit.CONTAIN)
    return picture


def text_preview(path):
    view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True,
                        wrap_mode=Gtk.WrapMode.WORD_CHAR)
    view.add_css_class("file-text")
    view.get_buffer().set_text(load_text(path))
    scroller = Gtk.ScrolledWindow()
    scroller.set_child(view)
    return scroller


def draw_pdf_page(context, page, width, height):
    page_width, page_height = page.get_size()
    if page_width <= 0 or page_height <= 0:
        return
    scale = min(width / page_width, height / page_height)
    context.save()
    context.translate((width - page_width * scale) / 2, (height - page_height * scale) / 2)
    context.scale(scale, scale)
    context.rectangle(0, 0, page_width, page_height)
    context.clip()
    context.set_source_rgb(1, 1, 1)
    context.paint()
    page.render(context)
    context.restore()


class QuickLook(Gtk.ApplicationWindow):
    def __init__(self, app, path):
        super().__init__(application=app, title="Quick Look", decorated=False)
        self.path = path
        self.page_index = 0
        self.pdf = None
        self.set_default_size(850, 600)
        self.add_css_class("quick-look")
        provider = Gtk.CssProvider()
        provider.load_from_path(str(STYLE))
        Gtk.StyleContext.add_provider_for_display(self.get_display(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        outer.add_css_class("preview-panel")
        self.set_child(outer)
        header = Gtk.Box(spacing=12)
        outer.append(header)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        header.append(titles)
        filename = Gtk.Label(label=path.name, xalign=0)
        filename.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        filename.set_tooltip_text(str(path))
        filename.add_css_class("filename")
        titles.append(filename)
        self.details = Gtk.Label(xalign=0)
        self.details.add_css_class("hint")
        titles.append(self.details)
        header.append(self.button("Open", self.open_file))
        close = self.button("✕", self.close)
        close.set_tooltip_text("Close preview (Esc or Space)")
        header.append(close)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.set_vexpand(True)
        body.add_css_class("preview-body")
        outer.append(body)
        try:
            info = path.stat()
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("Select a local file to preview.")
            file_type = Gio.File.new_for_path(str(path)).query_info(
                "standard::content-type", Gio.FileQueryInfoFlags.NONE, None
            ).get_content_type() or ""
            description = Gio.content_type_get_description(file_type)
            self.details.set_text(f"{description}  ·  {GLib.format_size(info.st_size)}")
            if file_type.startswith("image/"):
                content = image_preview(path, info.st_size)
            elif file_type == "application/pdf":
                content = self.pdf_preview(body)
            elif file_type.startswith("text/") or file_type in TEXT_TYPES:
                content = text_preview(path)
            else:
                raise ValueError("Preview is unavailable for this file type.")
            content.set_vexpand(True)
            body.prepend(content)
        except (OSError, GLib.Error, ValueError) as error:
            self.details.set_text("Preview unavailable")
            message = Gtk.Label(label=str(error), wrap=True, vexpand=True)
            message.add_css_class("hint")
            body.append(message)

        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.key_pressed)
        self.add_controller(keys)

    def button(self, label, action):
        button = Gtk.Button(label=label)
        button.add_css_class("preview-button")
        button.connect("clicked", lambda *_: action())
        return button

    def pdf_preview(self, body):
        document = Poppler.Document.new_from_file(self.path.as_uri(), None)
        if document.get_n_pages() == 0:
            raise ValueError("This PDF has no pages.")
        self.pdf = document
        self.canvas = Gtk.DrawingArea()
        self.canvas.set_draw_func(self.draw_pdf)
        navigation = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER)
        self.previous = self.button("‹", lambda: self.turn_page(-1))
        self.previous.set_tooltip_text("Previous page (Left)")
        navigation.append(self.previous)
        self.page_label = Gtk.Label()
        self.page_label.add_css_class("hint")
        navigation.append(self.page_label)
        self.next_page = self.button("›", lambda: self.turn_page(1))
        self.next_page.set_tooltip_text("Next page (Right)")
        navigation.append(self.next_page)
        body.append(navigation)
        self.turn_page(0)
        return self.canvas

    def draw_pdf(self, _area, context, width, height):
        draw_pdf_page(context, self.pdf.get_page(self.page_index), width, height)

    def turn_page(self, direction):
        total = self.pdf.get_n_pages()
        self.page_index = max(0, min(total - 1, self.page_index + direction))
        self.page_label.set_text(f"{self.page_index + 1} / {total}")
        self.previous.set_sensitive(self.page_index > 0)
        self.next_page.set_sensitive(self.page_index < total - 1)
        self.canvas.queue_draw()

    def open_file(self):
        try:
            Gio.AppInfo.launch_default_for_uri(self.path.as_uri(), None)
        except GLib.Error as error:
            self.details.set_text(error.message)
            return
        self.close()

    def key_pressed(self, _controller, key, *_):
        if key in (Gdk.KEY_Escape, Gdk.KEY_space):
            self.close()
        elif self.pdf and key in (Gdk.KEY_Left, Gdk.KEY_Right):
            self.turn_page(1 if key == Gdk.KEY_Right else -1)
        else:
            return False
        return True


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(2)
    local_path = Gio.File.new_for_commandline_arg(sys.argv[1]).get_path()
    if local_path is None:
        sys.exit(2)
    app = Gtk.Application(application_id="local.hypr.QuickLook", flags=Gio.ApplicationFlags.NON_UNIQUE)
    app.connect("activate", lambda application: QuickLook(application, Path(local_path)).present())
    sys.exit(app.run([sys.argv[0]]))
