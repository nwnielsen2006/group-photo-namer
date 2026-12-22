"""Group Photo Namer: face finding, matching, row ordering and page layout.

Everything runs on this computer. Nothing is uploaded.
"""
import json
import math
import os
import re
import sys
from dataclasses import dataclass, field
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

IMAGE_TYPES = (".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp")
DETECT_SCORE = 0.8
# General settings, not tied to any person or photo: the same person usually scores 0.46
# or more across photos, and different people occasionally reach 0.58.
MAYBE = 0.36     # below this a face stays unnamed
SURE = 0.50      # at or above, and clearly ahead of the runner-up: trusted
SURE_LEAD = 0.15


def resource(*parts):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


def load_image(path):
    """Read a photo the right way up, as an RGB Pillow image."""
    with Image.open(path) as im:
        return ImageOps.exif_transpose(im).convert("RGB")


def to_bgr(im):
    return cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)


@dataclass(eq=False)      # two faces are equal only if they are the same object
class Face:
    box: tuple                 # x, y, w, h in photo pixels
    sig: np.ndarray = None     # face signature, None for hand-drawn boxes with no face
    name: str = ""
    score: float = 0.0         # match strength, 1.0 when set by hand
    row: int = 0               # 0 is the front row
    guesses: list = field(default_factory=list)
    sure: bool = False         # False means someone should check the name
    row_set: bool = False      # True when a person chose the row
    checked: bool = False  # looked at in the last check before a page is made

    @property
    def cx(self):
        return self.box[0] + self.box[2] / 2

    @property
    def cy(self):
        return self.box[1] + self.box[3] / 2


class Engine:
    def __init__(self):
        # Models are loaded from memory so folder names with accents work.
        def read(name):
            path = resource("models", name)
            if os.path.exists(path):
                return np.fromfile(path, dtype=np.uint8)
            # Big models may be stored in pieces, to fit GitHub's upload limit.
            pieces = []
            while os.path.exists(f"{path}.part{len(pieces) + 1}"):
                pieces.append(np.fromfile(f"{path}.part{len(pieces) + 1}", dtype=np.uint8))
            return np.concatenate(pieces)
        self._det = cv2.FaceDetectorYN.create(
            "onnx", read("face_detection_yunet_2023mar.onnx"), np.array([], np.uint8),
            (320, 320), DETECT_SCORE, 0.3, 5000)
        self._rec = cv2.FaceRecognizerSF.create(
            "onnx", read("face_recognition_sface_2021dec.onnx"), np.array([], np.uint8))

    def find(self, bgr, target=4000, min_score=DETECT_SCORE):
        """Find every face. The photo is resized so its long side is `target`."""
        h, w = bgr.shape[:2]
        k = target / max(h, w)
        interp = cv2.INTER_CUBIC if k > 1 else cv2.INTER_AREA
        big = cv2.resize(bgr, (round(w * k), round(h * k)), interpolation=interp)
        self._det.setInputSize((big.shape[1], big.shape[0]))
        self._det.setScoreThreshold(min_score)
        found = self._det.detect(big)[1]
        faces = []
        for f in ([] if found is None else found):
            pts = f[:14] / k
            sig = self._rec.feature(self._rec.alignCrop(bgr, pts.reshape(1, -1))).flatten()
            sig = sig / (np.linalg.norm(sig) + 1e-9)
            faces.append(Face(tuple(float(v) for v in pts[:4]), sig))
        return faces

    def find_one(self, bgr):
        """Faces in a headshot, best first: large and near the middle."""
        h, w = bgr.shape[:2]

        def rank(f):
            off = ((f.cx - w / 2) / w) ** 2 + ((f.cy - h / 2) / h) ** 2
            return -f.box[2] * f.box[3] * np.exp(-12 * off)
        for target in (640, 320, 1280):
            faces = self.find(bgr, target)
            if faces:
                return sorted(faces, key=rank)
        return []

    def find_group(self, bgr):
        """Every face in a group photo. A face missed at one size is often seen at another."""
        faces, worked = [], False
        for target in (4000, 2500, 1500):
            try:
                found = self.find(bgr, target)
            except (cv2.error, MemoryError):    # low on memory: rely on the smaller sizes
                if target == 1500 and not worked:
                    raise
                continue
            worked = True
            for f in found:
                if not any(abs(f.cx - g.cx) < .6 * max(f.box[2], g.box[2]) and
                           abs(f.cy - g.cy) < .6 * max(f.box[3], g.box[3]) for g in faces):
                    faces.append(f)
        return faces

    def face_at(self, bgr, x, y, size):
        """The face at a clicked spot. `size` is roughly how wide faces are there.

        Always returns a face: if none can be made out, a plain box to be named by hand.
        """
        for reach, score in ((2.2, .6), (3.5, .6), (1.6, .3), (2.8, .3)):
            r = size * reach
            x0, y0 = int(max(0, x - r)), int(max(0, y - r))
            crop = bgr[y0:int(y + r), x0:int(x + r)]
            if not crop.size:
                continue
            best = None
            for target in (320, 640):
                for f in self.find(crop, target, score):
                    bx, by, bw, bh = f.box
                    f.box = (bx + x0, by + y0, bw, bh)
                    off = max(abs(f.cx - x) / bw, abs(f.cy - y) / bh)
                    if off < .75 and .3 * size < bw < 3 * size and (best is None or off < best[0]):
                        best = (off, f)
            if best:
                return best[1]
        return Face((x - size / 2, y - size * .62, size, size * 1.24))

    def face_in_box(self, bgr, box):
        """The face in a box drawn by hand, or the box itself if none can be made out."""
        x, y, w, h = box
        f = self.face_at(bgr, x + w / 2, y + h / 2, w)
        return f if f.sig is not None else Face(tuple(box))

# ---------------------------------------------------------------- headshots

TITLES = ("President", "Sister", "Elder", "Brother")

SUFFIX = re.compile(r"(jr|sr|ii|iii|iv|md|m\.d|phd|ph\.d|esq)\.?", re.I)


def last_first(text):
    """'Doe, John' -> 'John Doe', and 'Doe, Elder John' -> 'Elder Doe'.

    'John Doe, Jr.' keeps its ending. Anything that does not look like one person's
    name written last name first is left alone.
    """
    parts = [p.strip() for p in text.split(",") if p.strip()]
    if len(parts) < 2 or any(c.isdigit() for c in text):
        return text
    endings = [p for p in parts[1:] if SUFFIX.fullmatch(p)]
    names = [parts[0]] + [p for p in parts[1:] if not SUFFIX.fullmatch(p)]
    if len(names) == 1:
        return " ".join(names + endings)
    last, first = names[0], names[1]
    if len(names) == 3 and len(names[2].strip(".")) == 1:       # 'Doe, John, B.'
        first += " " + names[2]
    elif len(names) > 2:
        return text
    title = re.compile(rf"\b({'|'.join(TITLES)})\b", re.I)
    if title.search(last) and title.search(first):               # two people: 'Elder Doe, Sister Smith'
        return text
    found = title.search(last) or title.search(first)
    if found:
        last = re.sub(r"\s+", " ", title.sub("", last)).strip()
        if last.isupper() and len(last) > 2:
            last = re.sub(r"[^\W\d_]+", lambda m: m[0].capitalize(), last)
        return " ".join([found[1].capitalize(), last] + endings) if last else text
    if last.isupper() and not first.isupper() and len(last) > 2:       # 'DOE, John'
        last = re.sub(r"[^\W\d_]+", lambda m: m[0].capitalize(), last)
    own = last.split()
    if len(own) > 1 and SUFFIX.fullmatch(own[-1]):                # 'Doe Jr., John'
        last, endings = " ".join(own[:-1]), [own[-1]] + endings
    return " ".join([first, last] + endings)


HAS_TITLE = re.compile(rf"({'|'.join(TITLES)}|Doctor|Dr|Mr|Mrs|Ms|Miss|Bishop|Professor|Prof|Reverend|Rev)\b\.?\s+\S", re.I)
SMALL_WORDS = ("de", "la", "las", "los", "del", "van", "von", "der", "den", "da", "dos", "di", "le", "st", "st.")


def last_name(name, printed=""):
    """The last name in 'John Doe'. If it was written 'Garcia Lopez, Juan', both words are kept."""
    words = name.split()
    while len(words) > 1 and SUFFIX.fullmatch(words[-1]):
        words.pop()
    if "," in printed:
        lead = re.sub(r"^\W*\d+[.):]?\s*", "", printed.split(",")[0].replace("_", " ")).split()
        while len(lead) > 1 and SUFFIX.fullmatch(lead[-1]):
            lead.pop()
        if 0 < len(lead) < len(words) and [w.lower() for w in words[-len(lead):]] == [w.lower() for w in lead]:
            return " ".join(words[-len(lead):])
    i = len(words) - 1
    while i > 1 and words[i - 1].lower() in SMALL_WORDS:
        i -= 1
    return " ".join(words[i:])


def with_titles(people):
    """people: (name, title or '', last name). Returns the new names, keeping everyone different.

    Two people who would both be 'Elder Doe' become 'Elder J. Doe' and 'Elder M. Doe',
    or keep their whole names if the initials match too.
    """
    ways = [[n] * 3 if not t else [f"{t} {last}", f"{t} {n[0].upper()}. {last}", f"{t} {n}"] for n, t, last in people]
    level = [0] * len(people)
    for step in (1, 2):
        now = [w[k].lower() for w, k in zip(ways, level)]
        level = [step if now.count(n) > 1 else k for n, k in zip(now, level)]
    return [w[k] for w, k in zip(ways, level)]


def tidy_name(text):
    return last_first(re.sub(r"\s+", " ", text).strip())


def name_from_file(filename):
    """'Elder Doe (2).jpg' -> 'Elder Doe', and 'Doe, John.jpg' -> 'John Doe'"""
    stem = os.path.splitext(filename)[0]
    stem = re.sub(r"\s*\([^)]*\)\s*$", "", stem)
    return tidy_name(stem.replace("_", " "))


SAME_LOOK = .92     # closer than this to a saved picture teaches nothing new
LOOKS = 12          # learned pictures kept for each person


class Roster:
    """Named headshots in a folder, with their signatures remembered."""

    def __init__(self, folder):
        self.folder = folder
        self.names = []       # one per signature; a name may repeat
        self.pictures = []    # the file each signature came from
        self.sigs = np.zeros((0, 128), np.float32)
        self.warnings = []

    @property
    def people(self):
        return sorted(set(self.names), key=str.lower)

    def load(self, engine, progress=None):
        os.makedirs(self.folder, exist_ok=True)
        cache_path = os.path.join(self.folder, "face-signatures.json")
        try:
            with open(cache_path, encoding="utf-8") as fh:
                cache = json.load(fh)
        except (OSError, ValueError):
            cache = {}
        files = sorted(f for f in os.listdir(self.folder) if f.lower().endswith(IMAGE_TYPES))
        fresh, names, sigs, pictures, self.warnings = {}, [], [], [], []
        for i, f in enumerate(files):
            if progress:
                progress(i + 1, len(files))
            path = os.path.join(self.folder, f)
            st = os.stat(path)
            stamp = [st.st_size, int(st.st_mtime)]
            entry = cache.get(f)
            if not entry or entry.get("stamp") != stamp:
                try:
                    faces = engine.find_one(to_bgr(load_image(path)))
                except Exception as e:
                    self.warnings.append(f"{f}: could not be opened ({e})")
                    continue
                entry = {"stamp": stamp, "count": len(faces),
                         "sig": [round(float(v), 6) for v in faces[0].sig] if faces else None}
            fresh[f] = entry
            if entry["sig"] is None:
                self.warnings.append(f"{f}: no face found")
                continue
            if entry["count"] > 1 and "(from " not in f:
                self.warnings.append(f"{f}: {entry['count']} faces found, used the main one")
            names.append(name_from_file(f))
            sigs.append(entry["sig"])
            pictures.append(f)
        self.names, self.pictures = names, pictures
        self.sigs = np.array(sigs, np.float32).reshape(-1, 128)
        with open(cache_path, "w", encoding="utf-8") as fh:
            json.dump(fresh, fh)

    def likeness(self, name, sig):
        """How much a face looks like the person saved under this name. None if there is no such person."""
        rows = [i for i, n in enumerate(self.names) if n.lower() == name.lower()]
        return float((self.sigs[rows] @ np.asarray(sig, np.float32)).max()) if rows else None

    def files(self):
        """Every person and their picture files, the clearest kind first."""
        out = {}
        try:
            listed = sorted(os.listdir(self.folder))
        except OSError:
            return out
        for f in listed:
            if f.lower().endswith(IMAGE_TYPES):
                out.setdefault(name_from_file(f), []).append(f)
        for fs in out.values():
            fs.sort(key=lambda f: "(from " in f and "(from import)" not in f)
        return dict(sorted(out.items(), key=lambda p: p[0].lower()))

    def rename(self, old, new):
        new = re.sub(r'[<>:"/\\|?*()_]', "", new).strip(" .")
        if not new:
            return
        for f in self.files().get(old, []):
            stem, ext = os.path.splitext(f)
            extra = re.search(r"\s*\([^)]*\)\s*$", stem)
            target, n = new + (extra.group() if extra else "") + ext, 2
            while target.lower() != f.lower() and os.path.exists(os.path.join(self.folder, target)):
                target, n = f"{new} ({n}){ext}", n + 1          # never write over another picture
            os.rename(os.path.join(self.folder, f), os.path.join(self.folder, target))

    def remove(self, name):
        for f in self.files().get(name, []):
            os.remove(os.path.join(self.folder, f))

    def find(self, name):
        """The way a name is written in the catalog, or None."""
        return next((n for n in self.names if n.lower() == name.lower()), None)

    def add(self, photo, face, tag):
        """Learn how someone looks now, from a face in a group photo. Returns the new file, or None."""
        safe = re.sub(r'[<>:"/\\|?*]', "", face.name).strip(" .")
        if not safe or face.sig is None or (self.likeness(face.name, face.sig) or 0) > SAME_LOOK:
            return None
        x, y, w, h = face.box
        m = max(w, h) * .4
        crop = photo.crop((int(max(0, x - m)), int(max(0, y - m)),
                           int(min(photo.width, x + w + m)), int(min(photo.height, y + h + m))))
        file, n = f"{safe} (from {tag}).png", 2
        while os.path.exists(os.path.join(self.folder, file)):
            file, n = f"{safe} (from {tag} {n}).png", n + 1
        crop.save(os.path.join(self.folder, file))
        self.sigs = np.vstack([self.sigs, np.asarray(face.sig, np.float32)[None]])
        self.pictures.append(file)
        self.names.append(name_from_file(file))
        self._thin(self.names[-1], file)
        return file

    def _thin(self, name, newest):
        """Keep a varied set of looks, old and new: drop the learned picture most like another one.
        Headshots a person added themselves are never dropped."""
        mine = [i for i, n in enumerate(self.names) if n == name]
        learned = [i for i in mine if "(from " in self.pictures[i] and "(from import)" not in self.pictures[i]]
        if len(learned) > LOOKS:
            alike = lambda i: max(float(self.sigs[i] @ self.sigs[j]) for j in mine if j != i)
            self.forget(self.pictures[max((i for i in learned if self.pictures[i] != newest), key=alike)])

    def forget(self, file):
        """Take back one learned picture."""
        if file in self.pictures:
            i = self.pictures.index(file)
            self.names, self.pictures = self.names[:i] + self.names[i + 1:], self.pictures[:i] + self.pictures[i + 1:]
            self.sigs = np.delete(self.sigs, i, axis=0)
        try:
            os.remove(os.path.join(self.folder, file))
        except FileNotFoundError:
            pass


# ---------------------------------------------------------------- matching

def assign(cost):
    """Best one-to-one pairing (Hungarian method). Needs rows <= columns."""
    n, m = cost.shape
    u, v = np.zeros(n + 1), np.zeros(m + 1)
    p, way = np.zeros(m + 1, int), np.zeros(m + 1, int)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = np.full(m + 1, np.inf)
        used = np.zeros(m + 1, bool)
        while True:
            used[j0] = True
            i0 = p[j0]
            cur = np.full(m + 1, np.inf)
            cur[1:] = cost[i0 - 1] - u[i0] - v[1:]
            better = ~used & (cur < minv)
            minv[better] = cur[better]
            way[better] = j0
            j1 = int(np.argmin(np.where(used, np.inf, minv)))
            delta = minv[j1]
            u[p[used]] += delta
            v[used] -= delta
            minv[~used] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while j0:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
    out = np.full(n, -1)
    for j in range(1, m + 1):
        if p[j]:
            out[p[j] - 1] = j - 1
    return out


def least(people):
    """The lowest score worth offering as a guess. In a big catalog somebody always looks a
    little like a stranger, so the bar rises with the number of people."""
    return min(.47, max(MAYBE, MAYBE + .033 * math.log(max(1, people) / 60)))


def match(faces, roster):
    """Give each face its best name, using every person at most once."""
    people = roster.people
    known = [f for f in faces if f.sig is not None]
    for f in faces:
        f.name, f.score, f.guesses, f.sure = "", 0.0, [], False
    if not people or not known:
        return
    raw = np.array([f.sig for f in known]) @ roster.sigs.T
    index = {p: i for i, p in enumerate(people)}
    sim = np.full((len(known), len(people)), -1.0)
    for col, name in enumerate(roster.names):
        i = index[name]
        sim[:, i] = np.maximum(sim[:, i], raw[:, col])
    # Extra blank columns let a face stay unknown instead of taking a bad match.
    cost = np.hstack([-sim, np.full((len(known), len(known)), -least(len(people)))])
    for r, c in enumerate(assign(cost)):
        f = known[r]
        f.guesses = [(people[i], float(sim[r, i])) for i in np.argsort(-sim[r])[:6]]
        if c < len(people):
            f.name, f.score = people[c], float(sim[r, c])
            others = np.delete(sim[r], c)
            lead = f.score - (others.max() if len(others) else 0)
            f.sure = f.score >= SURE and lead >= SURE_LEAD


# ---------------------------------------------------------------- rows

# Measured on real group photos: shoulders keep people in one row about 3 face
# widths apart, and hardly ever closer than 2.4.
SHOULDERS = 2.4
ROW_COST = 20.0     # how much evidence an extra row needs in a big group
LOOSE = .32         # usual height difference within a row, in heads
CLASH = 4.0         # cost of two bodies in one place
COVER = 3.0         # cost of putting someone behind a person they block


def assign_rows(faces, count=None, max_rows=16):
    """Set .row on each face, 0 = front. `count` forces the number of rows.

    Uses three clues together:
    - bodies: two people whose shoulders would collide are not in the same row
    - overlap: someone whose head covers another person's chest is in front
    - lines: each row follows a gentle curve, measured in heads, not pixels,
      because people further back look smaller and closer together
    """
    n = len(faces)
    if n == 0:
        return 0
    if n == 1:
        faces[0].row = 0
        return 1
    x = np.array([f.cx for f in faces])
    y = np.array([f.cy for f in faces])
    wide = np.array([f.box[2] for f in faces])
    size = np.array([f.box[3] for f in faces])
    # Typical head size at each height, ignoring odd ones out.
    keep = np.ones(n, bool)
    b, a = 0.0, float(np.median(size))
    if n >= 6 and np.ptp(y) > np.median(size):
        for _ in range(3):
            b, a = np.polyfit(y[keep], size[keep], 1)
            err = np.abs(size - (a + b * y))
            keep = err <= 2.5 * np.median(err) + 1e-6
    floor = np.percentile(size, 10)
    scale = np.maximum(a + b * y, floor)
    grid = np.linspace(y.min(), y.max(), 400)
    gs = np.maximum(a + b * grid, floor)
    # up = height above the lowest face, counted in heads
    up = np.concatenate([[0], np.cumsum(np.diff(grid) / ((gs[1:] + gs[:-1]) / 2))])
    up = np.interp(y, grid, up)
    up = up.max() - up
    side = (x - np.median(x)) / max(1.0, np.ptp(x) / 2)

    face_w = scale * float(np.median(wide / size))
    gap = np.abs(x[:, None] - x[None]) / ((face_w[:, None] + face_w[None]) / 2)
    np.fill_diagonal(gap, 99)
    # Cost of putting two people in one row, by how much their bodies collide.
    clash = CLASH * np.clip((SHOULDERS - gap) / .8, 0, 1.5) ** 1.5
    # covers[i, j]: i's head is on j's chest, so i is in front of j.
    drop = up[None] - up[:, None]
    covers = (gap < 1.3) & (drop > .45) & (drop < 2.6)

    limit = min(max_rows, n)
    if count:
        options = [min(max(1, count), limit)]
    else:
        first = _slice_rows(up, clash, limit, None).max() + 1
        options = [r for r in range(first - 2, first + 3) if 1 <= r <= limit]
    best = (np.inf, None)
    for rows in options:
        for start in _starts(up, side, clash, limit, rows):
            cost, labels = _settle(start, rows, up, side, clash, covers, bool(count))
            if cost < best[0]:
                best = (cost, labels)
    used = np.unique(best[1])
    for f, r in zip(faces, best[1]):
        f.row = int(np.searchsorted(used, r))
    return len(used)


def _few(n):
    """Rows shorter than this are unusual: 5 in a big group, fewer in a small one."""
    return min(5, n / 6)


def _starts(up, side, clash, limit, rows):
    """A few first guesses, for rows that are level, bowed or tilted."""
    seen = []
    for bend, tilt in ((0, 0), (.5, 0), (-.5, 0), (0, .4), (0, -.4), (.5, .4), (.5, -.4)):
        labels = _slice_rows(up - bend * side ** 2 - tilt * side, clash, limit, rows)
        if not any((labels == s).all() for s in seen):
            seen.append(labels)
    return seen


def _slice_rows(up, clash, limit, rows):
    """Cut faces sorted by height into rows, avoiding colliding bodies."""
    n = len(up)
    order = np.argsort(up)
    d = up[order]
    pair = np.triu(np.minimum(clash[order][:, order], 8))
    csum = np.cumsum(pair, axis=0)
    c1, c2 = np.concatenate([[0], np.cumsum(d)]), np.concatenate([[0], np.cumsum(d * d)])
    seg = np.full((n, n + 1), np.inf)
    for i in range(n):
        j = np.arange(i + 1, n + 1)
        m = j - i
        spread = (c2[j] - c2[i]) - (c1[j] - c1[i]) ** 2 / m
        cols = j - 1
        per = csum[cols, cols] - (csum[i - 1, cols] if i else 0)
        seg[i, j] = spread / (2 * .25 ** 2) + np.cumsum(per) + (4 * np.maximum(0, _few(n) - m) if i else 0)
    f = np.full((limit + 1, n + 1), np.inf)
    back = np.zeros((limit + 1, n + 1), int)
    f[0, 0] = 0
    for k in range(1, limit + 1):
        t = f[k - 1][:n, None] + seg
        back[k] = np.argmin(t, axis=0)
        f[k] = np.min(t, axis=0) + 5
    k = rows or int(np.argmin(f[:, n]))
    lab, j = np.zeros(n, int), n
    for r in range(k, 0, -1):
        i = back[r, j]
        lab[i:j] = r - 1
        j = i
    out = np.zeros(n, int)
    out[order] = lab
    return out


def _curves(labels, rows, up, side):
    """Expected height of every row at every face: each row's own level, with a
    bend and tilt that may differ a little from the photo's overall shape."""
    n = len(up)
    shape = np.column_stack([side, side ** 2])
    level = np.zeros((n, rows))
    level[np.arange(n), labels] = 1
    ridge = np.diag([1e-6] * rows + [.5, .5])
    full = np.hstack([level, shape])
    common = np.linalg.solve(full.T @ full + ridge, full.T @ up)
    flat = up - shape @ common[rows:]
    out = np.full((n, rows), np.nan)
    for r in range(rows):
        m = labels == r
        if m.any():
            own = np.column_stack([np.ones(m.sum()), shape[m]])
            c = np.linalg.solve(own.T @ own + np.diag([1e-6, 2., 2.]), own.T @ flat[m])
            out[:, r] = c[0] + shape @ (common[rows:] + c[1:])
    return out


def _cost(labels, rows, fit, clash, covers, forced):
    n = len(labels)
    same = labels[:, None] == labels[None]
    wrong = covers & (labels[:, None] >= labels[None])     # the one in front must be in a nearer row
    sizes = np.bincount(labels, minlength=rows)
    total = fit[np.arange(n), labels].sum() + clash[same].sum() / 2 + COVER * wrong.sum()
    # A front row may be short: often just a couple sits there.
    total += 4 * np.maximum(0, _few(n) - sizes[1:][sizes[1:] > 0]).sum()
    if forced:
        total += 1000 * (sizes == 0).sum()
    return total + min(ROW_COST, .35 * n) * (sizes > 0).sum()


def _settle(labels, rows, up, side, clash, covers, forced):
    """Move people between neighbouring rows until nothing improves."""
    labels = labels.copy()
    n = len(labels)
    best = (np.inf, labels.copy())
    for _ in range(12):
        lines = _curves(labels, rows, up, side)
        miss = np.abs(np.where(np.isnan(lines), 1e3, up[:, None] - lines))
        # Past half a head, height counts less: tall and short people are normal.
        fit = np.where(miss < .5, miss ** 2 / (2 * LOOSE ** 2),
                       .125 / LOOSE ** 2 + (miss - .5) * .5 / LOOSE ** 2)
        cost = _cost(labels, rows, fit, clash, covers, forced)
        if cost >= best[0] - 1e-6:
            break
        best = (cost, labels.copy())
        for _ in range(4):
            moved = False
            for i in np.argsort(up):
                near = [r for r in range(max(0, labels[i] - 2), min(rows, labels[i] + 3))]
                scores = []
                for r in near:
                    bump = clash[i][labels == r].sum() - (clash[i][i] if labels[i] == r else 0)
                    front = (covers[:, i] & (labels >= r)).sum() + (covers[i] & (labels <= r)).sum()
                    left = (labels == r).sum() + (labels[i] != r)
                    scores.append(fit[i, r] + bump + COVER * front + (4 * max(0, _few(n) - left) if r else 0))
                r = near[int(np.argmin(scores))]
                if r != labels[i] and min(scores) < scores[near.index(labels[i])] - 1e-9:
                    if forced and (labels == labels[i]).sum() == 1:
                        continue
                    labels[i] = r
                    moved = True
            if not moved:
                break
    return best

def in_order(faces):
    """Front row to back row, each left to right."""
    return sorted(faces, key=lambda f: (f.row, f.cx))


# ---------------------------------------------------------------- names



def join_couples(names):
    """'President X', 'Sister X' side by side -> 'President and Sister X'"""
    out, i = [], 0
    while i < len(names):
        if i + 1 < len(names):
            t1, _, last1 = names[i].partition(" ")
            t2, _, last2 = names[i + 1].partition(" ")
            if (last1 and last1 == last2 and t1 != t2 and t1 in TITLES and t2 in TITLES
                    and "Sister" in (t1, t2)):
                out.append(f"{t1} and {t2} {last1}")
                i += 2
                continue
        out.append(names[i])
        i += 1
    return out


def split_names(text):
    """Pasted list of names -> one entry per person, couples separated."""
    out = []
    for part in re.split(r"[,\n;]+", text):
        part = re.sub(r"\s+", " ", part).strip()
        if not part:
            continue
        m = re.match(rf"({'|'.join(TITLES)}) and ({'|'.join(TITLES)}) (.+)$", part)
        out += [f"{m[1]} {m[3]}", f"{m[2]} {m[3]}"] if m else [part]
    return out


# ---------------------------------------------------------------- finished page

PAGE = (3300, 2550)     # US Letter, landscape, 300 dpi
RED = (192, 0, 0)


@lru_cache(maxsize=None)
def _font_name():
    """The first of these fonts this computer has: Windows names, then Mac, then Linux."""
    for name in ("cambriab.ttf", "georgiab.ttf", "timesbd.ttf", "arialbd.ttf",
                 "Georgia Bold.ttf", "Times New Roman Bold.ttf", "Arial Bold.ttf",
                 "NotoSerif-Bold.ttf", "LiberationSerif-Bold.ttf", "DejaVuSerif-Bold.ttf", "DejaVuSans-Bold.ttf"):
        try:
            ImageFont.truetype(name, 20)
            return name
        except OSError:
            pass
    return None


def _font(size):
    name = _font_name()
    return ImageFont.truetype(name, size) if name else ImageFont.load_default(size)


def _wrap(names, font, width):
    """Fill lines without splitting a name across two lines."""
    lines, line = [], ""
    for i, n in enumerate(names):
        piece = n + ("," if i < len(names) - 1 else "")
        trial = f"{line} {piece}" if line else piece
        if line and font.getlength(trial) > width:
            lines.append(line)
            line = piece
        else:
            line = trial
    return lines + [line] if line else lines


def trim(photo, faces):
    """Cut empty ceiling and floor, keeping full width and every face."""
    height = round(photo.width / 1.73)
    if not faces or height >= photo.height:
        return photo
    first = min(faces, key=lambda f: f.box[1])
    last = max(f.box[1] + 2 * f.box[3] for f in faces)
    top = max(0, round(first.box[1] - 2.5 * first.box[3]))
    height = max(height, round(last - top))
    top = max(0, min(top, photo.height - height))
    return photo.crop((0, top, photo.width, min(photo.height, top + height)))


def make_page(photo, titles, names):
    """The finished page: red border, photo, titles, names front to back."""
    page = Image.new("RGB", PAGE, "white")
    draw = ImageDraw.Draw(page)
    W, H = PAGE
    draw.rectangle((75, 75, W - 76, H - 76), outline=RED, width=19)
    left, right, top, bottom = 150, W - 150, 145, H - 130
    titles = [t for t in titles if t.strip()]

    # Largest text that still leaves the photo a good share of the page.
    for size in range(46, 17, -1):
        body = _font(size)
        lines = _wrap(names, body, right - left)
        body_h = round(size * 1.36)
        for tsize in (82, 74, 66, 58):
            text_h = len(titles) * round(tsize * 1.3) + body_h * (len(lines) + 2) + 40
            photo_h = bottom - top - text_h
            if photo_h >= 980:
                break
        if photo_h >= 980:
            break
    photo_h = max(300, min(photo_h, 1250))
    k = min((right - left) / photo.width, photo_h / photo.height)
    small = photo.resize((round(photo.width * k), round(photo.height * k)), Image.LANCZOS)
    page.paste(small, ((W - small.width) // 2, top))

    y = top + small.height + 30
    tfont = _font(tsize)
    for t in titles:
        f, s = tfont, tsize
        while f.getlength(t) > right - left and s > 20:
            s -= 2
            f = _font(s)
        draw.text((W / 2, y), t, font=f, fill="black", anchor="ma")
        y += round(tsize * 1.3)
    draw.text((left, y), "Front to Back, L to R", font=body, fill="black")
    y += body_h * 2
    for line in lines:
        draw.text((left, y), line, font=body, fill="black")
        y += body_h
    return page
