#!/usr/bin/env python3
import fcntl
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

MAX_ITEMS = 40
MAX_BYTES = 128 * 1024


def session_directory():
    directory = Path(os.environ["XDG_RUNTIME_DIR"]) / "hypr-clipboard" / os.environ[
        "HYPRLAND_INSTANCE_SIGNATURE"
    ]
    os.umask(0o077)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    return directory


def watch(directory):
    with (directory / "watch.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        subprocess.run(
            ["wl-paste", "--no-newline", "--type", "text", "--watch", sys.executable, __file__, "store"],
            check=True,
        )


def store(db):
    if os.environ.get("CLIPBOARD_STATE") != "data":
        return
    data = sys.stdin.buffer.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES or not data.strip():
        return
    with db:
        db.execute("INSERT OR REPLACE INTO clips (data) VALUES (?)", (data,))
        db.execute(
            "DELETE FROM clips WHERE id IN (SELECT id FROM clips ORDER BY id DESC LIMIT -1 OFFSET ?)",
            (MAX_ITEMS,),
        )


def preview(data):
    text = data.decode("utf-8", errors="replace")
    return " ".join("".join(char if char.isprintable() else " " for char in text).split())[:150]


def choose(db):
    rows = db.execute("SELECT id, data FROM clips ORDER BY id DESC").fetchall()
    if not rows:
        subprocess.run(["notify-send", "Clipboard history", "Copy some text first."], check=False)
        return
    labels = [preview(data) or "(whitespace)" for _, data in rows]
    result = subprocess.run(
        ["rofi", "-theme", str(Path(__file__).resolve().parents[1] / "rofi.rasi"),
         "-dmenu", "-p", "Clipboard", "-format", "i", "-no-custom"],
        input="\n".join([*labels, "Clear history"]).encode(),
        stdout=subprocess.PIPE,
    )
    if result.returncode:
        return
    index = int(result.stdout)
    if index == len(rows):
        with db:
            db.execute("DELETE FROM clips")
        return
    clip = db.execute("SELECT data FROM clips WHERE id = ?", (rows[index][0],)).fetchone()
    if clip:
        subprocess.run(["wl-copy", "--type", "text/plain;charset=utf-8"], input=clip[0], check=True)


def main(action):
    directory = session_directory()
    if action == "watch":
        watch(directory)
        return
    with closing(sqlite3.connect(directory / "history.sqlite3")) as db:
        db.execute("PRAGMA secure_delete = ON")
        db.execute("CREATE TABLE IF NOT EXISTS clips (id INTEGER PRIMARY KEY AUTOINCREMENT, data BLOB UNIQUE)")
        if action == "store":
            store(db)
        elif action == "choose":
            choose(db)


if __name__ == "__main__":
    main(sys.argv[1])
