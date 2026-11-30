# Sresht’s Arch Linux Setup

An Arch Linux and Hyprland desktop with a dark navy and cyan theme. It includes
Waybar, Control Center, Kitty, Ghostty, Rofi, Dunst, a digital-watch lock screen,
clipboard history, window search, and Dolphin Quick Look.

## Install on a new Arch laptop

Start from a working Arch installation with a regular user account and a
graphical Hyprland session available. Run the commands from this repository.

```bash
sudo pacman -S --needed - < packages.txt
python install.py
```

The installer backs up files it replaces to a timestamped directory in your home
folder. Reopen apps or sign back into Hyprland to load the settings. On a fresh
Arch install, enable NetworkManager and Bluetooth if those services are the ones
you intend to use.

```bash
sudo systemctl enable --now NetworkManager bluetooth
```

## Make it yours

The installer detects the laptop panel and an HDMI or DisplayPort connector
when available. The docked profile uses the external monitor only. On the laptop,
it uses a larger scale when the native resolution supports it. Override the
chosen outputs and scale if needed:

```bash
python install.py --internal eDP-1 --external HDMI-A-1 --scale 1.2
```

The bundled Hyprland wallpaper is the default. To reproduce the original desktop,
download a personal copy of **Arch Linux Neon Glow Logo 4K** from Wallpaper
Alchemy and pass it to the installer. The same wallpaper is used on the lock
screen.

```bash
python install.py --wallpaper "$HOME/Pictures/arch-neon-glow-4k.jpg"
```

Pair headphones from **Super+B → Pair a device**. Audio is routed automatically
for recognized Bluetooth headsets. To prefer and reconnect a particular pair,
pass its address locally with `--headphones XX:XX:XX:XX:XX:XX`. The address
stays in `~/.config/hypr/headphones.local`.

Dolphin’s theme and Quick Look are installed by default. You can also apply the
Firefox and VS Code themes with `--firefox-profile /path/to/profile` and
`--vscode`. Find the active Firefox profile directory on the `about:profiles`
page. VS Code settings with comments can use the fragment in
`integrations/vscode/settings.json` as a manual merge.

## Shortcuts

| Shortcut | Action |
| --- | --- |
| Super+Q or Super+Enter | Open Kitty |
| Super+Space or Super+R | Launch apps |
| Super+Tab | Find an open window |
| Super+H/J/K/L | Focus left/down/up/right |
| Super+Shift+H/J/K/L | Move a window |
| Super+1–0 | Switch workspace |
| Super+Shift+1–0 | Move a window to a workspace |
| Super+S / Super+Ctrl+S | Toggle the scratchpad / move a window into it |
| Super+Shift+S | Select an area and preview a screenshot |
| Super+Shift+V | Clipboard history |
| Super+W / Super+B / Super+A | Wi-Fi / Bluetooth / audio |
| Super+Shift+Space | Control Center |
| Super+Esc | Lock |
| Super + right drag | Resize a window |
| Space in Dolphin | Preview the selected file |

The repo contains desktop configuration and helper scripts. It excludes
downloaded wallpaper files, browser profile data, credentials, and local
hardware identifiers.
