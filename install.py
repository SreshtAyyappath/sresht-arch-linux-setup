#!/usr/bin/env python3
import argparse
import json
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOME = Path.home()
CONFIG = HOME / ".config"
DATA = HOME / ".local/share"
SYSTEM_WALLPAPER = Path("/usr/share/hypr/wall0.png")
BLUEZ_ADDRESS = re.compile(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}")
OUTPUT_NAME = re.compile(r"[A-Za-z0-9-]+")


class Installer:
    def __init__(self):
        self.backup = None

    def write(self, path, content, mode=0o644):
        data = content.encode() if isinstance(content, str) else content
        if not path.is_symlink() and path.exists() and path.read_bytes() == data:
            if path.stat().st_mode & 0o777 != mode:
                path.chmod(mode)
            return
        if path.is_symlink() or path.exists():
            if self.backup is None:
                self.backup = Path(tempfile.mkdtemp(prefix="arch-hyprland-backup.", dir=HOME))
            relative_path = path.relative_to(HOME) if path.is_relative_to(HOME) else Path("external") / path.name
            backup = self.backup / relative_path
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup, follow_symlinks=False)
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            staged = Path(temp.name)
            temp.write(data)
        staged.chmod(mode)
        staged.replace(path)


def displays():
    outputs = {}
    for connector in sorted(Path("/sys/class/drm").glob("card*-*")):
        if not (connector / "status").exists():
            continue
        outputs[connector.name.split("-", 1)[1]] = connector
    return outputs


def display_config(args):
    outputs = displays()
    internal = args.internal or next((name for name in outputs if name.startswith(("eDP-", "LVDS-", "DSI-"))), None)
    external = args.external
    if external is None:
        candidates = [name for name in outputs if name.startswith(("HDMI-", "DP-"))]
        external = next((name for name in candidates if (outputs[name] / "status").read_text().strip() == "connected"),
                        candidates[0] if candidates else None)
    if not internal:
        return ""
    if external == internal:
        external = None
    scale = args.scale
    if scale is None:
        modes = (outputs[internal] / "modes").read_text().splitlines() if internal in outputs else []
        scale = "1"
        if modes and re.fullmatch(r"\d+x\d+", modes[0]):
            pixels = tuple(map(int, modes[0].split("x")))
            for candidate in ("1.2", "1.25"):
                if all((size / Fraction(candidate)).denominator == 1 for size in pixels):
                    scale = candidate
                    break
    docked = f"profile docked {{\n    output {external} enable\n    output {internal} disable\n}}\n\n" if external else ""
    return f"{docked}profile mobile {{\n    output {internal} enable scale {scale}\n}}\n"


def install_dolphin(installer):
    scheme = ROOT / "integrations/dolphin/ArchNeon.colors"
    installer.write(DATA / "color-schemes" / scheme.name, scheme.read_bytes())
    service_file = DATA / "kio/servicemenus/hypr-quick-look.desktop"
    entry = f'''[Desktop Entry]
Type=Service
Name=Quick Look
MimeType=image/*;application/pdf;text/*;application/json;application/xml;application/toml;application/x-shellscript;
Actions=quickLook;
X-KDE-RequiredNumberOfUrls=1
X-KDE-Protocol=file

[Desktop Action quickLook]
Name=Quick Look
Icon=document-preview
Exec=/usr/bin/python -B "{CONFIG / "hypr/scripts/quick-look.py"}" %f
'''
    installer.write(service_file, entry, 0o755)

    shortcuts = DATA / "kxmlgui5/dolphin/dolphinui.rc"
    root = ET.parse(shortcuts).getroot() if shortcuts.exists() else ET.Element(
        "gui", {"name": "dolphin", "version": "1"}
    )
    props = next((item for item in root.findall("ActionProperties")
                  if item.get("scheme", "Default") == "Default"), None)
    if props is None:
        props = ET.SubElement(root, "ActionProperties", {"scheme": "Default"})
    for name, shortcut in (
        ("servicemenu_hypr-quick-look.desktop::quickLook", "Space"),
        ("toggle_selection_mode", "Shift+Space"),
    ):
        action = next((item for item in props.findall("Action") if item.get("name") == name), None)
        if action is None:
            action = ET.SubElement(props, "Action", {"name": name})
        action.set("shortcut", shortcut)
    ET.indent(root, space="    ")
    installer.write(shortcuts, '<?xml version="1.0"?>\n<!DOCTYPE gui SYSTEM "kpartgui.dtd">\n' +
                    ET.tostring(root, encoding="unicode") + "\n")

    rc = CONFIG / "dolphinrc"
    with tempfile.TemporaryDirectory() as scratch:
        config = Path(scratch) / "dolphinrc"
        if rc.exists():
            shutil.copy2(rc, config)
        subprocess.run(["kwriteconfig6", "--file", str(config), "--group", "UiSettings",
                        "--key", "ColorScheme", "ArchNeon"], check=True)
        installer.write(rc, config.read_bytes())


def install_firefox(installer, profile):
    for name, suffix in (("userChrome", "chrome"), ("userContent", "content")):
        css_path = profile / f"chrome/{name}.css"
        themed = f"arch-neon-{suffix}.css"
        installer.write(profile / "chrome" / themed, (ROOT / "integrations/firefox" / f"{name}.css").read_bytes())
        current = css_path.read_text() if css_path.exists() else ""
        directive = f'@import url("{themed}");'
        if directive not in current:
            installer.write(css_path, directive + "\n" + current)

    prefs = profile / "user.js"
    current = prefs.read_text() if prefs.exists() else ""
    pref = 'user_pref("toolkit.legacyUserProfileCustomizations.stylesheets", true);'
    if not current.rstrip().endswith(pref):
        installer.write(prefs, current.rstrip() + "\n" + pref + "\n")


def main():
    parser = argparse.ArgumentParser(description="Install the Arch Hyprland dotfiles for the current user.")
    parser.add_argument("--wallpaper", type=Path, help="Local PNG or JPEG. Defaults to Hyprland's bundled wallpaper.")
    parser.add_argument("--internal", help="Laptop display connector, for example eDP-1.")
    parser.add_argument("--external", help="External display connector, for example HDMI-A-1.")
    parser.add_argument("--scale", help="Laptop display scale, for example 1.2.")
    parser.add_argument("--headphones", help="Bluetooth address for this laptop only.")
    parser.add_argument("--firefox-profile", type=Path, help="Apply Firefox theme to an existing profile folder.")
    parser.add_argument("--vscode", action="store_true", help="Merge colors into VS Code user settings in JSON format.")
    args = parser.parse_args()
    for output in (args.internal, args.external):
        if output and not OUTPUT_NAME.fullmatch(output):
            parser.error("Invalid monitor connector name.")
    if args.internal and args.external == args.internal:
        parser.error("Laptop and external outputs must be different.")
    if args.scale and not re.fullmatch(r"[1-3](?:\.\d+)?", args.scale):
        parser.error("Scale must be a decimal number from 1 to 3.")
    if args.headphones and not BLUEZ_ADDRESS.fullmatch(args.headphones):
        parser.error("Invalid Bluetooth address.")
    if args.wallpaper and (not args.wallpaper.is_file() or args.wallpaper.suffix.lower() not in {".png", ".jpg", ".jpeg"}):
        parser.error("Choose a local PNG or JPEG wallpaper.")
    if args.firefox_profile and not (args.firefox_profile / "prefs.js").is_file():
        parser.error("Choose a Firefox profile folder containing prefs.js.")
    if not shutil.which("kwriteconfig6"):
        parser.error("Install the packages from packages.txt first.")
    vscode = CONFIG / "Code/User/settings.json"
    if args.vscode:
        try:
            editor = json.loads(vscode.read_text()) if vscode.exists() else {}
            theme = json.loads((ROOT / "integrations/vscode/settings.json").read_text())
            editor.setdefault("workbench.colorCustomizations", {}).update(theme["workbench.colorCustomizations"])
            editor["terminal.integrated.fontFamily"] = theme["terminal.integrated.fontFamily"]
        except (ValueError, AttributeError):
            parser.error("VS Code's existing settings must be a JSON object. Merge integrations/vscode/settings.json manually for JSONC.")

    installer = Installer()
    wallpaper_directory = DATA / "arch-hyprland"
    installed_wallpapers = sorted(wallpaper_directory.glob("wallpaper.*"), key=lambda item: item.stat().st_mtime)
    wallpaper = installed_wallpapers[-1] if installed_wallpapers else SYSTEM_WALLPAPER
    if args.wallpaper:
        wallpaper = wallpaper_directory / ("wallpaper" + args.wallpaper.suffix.lower())
        installer.write(wallpaper, args.wallpaper.read_bytes())

    for source in sorted((ROOT / "dotfiles").rglob("*")):
        if source.is_file() and "__pycache__" not in source.parts:
            content = source.read_text().replace("@WALLPAPER@", str(wallpaper))
            installer.write(CONFIG / source.relative_to(ROOT / "dotfiles"), content, source.stat().st_mode & 0o777)
    monitors = display_config(args)
    if monitors:
        installer.write(CONFIG / "kanshi/config", monitors)
    if args.headphones:
        installer.write(CONFIG / "hypr/headphones.local", args.headphones.upper() + "\n", mode=0o600)
    install_dolphin(installer)
    if args.firefox_profile:
        install_firefox(installer, args.firefox_profile.resolve())
    if args.vscode:
        installer.write(vscode, json.dumps(editor, indent=2, ensure_ascii=False) + "\n")
    if installer.backup:
        print(f"Previous configs saved in {installer.backup}")
    print("Installed. Start a Hyprland session to load the desktop.")


if __name__ == "__main__":
    main()
