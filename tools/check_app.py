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
for _ in range(3):
    review.yes()
wait(.5)
made = sorted(os.listdir(A.done))
assert [n for n in made if n.endswith(".pdf")] and [n for n in made if n.endswith(".jpg")] and opened, (made, opened)
listed = open(os.path.join(A.done, next(n for n in made if n.endswith(".txt"))), encoding="utf-8-sig").read()
assert all(f"Test Person {c}" in listed for c in "ABC"), listed

field = A.canvas.master
box, var = tk.Entry(root), tk.StringVar()
box.config(textvariable=var)
box.pack()
hints = ui.Suggest(box, var, lambda: ["Test Person A", "Someone Else"], lambda: None)
var.set("test")
hints.show()
root.update()
assert hints.top is not None and hints.list.size() == 1
hints.hide()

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
