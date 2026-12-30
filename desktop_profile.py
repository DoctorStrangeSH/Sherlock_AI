"""Private per-user state and narrowly scoped cleanup for the old Windows app."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import sqlite3
import sys
import threading
import time
import uuid


def profile_dir():
    return Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local/share") / "SherlockAI"


def old_app_dir():
    return Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent


def erase_old(folder, app):
    """Only records in the two recognized legacy databases, never credentials."""
    total = 0
    plans = [(folder / "workspace.sqlite3", {"tasks", "notes", "memories", "conversations"},
              "focus_sessions saved_plans deleted_tasks tasks projects notes memories conversations"),
             (app / "bot.db", {"users", "messages", "ai_dialogue", "ai_tasks"},
              "messages schedule reminders ai_dialogue ai_facts ai_tasks settings users")]
    for path, required, names in plans:
        if not path.exists():
            continue
        if path.is_symlink() or path.resolve().parent != path.parent.resolve():
            raise ValueError("Unexpected legacy location")
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=1)
        try:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN EXCLUSIVE")
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not required.issubset(tables) or db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='trigger'").fetchone():
                raise ValueError("Unrecognized database")
            for name in names.split():
                if name in tables:
                    total += db.execute(f'DELETE FROM "{name}"').rowcount
            db.commit()
            db.execute("VACUUM")
            if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
                raise OSError("Busy legacy database")
        finally:
            db.close()
    (folder / "shown_reminders.json").unlink(missing_ok=True)
    return total


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def protect(data, decrypt=False):
    """Windows DPAPI, current user's key. Never fall back to plaintext."""
    buf = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.addressof(buf))
    out = Blob()
    api = ctypes.windll.crypt32
    fn = api.CryptUnprotectData if decrypt else api.CryptProtectData
    if not fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(out)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(out.data))


def uid():
    return uuid.uuid4().hex


class Profile:
    def __init__(self, path=None):
        self.lock = threading.RLock()
        self.path = path
        self.rev = 0
        self.data = dict(items=[], events=[], chat=[], config=dict(model="", tone="warm",
                         capture=True, tips=True, auto=False), bot={}, seen=[], pause={})
        if path and path.exists():
            self.data.update(json.loads(protect(path.read_bytes(), True)))

    def save(self):
        with self.lock:
            self.data["events"] = self.data["events"][:120]
            self.data["chat"] = self.data["chat"][-80:]
            self.data["seen"] = self.data["seen"][-500:]
            if self.path:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                payload = protect(json.dumps(self.data, ensure_ascii=False).encode())
                tmp = self.path.with_suffix(".writing")
                tmp.write_bytes(payload)
                os.replace(tmp, self.path)
            self.rev += 1

    def log(self, kind, message):
        self.data["events"].insert(0, dict(kind=kind, text=message, ts=time.time()))

    def record(self, kind, text, due="", source="", peer=""):
        key = " ".join(text.lower().split()).strip(" .!")
        if not key or any(i["kind"] == kind and i["peer"] == peer and not i["done"] and
                          i["due"] == due and " ".join(i["text"].lower().split()).strip(" .!") == key
                          for i in self.data["items"]):
            return False
        self.data["items"].insert(0, dict(id=uid(), kind=kind, text=text, due=due,
                                          source=source, peer=peer, done=False, ts=time.time()))
        return True
