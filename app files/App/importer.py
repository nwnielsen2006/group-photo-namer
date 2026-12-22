"""Read headshots and names out of PDFs and pictures. Runs only on this computer."""
import os
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

import core

SCALE = 300 / 72
TITLE = re.compile(r"\b(President|Sister|Elder|Brother)\b", re.I)
NOT_NAMES = re.compile(
    r"\b(mission|missionary|missionaries|zone|district|area|page|phone|email|birth|born|arriv\w*|"
    r"depart\w*|release\w*|companion\w*|leader|trainer|trainee|assistants?|assigned|language|"
    r"transfer|roster|directory|church|conference|apartment|address|street|name|photo|"
    r"january|february|march|april|june|july|august|september|october|november|december)\b", re.I)


@dataclass(eq=False)
class Found:
    image: object          # the cropped headshot
    name: str = ""
    full: str = ""         # the text as it was printed
    where: str = ""


@dataclass(eq=False)
class Line:
    text: str
    box: tuple             # left, top, right, bottom in picture pixels


def clean_name(text):
    """'Doe, Elder John' or 'Elder Doe, John' -> 'Elder Doe'"""
    text = unicodedata.normalize("NFC", text)
    text = re.sub(r"\([^)]*\)", " ", text)
    text = re.sub(r"^\s*(name\s*:|\d+[.):]?)\s*", "", text, flags=re.I)
    text = re.sub(r"\s+", " ", text).strip(" .,;:-|*\u2022")
    title = TITLE.search(text)
    if "," in text:
        last, rest = (p.strip() for p in text.split(",", 1))
        if title:
            t = title[1].capitalize()
            last = re.sub(r"\s+", " ", TITLE.sub("", last)).strip()
            text = f"{t} {last}"
        else:
            text = f"{rest.replace(',', ' ')} {last}"
    letters = [c for c in text if c.isalpha()]
    if letters and all(c.isupper() for c in letters):
        text = re.sub(r"[^\W\d_]+", lambda m: m[0].capitalize(), text)
    elif title and text.startswith(title[0]):
        text = title[1].capitalize() + text[len(title[0]):]
    return re.sub(r"\s+", " ", text).strip()


def first_initial(full, name):
    """Initial of the given name, when the printed text shows one."""
    words = TITLE.sub(" ", full.split(",", 1)[1]).split() if "," in full else []
    return words[0][0].upper() if words and words[0][0].isalpha() else ""


def tell_apart(found):
    """Two people called 'Elder Doe' become 'Elder J. Doe' and so on."""
    counts = Counter(f.name for f in found if f.name)
    for f in found:
        if counts.get(f.name, 0) > 1:
            letter, (title, _, last) = first_initial(f.full, f.name), f.name.partition(" ")
            if letter and last and title in core.TITLES:
                f.name = f"{title} {letter}. {last}"


def name_strength(text):
    """2 = clearly a name, 1 = could be a name, 0 = not a name."""
    t = text.strip()
    if not t or len(t) > 60 or "@" in t or "://" in t:
        return 0
    if NOT_NAMES.search(t):
        return 0
    if sum(c.isdigit() for c in t) > 3:
        return 0
    words = re.findall(r"[^\W\d_][\w'\u2019.-]*", t)
    if not words or len(words) > 7:
        return 0
    if TITLE.search(t):
        return 2 if len(words) >= 2 else 0
    if sum(len(w) for w in words) < 3:
        return 0
    if not all(w[0].isupper() or w.lower() in ("de", "la", "del", "van", "von", "da", "dos", "der") for w in words):
        return 0
    return 2 if "," in t and len(words) >= 2 else 1


def _page_lines(page, conv):
    tp = page.get_textpage()
    pieces = []
    for i in range(tp.count_rects()):
        l, b, r, t = tp.get_rect(i)
        text = tp.get_text_bounded(l, b, r, t).replace("\r", " ").replace("\n", " ").strip()
        if text:
            (x0, y0), (x1, y1) = conv.to_bitmap(l, t), conv.to_bitmap(r, b)
            pieces.append(Line(text, (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))))
    # Join bits of one line that were stored separately (bold, accents).
    pieces.sort(key=lambda p: (p.box[1] + p.box[3], p.box[0]))
    lines = []
    for p in sorted(pieces, key=lambda p: p.box[0]):
        h = p.box[3] - p.box[1]
        for q in lines:
            qh = q.box[3] - q.box[1]
            same = abs((p.box[1] + p.box[3]) - (q.box[1] + q.box[3])) / 2 < .4 * max(h, qh)
            if same and -.5 * h < p.box[0] - q.box[2] < .6 * max(h, qh):
                gap = " " if p.box[0] - q.box[2] > .12 * h else ""
                q.text += gap + p.text
                q.box = (q.box[0], min(q.box[1], p.box[1]), max(q.box[2], p.box[2]), max(q.box[3], p.box[3]))
                break
        else:
            lines.append(p)
    # A title alone on its line belongs with the line under it.
    for a in list(lines):
        if TITLE.fullmatch(a.text.strip()):
            below = [b for b in lines if b is not a and 0 <= b.box[1] - a.box[1] < 3 * (a.box[3] - a.box[1])
                     and b.box[1] > a.box[1] + 2 and min(a.box[2], b.box[2]) > max(a.box[0], b.box[0])]
            if below:
                b = min(below, key=lambda q: q.box[1])
                if name_strength(b.text):
                    a.text += " " + b.text
                    a.box = (min(a.box[0], b.box[0]), a.box[1], max(a.box[2], b.box[2]), b.box[3])
                    lines.remove(b)
    return lines


def _page_images(page, conv, size):
    out = []
    try:
        for o in page.get_objects(filter=(pdfium_c.FPDF_PAGEOBJ_IMAGE,), max_depth=4):
            l, b, r, t = o.get_bounds()
            (x0, y0), (x1, y1) = conv.to_bitmap(l, t), conv.to_bitmap(r, b)
            box = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
            if (box[2] - box[0]) * (box[3] - box[1]) < .6 * size[0] * size[1]:
                out.append(box)
    except pdfium.PdfiumError:
        pass
    return out


def _faces(engine, bgr):
    """Look at two sizes, so tiny and page-filling headshots are both found."""
    faces = []
    for target in (3300, 1100):
        for f in engine.find(bgr, target):
            faces.append(f)
    # Biggest first; a smaller find inside a face is an eye or a mouth, not a person.
    faces.sort(key=lambda f: -f.box[2] * f.box[3])
    kept = []
    for f in faces:
        if not any(abs(f.cx - g.cx) < .6 * g.box[2] and abs(f.cy - g.cy) < .6 * g.box[3] for g in kept):
            kept.append(f)
    return kept


def _reading_order(items, key):
    """Top to bottom in rows, then left to right."""
    left = sorted(items, key=lambda i: key(i)[1])
    out = []
    while left:
        l, t, r, b = key(left[0])
        row = [i for i in left if (key(i)[1] + key(i)[3]) / 2 < b]
        row = row or [left[0]]
        out += sorted(row, key=lambda i: key(i)[0])
        left = [i for i in left if i not in row]
    return out


def _side_gap(side, spot, line):
    """Distance from a headshot to a line on one side of it, or None."""
    l, t, r, b = spot
    x0, y0, x1, y1 = line
    w, h = r - l, b - t
    across = min(r, x1) - max(l, x0)
    updown = min(b, y1) - max(t, y0)
    mid_x, mid_y = (x0 + x1) / 2, (y0 + y1) / 2
    if side in ("below", "above"):
        if across <= .3 * min(w, x1 - x0) or not l - .35 * w < mid_x < r + .35 * w and x0 < l - .2 * w:
            return None
        gap = y0 - b if side == "below" else t - y1
        return gap if -.35 * h < gap < 1.3 * h else None
    if updown <= 0:
        return None
    gap = x0 - r if side == "right" else l - x1
    # Among lines beside the photo, prefer the top ones: names come first.
    return gap + .25 * max(0, mid_y - t) if -.1 * w < gap < 3 * w else None


def pair_up(pages):
    """Pick the side the names are on for the whole file, then match them.

    pages: list of (spots, lines); returns one list of texts per page.
    """
    best = (-1, None)
    for side in ("below", "right", "above", "left"):
        total, answer = 0, []
        for spots, lines in pages:
            options = []
            for i, s in enumerate(spots):
                for j, ln in enumerate(lines):
                    strength = name_strength(ln.text)
                    if not strength:
                        continue
                    gap = _side_gap(side, s, ln.box)
                    if gap is not None:
                        size = max(1, s[3] - s[1])
                        options.append((gap / size + (0 if strength == 2 else 1.5), strength, i, j))
            texts, used = [""] * len(spots), set()
            for cost, strength, i, j in sorted(options):
                if texts[i] or j in used:
                    continue
                texts[i] = lines[j].text
                used.add(j)
                total += (1 if strength == 2 else .6) / (1 + .5 * max(0, cost))
            answer.append(texts)
        if total > best[0] + 1e-6:
            best = (total, answer)
    return best[1]


def read_pdf(engine, path, say=lambda text: None):
    short = os.path.basename(path)
    try:
        pdf = pdfium.PdfDocument(path)
    except pdfium.PdfiumError as e:
        reason = "it needs a password" if "assword" in str(e) else "it may be damaged"
        raise ValueError(f"{short} could not be opened: {reason}.")
    pages, crops = [], []
    try:
        for n in range(len(pdf)):
            say(f"{short}: page {n + 1} of {len(pdf)}")
            page = pdf[n]
            scale = min(SCALE, 6000 / max(page.get_size()))
            bitmap = page.render(scale=scale)
            conv = bitmap.get_posconv(page)
            picture = bitmap.to_pil().convert("RGB")
            faces = _faces(engine, core.to_bgr(picture))
            images = _page_images(page, conv, picture.size)
            # In one headshot, ignore anything tiny next to the main face.
            for b in images:
                group = [f for f in faces if b[0] <= f.cx <= b[2] and b[1] <= f.cy <= b[3]]
                if group:
                    big = max(f.box[2] for f in group)
                    faces = [f for f in faces if f not in group or f.box[2] > .35 * big]
            spots = []
            for f in faces:
                x, y, w, h = f.box
                around = [b for b in images if b[0] - 2 <= f.cx <= b[2] + 2 and b[1] - 2 <= f.cy <= b[3] + 2]
                spot = min(around, key=lambda b: (b[2] - b[0]) * (b[3] - b[1])) if around else None
                inside = [g for g in faces if spot and spot[0] <= g.cx <= spot[2] and spot[1] <= g.cy <= spot[3]]
                if spot is None or len(inside) > 1:
                    spot = (x - .35 * w, y - .35 * h, x + 1.35 * w, y + 1.45 * h)
                    limits = (0, 0, *picture.size)
                else:
                    limits = spot
                m = .55 * max(w, h)
                crop = (max(limits[0], x - m), max(limits[1], y - m),
                        min(limits[2], x + w + m), min(limits[3], y + h + m))
                spots.append((spot, picture.crop(tuple(round(v) for v in crop))))
            spots = _reading_order(spots, lambda s: s[0])
            pages.append(([s for s, _ in spots], _page_lines(page, conv)))
            crops.append([c for _, c in spots])
    finally:
        pdf.close()
    found = []
    for n, (texts, pics) in enumerate(zip(pair_up(pages) or [], crops)):
        for text, pic in zip(texts, pics):
            found.append(Found(pic, clean_name(text), text, f"{short}, page {n + 1}"))
    return found


def read_picture(engine, path):
    short = os.path.basename(path)
    try:
        photo = core.load_image(path)
    except Exception:
        raise ValueError(f"{short} could not be opened as a picture.")
    bgr = core.to_bgr(photo)
    faces = _faces(engine, bgr) or engine.find_one(bgr)
    if len(faces) < 4:          # a headshot, perhaps with someone in the background
        faces = engine.find_one(bgr)[:1] or faces[:1]
    faces = _reading_order(faces, lambda f: (f.box[0], f.box[1], f.box[0] + f.box[2], f.box[1] + f.box[3]))
    out = []
    for f in faces:
        x, y, w, h = f.box
        m = .55 * max(w, h)
        crop = photo.crop((round(max(0, x - m)), round(max(0, y - m)),
                           round(min(photo.width, x + w + m)), round(min(photo.height, y + h + m))))
        guess = core.name_from_file(short) if len(faces) == 1 else ""
        out.append(Found(crop, guess if name_strength(guess) else "", guess, short))
    return out


def read_files(engine, paths, say=lambda text: None):
    """Everything found in the chosen files, plus a list of problems."""
    found, problems = [], []
    for path in paths:
        say(f"Reading {os.path.basename(path)}")
        try:
            if path.lower().endswith(".pdf"):
                got = read_pdf(engine, path, say)
            else:
                got = read_picture(engine, path)
        except ValueError as e:
            problems.append(str(e))
            continue
        if not got:
            problems.append(f"{os.path.basename(path)}: no faces found")
        elif path.lower().endswith(".pdf") and not any(g.name for g in got):
            problems.append(f"{os.path.basename(path)}: the faces were found, but no names could be read. It may be "
                            "a scan. You can type the names, or use 'Fill names from a list'.")
        found += got
    tell_apart(found)
    return found, problems


def save_all(folder, people):
    """Save (name, picture) pairs. A newer import replaces the older one only."""
    os.makedirs(folder, exist_ok=True)
    for name, picture in people:
        safe = re.sub(r'[<>:"/\\|?*]', "", name).strip(" .")
        if picture.width > 900 or picture.height > 900:
            picture = picture.copy()
            picture.thumbnail((900, 900))
        picture.save(os.path.join(folder, f"{safe} (from import).png"))
