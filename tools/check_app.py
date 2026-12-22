"""Use the app the way a person would, and stop with an error if anything is wrong.

Usage: python tools/check_app.py <folder with app.py> <empty folder for results> <photo with one clear face>
"""
import os
import sys
import time
import tkinter as tk

app_folder, out, picture = (os.path.abspath(p) for p in sys.argv[1:4])
sys.path.insert(0, app_folder)
import app  # noqa: E402  (it also finds the add-ons)
from PIL import Image, ImageGrab, ImageOps  # noqa: E402

core, ui = app.core, app.ui
os.makedirs(out, exist_ok=True)
said, errors, opened = [], [], []
app.messagebox.showinfo = app.messagebox.showwarning = app.messagebox.showerror = lambda t, m, **k: said.append(m)
app.messagebox.askyesno = lambda t, m, **k: (said.append(m), True)[1]
app.messagebox.askyesnocancel = app.messagebox.askyesno
app.open_file = opened.append

root = tk.Tk() if ui.WINDOWS else tk.Tk(className=app.APP_ID)
A = app.App(root, os.path.join(out, "home"))
root.report_callback_exception = lambda *a: errors.append(repr(a[1]))
app.set_icon(root)


def wait(seconds=0.0):
    end, stop = time.time() + seconds, time.time() + 120
    root.update()
    while A.busy or time.time() < end:
        assert time.time() < stop, "took too long"
        root.update()
        time.sleep(.02)


def shot(name):
    root.lift()
    wait(.8)
    try:
        ImageGrab.grab().save(os.path.join(out, name + ".png"))
    except Exception as e:      # a picture is nice to have; the checks below matter more
        print("no picture:", e)


def drawn(widget, what):
    """Fails if part of the window is blank. (Macs can leave a panel empty while the app thinks it is there.)"""
    root.lift()
    wait(.8)
    try:
        screen = ImageGrab.grab().convert("L")
    except Exception as e:
        print("could not look at", what, e)
        return
    k = screen.width / root.winfo_screenwidth()
    x, y = widget.winfo_rootx(), widget.winfo_rooty()
    part = screen.crop(tuple(round(v * k) for v in (x, y, x + widget.winfo_width(), y + widget.winfo_height())))
    dark = sum(part.histogram()[:110])
    print(f"{what}: {dark} dark dots")
    if dark < 150:
        screen.save(os.path.join(out, f"BLANK {what}.png"))
        errors.append(f"{what} is blank")


wait()
assert not A.roster.people and not A.faces, "the app should start empty"
print("fonts:", ui.face(10), core._font_name(), "| zoom:", ui.px(100))
shot("1 home")

one = Image.open(picture).convert("RGB")
group = Image.new("RGB", (one.width * 3, one.height + 160), "#7d8a99")
for i, turn in enumerate((one, ImageOps.mirror(one), one)):
    group.paste(turn, (i * one.width, 160 if i != 1 else 0))
path = os.path.join(out, "GROUP.JPG")
group.save(path, "JPEG", quality=95)
A.load_photo(path)
wait(.5)
assert len(A.faces) == 3, f"should find 3 faces, found {len(A.faces)}"
if A.asking:
    assert A.asking.top.winfo_viewable()
    shot("2 who is this")
    A.asking.close()
for i, f in enumerate(core.in_order(A.faces)):
    A.set_name(f, f"Test Person {'ABC'[i]}")
wait()
A.set_step("names")
drawn(A.panels["names"], "names panel, chosen twice")
for a, b in (("rows", "names"), ("finish", "names"), ("names", "rows"), ("finish", "rows"), ("rows", "finish")):
    A.set_step(a)
    wait(.2)
    A.set_step(b)
    drawn(A.panels[b], f"{b} panel after {a}")
    if b != "finish":
        drawn(A.list, f"list of people after {a}, in {b}")
A.set_step("names")
A.open_catalog()
drawn(A.catalog.page, "catalog")
A._switch("editor")
drawn(A.panels["names"], "names panel after the catalog")
drawn(A.list, "list of people after the catalog")
shot("3 names")

canvas = A.canvas
for turn in (("<MouseWheel>",) if ui.WINDOWS or ui.MAC else ("<Button-4>",)):
    before = A.zoom
    canvas.event_generate(turn, x=100, y=100, **({"delta": 120} if turn == "<MouseWheel>" else {}))
    root.update()
    assert A.zoom > before, "the wheel should zoom in"
A.fit()
clicked = []
probe = tk.Canvas(root)
ui.on_right_click(probe, clicked.append)
assert "<Button-3>" in probe.bind() and (not ui.MAC or "<Button-2>" in probe.bind())

A.set_step("rows")
shot("4 rows")
A.set_step("finish")
A.titles[0].set("Test Group")
wait(.5)
shot("5 finish")
A.next_step()
review = A.reviewing
assert review, "it should check each person before saving"
shot("6 check")
drawn(review.ask, "yes and no buttons")
review.yes()
drawn(review.ask, "yes and no buttons, second person")
review.no()
drawn(review.fix, "who is it")
review.undo()
drawn(review.ask, "yes and no buttons, after going back")
for _ in range(3):
    review.yes()
wait(.5)
made = sorted(os.listdir(A.done))
assert [n for n in made if n.endswith(".pdf")] and [n for n in made if n.endswith(".jpg")] and opened, (made, opened)
listed = open(os.path.join(A.done, next(n for n in made if n.endswith(".txt"))), encoding="utf-8-sig").read()
assert all(f"Test Person {c}" in listed for c in "ABC"), listed

box, var = tk.Entry(root), tk.StringVar()
box.config(textvariable=var)
box.pack()
hints = ui.Suggest(box, var, lambda: ["Test Person A", "Someone Else"], lambda: None)
var.set("test")
hints.show()
root.update()
assert hints.top is not None and hints.list.size() == 1
hints.hide()

heads = os.path.join(out, "Doe, John.png")
Image.open(picture).convert("RGB").save(heads)
got, problems = app.importer.read_files(A.engine, [heads])
assert [f.name for f in got] == ["John Doe"] and not problems, (got, problems)

more = [os.path.join(out, n + ".png") for n in ("Garcia Lopez, Juan", "Doe, Mary", "Ann Lee", "Elder Fox")]
for p in more:
    Image.open(heads).save(p)
A.import_files([heads] + more)
wait(.3)
W = A.importing
assert W.values() == ["John Doe", "Juan Garcia Lopez", "Mary Doe", "Ann Lee", "Elder Fox"], W.values()
W.save()
T = W.titling
assert "titles" in said[-1] and len(T.which) == 4, "people who have a title already are not asked about"
drawn(T.top, "titles")
shot("8 titles")
T.pick("Doctor")
T.undo()
T.pick("Elder")
assert T.buttons["Elder"].text == "Elder Garcia Lopez", T.buttons["Elder"].text
T.other.set("Coach")
T.pick_other()
drawn(T.top, "titles, third person")
T.pick("Elder")
T.pick("")
assert [v.get() for v in W.names] == ["Elder J. Doe", "Coach Garcia Lopez", "Elder M. Doe", "Ann Lee", "Elder Fox"]
wait(.3)
assert not W.top.winfo_exists()
assert {"Elder J. Doe", "Coach Garcia Lopez", "Elder M. Doe", "Ann Lee", "Elder Fox"} <= set(A.roster.people), A.roster.people

A.import_files([heads])
wait(.3)
W = A.importing
app.messagebox.askyesnocancel = lambda t, m, **k: None
W.save()
assert W.top.winfo_exists() and "John Doe" not in A.roster.people, "Cancel should go back without saving"
app.messagebox.askyesnocancel = lambda t, m, **k: False
W.save()
wait(.3)
assert "John Doe" in A.roster.people, "No should save the names as they are"

A.help()
wait(.3)
shot("7 help")
desk = os.path.join(out, "desk")
os.makedirs(desk, exist_ok=True)
assert app.desktop_shortcut(desk), "the Desktop icon could not be made"
print("desktop icon:", os.listdir(desk))
if not ui.WINDOWS and not ui.MAC:
    print(open(os.path.join(desk, "group-photo-namer.desktop")).read())
print("documents folder:", app.documents() and "found")
assert not errors and not [m for m in said if "went wrong" in m], (errors, said)
root.destroy()
print("ALL OK")
