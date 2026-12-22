"""Saved projects: each one keeps its own copy of the photo, the names and the rows."""
import hashlib
import json
import os
import shutil
from datetime import datetime


def fingerprint(path):
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for part in iter(lambda: fh.read(1 << 20), b""):
            h.update(part)
    return h.hexdigest()


def _write(path, data):
    """Write fully, then swap in, so a crash never leaves half a file."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, path)


def _read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


class Store:
    def __init__(self, folder):
        self.folder = folder

    def path(self, key, *more):
        return os.path.join(self.folder, key, *more)

    def create(self, source, picture, mark):
        """Start a project from a photo file. Returns its key."""
        os.makedirs(self.folder, exist_ok=True)
        base = key = f"{datetime.now():%Y-%m-%d %H%M%S}"
        n = 2
        while os.path.exists(self.path(key)):
            key, n = f"{base} {n}", n + 1
        os.makedirs(self.path(key))
        name = "photo" + os.path.splitext(source)[1].lower()
        shutil.copyfile(source, self.path(key, name))
        small = picture.copy()
        small.thumbnail((640, 640))
        small.save(self.path(key, "small.jpg"), quality=88)
        _write(self.path(key, "info.json"), {"photo": name, "source": os.path.basename(source), "mark": mark,
                                             "title": "", "subtitle": "", "faces": 0, "todo": 0, "finished": ""})
        return key

    def info(self, key):
        return _read(self.path(key, "info.json"))

    def save(self, key, work, **info):
        """Save the names and rows, and the few facts the home screen shows."""
        d = self.info(key) or {}
        d.update(info, changed=datetime.now().isoformat(timespec="seconds"))
        _write(self.path(key, "work.json"), work)
        _write(self.path(key, "info.json"), d)

    def work(self, key):
        return _read(self.path(key, "work.json"))

    def all(self):
        """Every project that can be opened, newest first."""
        out = []
        try:
            keys = os.listdir(self.folder)
        except OSError:
            return out
        for key in keys:
            d = self.info(key)
            if d and d.get("photo") and os.path.exists(self.path(key, "work.json")):
                out.append(dict(d, key=key))
        return sorted(out, key=lambda d: d.get("changed", ""), reverse=True)

    def find(self, mark):
        return next((d for d in self.all() if d.get("mark") == mark), None)

    def delete(self, key):
        """Remove one project. Finished pages are kept."""
        target = os.path.abspath(self.path(key))
        if key and os.path.dirname(target) == os.path.abspath(self.folder) and os.path.exists(os.path.join(target, "info.json")):
            shutil.rmtree(target)


def when(text):
    """'2026-12-22T10:30:00' -> 'Today, 10:30 AM'"""
    try:
        t = datetime.fromisoformat(text)
    except ValueError:
        return ""
    days = (datetime.now().date() - t.date()).days
    if days in (0, 1):
        clock = f"{t:%I:%M %p}".lstrip("0")
        return ("Today, " if days == 0 else "Yesterday, ") + clock
    return f"{t:%b} {t.day}, {t.year}"
