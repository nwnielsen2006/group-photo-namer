"""Group Photo Namer: the window."""
import ctypes
import json
import os
import queue
import re
import shlex
import subprocess
import sys
import threading
import tkinter as tk
import traceback
from collections import Counter
from datetime import date
from tkinter import filedialog, messagebox, ttk

# The finished app keeps its add-ons beside it and uses the Python installed on the computer.
_packages = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Packages")
if os.path.isdir(_packages):
    sys.path.insert(0, _packages)

import numpy as np
from PIL import Image, ImageDraw, ImageOps, ImageTk

import core
import importer
import projects
import ui
from ui import px

APP = "Group Photo Namer"
APP_ID = "GroupPhotoNamer"
ROW_COLORS = ("#ff6b6b", "#51cf66", "#4dabf7", "#ffd43b", "#e599f7", "#3bc9db")
CHECKED, GUESSED, NOBODY = "#40c979", "#ffc94d", "#ff8a80"
DIFFERENT = .45            # below this, two faces may not be the same person, so ask
DESK = "#eceef3"          # the quiet grey behind the photo


def packaged_folder():
    """The folder a person sees, when running as the finished app; otherwise None.

    Layout: <folder>/Group Photo Namer.bat and <folder>/app files/App/app.py
    """
    here = os.path.dirname(os.path.abspath(__file__))
    files = os.path.dirname(here)
    if os.path.basename(here) == "App" and os.path.basename(files) == "app files":
        return os.path.dirname(files)
    return None


def documents():
    """The real Documents folder, even when OneDrive has moved it."""
    try:
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:
            return buf.value
    except (AttributeError, OSError):
        pass
    if not ui.WINDOWS and not ui.MAC:       # Linux names this folder in the person's own language
        try:
            found = subprocess.run(["xdg-user-dir", "DOCUMENTS"], capture_output=True, text=True, timeout=10).stdout.strip()
            if os.path.isdir(found) and os.path.realpath(found) != os.path.realpath(os.path.expanduser("~")):
                return found
        except (OSError, subprocess.SubprocessError):
            pass
    return os.path.join(os.path.expanduser("~"), "Documents")


def open_file(path):
    """Open a file or folder in the program this computer uses for it."""
    if ui.WINDOWS:
        os.startfile(path)
        return
    try:
        subprocess.Popen(["open" if ui.MAC else "xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        messagebox.showinfo(APP, f"Your files are here:\n\n{path}")


def photo_types(types):
    """File name endings for the 'choose a file' window. Linux treats .jpg and .JPG as different."""
    ends = ["*" + e for e in types]
    return " ".join(ends if ui.WINDOWS or ui.MAC else ends + [e.upper() for e in ends])


ANY_FILE = ("All files", "*.*" if ui.WINDOWS else "*")


def home_folder():
    """Where headshots and finished pages live. Kept apart from the app itself, so
    giving someone the app never gives them the photos."""
    if packaged_folder() is None:
        return os.path.dirname(os.path.abspath(__file__))
    folder = os.path.join(documents(), APP)
    try:
        os.makedirs(folder, exist_ok=True)
        probe = os.path.join(folder, ".write-test")
        with open(probe, "w"):
            pass
        os.remove(probe)
        return folder
    except OSError:
        return packaged_folder()


def hide_app_files():
    """Leave only the one file to click showing."""
    folder = packaged_folder()
    if folder and ui.MAC:
        try:
            subprocess.run(["chflags", "hidden", os.path.join(folder, "app files")], capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            pass
    elif folder:
        try:
            ctypes.windll.kernel32.SetFileAttributesW(os.path.join(folder, "app files"), 0x2)
        except (AttributeError, OSError):
            pass


def set_icon(root):
    """Give the window our icon directly, in the sizes the title bar and taskbar use.

    Tk alone only sets a shared default, which the taskbar can read too early and
    then show Tk's feather instead.
    """
    if not ui.WINDOWS:
        try:
            root._icon = ImageTk.PhotoImage(Image.open(core.resource("icon.ico")).convert("RGBA"), master=root)
            root.iconphoto(True, root._icon)
        except (OSError, tk.TclError):
            pass
        return
    try:
        user = ctypes.WinDLL("user32")
        user.LoadImageW.restype = ctypes.c_void_p
        user.LoadImageW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p] + [ctypes.c_uint] * 4
        user.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p]
        root.update_idletasks()
        window = int(root.wm_frame(), 16)
        for which, metric in ((0, 49), (1, 11)):          # small, then large
            size = max(user.GetSystemMetrics(metric), 32 if which else 16)
            icon = user.LoadImageW(None, core.resource("icon.ico"), 1, size, size, 0x10)
            if icon:
                user.SendMessageW(window, 0x80, which, icon)
    except (AttributeError, OSError, ValueError):
        pass


class _Guid(ctypes.Structure):
    _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]


class _Key(ctypes.Structure):
    _fields_ = [("group", _Guid), ("number", ctypes.c_uint32)]


class _Value(ctypes.Structure):
    _fields_ = [("kind", ctypes.c_uint16), ("pad", ctypes.c_uint16 * 3), ("text", ctypes.c_wchar_p), ("more", ctypes.c_void_p)]


def short_path(path):
    """The brief form of a long path, such as C:\\GROUPP~1, when Windows has one."""
    buf = ctypes.create_unicode_buffer(1024)
    return buf.value if ctypes.windll.kernel32.GetShortPathNameW(path, buf, 1024) else path


def set_pin_details(root):
    """Tell Windows what to pin: our name, our icon and how to start this app.

    Without this, 'Pin to taskbar' pins plain Python. Returns True if accepted.
    """
    if not ui.WINDOWS:
        return False
    here = os.path.dirname(os.path.abspath(__file__))
    python = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    group = _Guid(0x9F4C2855, 0x9F79, 0x4B39, (ctypes.c_ubyte * 8)(0xA8, 0xD0, 0xE1, 0xD4, 0x2D, 0xE1, 0xD5, 0xF3))
    store_id = _Guid(0x886D8EEB, 0x8CF2, 0x4446, (ctypes.c_ubyte * 8)(0x8D, 0x02, 0xCD, 0xBA, 0x1D, 0xBD, 0xCF, 0x99))
    command = f'"{python}" -E -s "{os.path.join(here, "app.py")}"'
    if len(command) > 255:            # Windows refuses longer ones, so use short folder names
        command = f'"{short_path(python)}" -E -s "{short_path(os.path.join(here, "app.py"))}"'
    details = ((2, command),
               (3, os.path.join(here, "icon.ico") + ",0"), (4, APP), (5, APP_ID))
    try:
        ctypes.windll.ole32.CoInitialize(None)
        root.update_idletasks()
        window, store = ctypes.c_void_p(int(root.wm_frame(), 16)), ctypes.c_void_p()
        if ctypes.windll.shell32.SHGetPropertyStoreForWindow(window, ctypes.byref(store_id), ctypes.byref(store)):
            return False
        table = ctypes.cast(ctypes.cast(store, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        save = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(_Key), ctypes.POINTER(_Value))(table[6])
        release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])
        ok = True
        for number, text in details:
            ok &= save(store, ctypes.byref(_Key(group, number)), ctypes.byref(_Value(31, (ctypes.c_uint16 * 3)(), text, None))) >= 0
        release(store)
        return ok
    except (AttributeError, OSError, ValueError):
        return False


def launcher_file(where=None):
    """The Mac and Linux version of a Desktop icon: a small file that starts the app."""
    here = os.path.dirname(os.path.abspath(__file__))
    script = os.path.join(here, "app.py")
    desktop = where or os.path.join(os.path.expanduser("~"), "Desktop")
    try:
        if ui.MAC:
            files = {os.path.join(desktop, APP + ".command"):
                     f"#!/bin/bash\nnohup {shlex.quote(sys.executable)} -E -s {shlex.quote(script)} >/dev/null 2>&1 &\n"}
        else:
            if not where:
                try:
                    found = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, timeout=10).stdout.strip()
                    desktop = found if os.path.isdir(found) else desktop
                except (OSError, subprocess.SubprocessError):
                    pass
            picture = os.path.join(here, "icon.png")
            Image.open(os.path.join(here, "icon.ico")).convert("RGBA").save(picture)

            def quoted(text):       # the rules for these files: escape twice, and double any %
                return '"' + re.sub(r'(["`$\\])', r"\\\1", text).replace("\\", "\\\\").replace("%", "%%") + '"'
            entry = (f"[Desktop Entry]\nType=Application\nName={APP}\nComment=Name everyone in a group photo\n"
                     f"Exec={quoted(sys.executable)} -E -s {quoted(script)}\nIcon={picture}\nTerminal=false\n"
                     f"Categories=Graphics;Photography;\nStartupWMClass={APP_ID}\n")
            files = {os.path.join(desktop, "group-photo-namer.desktop"): entry}
            if not where:           # and in the list of apps
                menu = os.path.join(os.path.expanduser("~"), ".local", "share", "applications")
                os.makedirs(menu, exist_ok=True)
                files[os.path.join(menu, "group-photo-namer.desktop")] = entry
        made = False
        for path, text in files.items():
            if os.path.isdir(os.path.dirname(path)):
                with open(path, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(text)
                os.chmod(path, 0o755)
                made = True
        return made
    except OSError:
        return False


def desktop_shortcut(where=None):
    """Put an icon on the Desktop. Returns True if it is there afterwards."""
    if not ui.WINDOWS:
        return launcher_file(where)
    here = os.path.dirname(os.path.abspath(__file__))
    make = ("$d = if ($env:GPN_WHERE) { $env:GPN_WHERE } else { [Environment]::GetFolderPath('Desktop') };"
            "$l = Join-Path $d 'Group Photo Namer.lnk';"
            "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($l);"
            "$s.TargetPath = $env:GPN_EXE; $s.Arguments = $env:GPN_ARGS;"
            "$s.WorkingDirectory = $env:GPN_DIR; $s.IconLocation = $env:GPN_ICON; $s.Save();"
            "if (Test-Path -LiteralPath $l) { 'made' }")
    env = dict(os.environ, GPN_WHERE=where or "", GPN_DIR=packaged_folder() or here,
               GPN_EXE=os.path.join(os.path.dirname(sys.executable), "pythonw.exe"),
               GPN_ARGS=f'-E -s "{os.path.join(here, "app.py")}"', GPN_ICON=os.path.join(here, "icon.ico"))
    try:
        done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", make], env=env,
                              capture_output=True, text=True, timeout=30, creationflags=0x08000000)
        return "made" in done.stdout
    except (OSError, subprocess.SubprocessError):
        return False


def pin_tip(root):
    """Shown once, the first time the finished app opens. Windows only lets a person
    pin an app, so this explains how."""
    folder = packaged_folder()
    if not folder:
        return
    shown = os.path.join(folder, "app files", "pin-tip-shown.txt")
    if os.path.exists(shown):
        return
    try:
        with open(shown, "w") as fh:
            fh.write("The welcome tip has been shown.")
    except OSError:
        return
    if not ui.WINDOWS:
        messagebox.showinfo(APP, "Welcome! To make Group Photo Namer easy to open next time, click \"More\", "
                                 "then \"Add a Desktop icon\".", parent=root)
        return
    messagebox.showinfo(APP, "Welcome! Pin Group Photo Namer to your taskbar, so it is easy to open next time:\n\n"
                             "1. Right-click the camera and quill icon at the bottom of your screen.\n"
                             "2. Choose \"Pin to taskbar\".", parent=root)


def safe_name(text):
    return re.sub(r'[<>:"/\\|?*]', "", text).strip(" .") or "Group photo"


class App:
    def __init__(self, root, home=None):
        self.root = root
        self.home = home or home_folder()
        self.heads = os.path.join(self.home, "Headshots")
        self.done = os.path.join(self.home, "Finished Pages")
        os.makedirs(self.heads, exist_ok=True)
        os.makedirs(self.done, exist_ok=True)
        self.engine = None
        self.roster = core.Roster(self.heads)
        self.photo = self.bgr = self.path = None
        self.faces, self.sel = [], None
        self.zoom, self.ox, self.oy = 1.0, 0, 0
        self.mode = tk.StringVar(value="pick")
        self.busy = False
        self.jobs = queue.Queue()
        self.stroke, self.press = [], None
        self.asking = None
        self.store = projects.Store(os.path.join(self.home, "Projects"))
        self.key = None                 # the saved project that is open
        self.step, self.screen = "names", "home"
        self.loading, self._later, self._pics = False, {}, []
        self.page = None                # preview of the finished page
        self.page_turn = 0
        self.reviewing = None           # the last check before a page is made
        self.taught = {}                # faces learned from this photo, so a mistake can be taken back
        self.add_new = None             # the answer to use for everyone new in this photo
        self._build()
        root.after(80, self._poll)
        self.run("Reading headshots...", self._load_roster, self._roster_ready)

    # ------------------------------------------------------------ layout
    def _build(self):
        r = self.root
        r.title(APP)
        ui.setup(r)
        r.geometry(f"{min(px(1360), r.winfo_screenwidth() - 40)}x{min(px(840), r.winfo_screenheight() - 90)}")
        r.minsize(min(px(1000), r.winfo_screenwidth() - 40), min(px(640), r.winfo_screenheight() - 90))
        r.report_callback_exception = self._crash
        r.protocol("WM_DELETE_WINDOW", self.close)
        today = date.today()
        self.today = f"{today:%B} {today.day}, {today.year}"
        self.titles = [tk.StringVar(value=v) for v in ("", "", self.today)]
        self.couples, self.trim = tk.BooleanVar(value=True), tk.BooleanVar(value=True)
        self.name, self.row = tk.StringVar(), tk.StringVar()
        self.draw_row, self.row_count = tk.IntVar(value=1), tk.StringVar(value="Auto")
        self.finished = ""

        foot = tk.Frame(r, bg=ui.WHITE)
        foot.pack(side="bottom", fill="x")
        tk.Frame(foot, bg=ui.LINE, height=1).pack(fill="x")
        self.status = tk.StringVar()
        self.spin = ttk.Progressbar(foot, mode="indeterminate", style="Horizontal.TProgressbar")
        self.status_label = ui.label(foot, var=self.status, size=9, color=ui.MUTED, anchor="w", padx=px(20), pady=px(7))
        self.status_label.pack(fill="x")
        self.home_screen, self.editor = tk.Frame(r, bg=ui.PAGE), tk.Frame(r, bg=ui.WHITE)
        self._build_home(self.home_screen)
        self._build_editor(self.editor)
        self.catalog = Catalog(self)
        for v in (*self.titles, self.couples, self.trim):
            v.trace_add("write", lambda *a: self._typed())
        self.mode.trace_add("write", lambda *a: self._hint())
        self.draw_row.trace_add("write", lambda *a: self._hint())
        self.home_screen.pack(fill="both", expand=True)
        self.show_home()

    # ------------------------------------------------------------ home screen
    def _build_home(self, page):
        bar = ttk.Scrollbar(page, style="Desk.Vertical.TScrollbar")
        c = self.home_canvas = tk.Canvas(page, bg=ui.PAGE, highlightthickness=0, yscrollcommand=bar.set)
        bar.config(command=c.yview)
        bar.pack(side="right", fill="y")
        c.pack(fill="both", expand=True)
        body = self.home_body = tk.Frame(c, bg=ui.PAGE)
        win = c.create_window(0, 0, window=body, anchor="n")

        def fit(e=None):
            wide = min(c.winfo_width() - px(48), px(1120))
            c.coords(win, c.winfo_width() / 2, 0)
            c.itemconfigure(win, width=max(px(300), wide))
            c.configure(scrollregion=(0, 0, c.winfo_width(), max(body.winfo_reqheight(), c.winfo_height())))
        c.bind("<Configure>", fit)
        body.bind("<Configure>", fit)
        ui.on_wheel(self.root, lambda e: self.screen == "home" and c.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        c.configure(yscrollincrement=px(40))

        top = tk.Frame(body, bg=ui.PAGE)
        top.pack(fill="x", pady=(px(22), px(18)))
        try:
            logo = Image.open(core.resource("icon.ico"))
            self._logo = ImageTk.PhotoImage(logo.convert("RGBA").resize((px(40), px(40)), Image.LANCZOS), master=self.root)
            tk.Label(top, image=self._logo, bg=ui.PAGE).pack(side="left", padx=(0, px(12)))
        except (OSError, tk.TclError):
            pass
        ui.label(top, APP, 17, "semibold").pack(side="left")
        ui.Button(top, "How it works", self.help, "plain").pack(side="right")
        self.home_more = ui.Button(top, "More", lambda: self._pop(self.home_menu, self.home_more), "plain")
        self.home_more.pack(side="right", padx=px(4))
        m = self.home_menu = ui.menu(self.root)
        m.add_command(label="Open the finished pages folder", command=lambda: open_file(self.done))
        m.add_command(label="Open the headshots folder", command=lambda: open_file(self.heads))
        m.add_command(label="Reload headshots", command=self.reload_heads)
        m.add_separator()
        m.add_command(label="Add a Desktop icon", command=self.add_desktop_icon)

        cards = tk.Frame(body, bg=ui.PAGE)
        cards.pack(fill="x")
        for i in (0, 1):
            cards.columnconfigure(i, weight=1, uniform="cards")
        cards.rowconfigure(0, weight=1)
        left = ui.Card(cards, pad=22)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, px(8)))
        ui.label(left.body, "New project", 15, "semibold").pack(anchor="w")
        ui.flowing(ui.label(left.body, "Choose a group photo. The app finds every face, fills in the names it knows from your "
                                       "catalog, and makes a page ready to print.", 10, color=ui.MUTED)).pack(fill="x", pady=(px(4), px(16)))
        self.photo_button = ui.Button(left.body, "Choose a group photo", self.open_photo, "primary")
        self.photo_button.pack(anchor="w")
        right = ui.Card(cards, pad=22)
        right.grid(row=0, column=1, sticky="nsew", padx=(px(8), 0))
        line = tk.Frame(right.body, bg=ui.WHITE)
        line.pack(fill="x")
        ui.label(line, "Headshot catalog", 15, "semibold").pack(side="left")
        self.heads_count = ui.label(line, "", 10, "semibold", ui.GOOD)
        self.heads_count.pack(side="right")
        ui.flowing(ui.label(right.body, "Everyone the app can recognize, such as work, family and friends. Add people once, and "
                                        "every project uses them.", 10, color=ui.MUTED)).pack(fill="x", pady=(px(4), px(16)))
        line = tk.Frame(right.body, bg=ui.WHITE)
        line.pack(fill="x")
        self.heads_button = ui.Button(line, "Add headshots", self.import_heads, "tonal")
        self.heads_button.pack(side="left")
        self.see_button = ui.Button(line, "See everyone", self.open_catalog, "plain")
        self.first_tip = ui.flowing(ui.label(body, "First time here? Add headshots to your catalog, then choose a group photo. No headshots? "
                                                   "Start with a photo and name people as you go.", 10, color=ui.MUTED))
        self.first_tip.pack(fill="x", pady=(px(14), 0))

        ui.label(body, "Your projects", 14, "semibold").pack(anchor="w", pady=(px(26), px(10)))
        self.shelf = tk.Frame(body, bg=ui.PAGE)
        self.shelf.pack(fill="x", pady=(0, px(30)))
        for i in range(4):
            self.shelf.columnconfigure(i, weight=1, uniform="shelf")

    def show_home(self):
        """Fill in the home screen: how many people are known, and the saved projects."""
        n = len(self.roster.people)
        self.heads_count.config(text="1 person" if n == 1 else f"{n:,} people" if n else "")
        self.heads_button.set(kind="tonal" if n else "primary")
        self.photo_button.set(kind="primary" if n else "tonal")
        self.see_button.pack(side="left", padx=px(6)) if n else self.see_button.pack_forget()
        self.first_tip.pack_forget() if n or self.store.all() else self.first_tip.pack(fill="x", pady=(px(14), 0), after=self.first_tip.master.winfo_children()[1])
        for w in self.shelf.winfo_children():
            w.destroy()
        self._pics, self.saved_cards = [], []
        saved = self.store.all()
        if not saved:
            ui.label(self.shelf, "Nothing here yet. Every photo you open is saved here by itself, so you can stop and come back any time.",
                     10, color=ui.MUTED).grid(row=0, column=0, columnspan=4, sticky="w")
        for i, d in enumerate(saved):
            self._project_card(d).grid(row=i // 4, column=i % 4, sticky="nsew", pady=(0, px(14)),
                                       padx=(0 if i % 4 == 0 else px(7), 0 if i % 4 == 3 else px(7)))

    def _project_card(self, d):
        card = ui.Card(self.shelf, pad=10)
        self.saved_cards.append((d["key"], card))
        b = card.body
        w, h = px(238), px(138)
        try:
            with Image.open(self.store.path(d["key"], "small.jpg")) as im:
                pic = ImageTk.PhotoImage(ui.rounded_photo(im, w, h, px(9)), master=self.root)
        except OSError:
            pic = ui.shape(b, w, h, px(9), ui.HOVER, None, ui.WHITE)
        self._pics.append(pic)
        tk.Label(b, image=pic, bg=ui.WHITE, bd=0).pack()
        name = d.get("title") or os.path.splitext(d.get("source", ""))[0] or "Untitled"
        line = tk.Frame(b, bg=ui.WHITE)
        line.pack(fill="x", pady=(px(8), 0))
        dots = ui.Button(line, "...", None, "plain", small=True)
        dots.command = lambda: self._project_menu(d, dots)
        dots.pack(side="right")
        ui.label(line, name if len(name) < 27 else name[:25] + "...", 11, "semibold").pack(side="left")
        if d.get("subtitle"):
            sub = d["subtitle"]
            ui.label(b, sub if len(sub) < 36 else sub[:34] + "...", 9, color=ui.MUTED).pack(anchor="w")
        ui.label(b, f"{d.get('faces', 0)} people  \u00b7  {projects.when(d.get('changed', ''))}", 9, color=ui.MUTED).pack(anchor="w")
        done = d.get("finished") and os.path.exists(os.path.join(self.done, d["finished"]))
        state, color = (("Finished", ui.GOOD) if done else (f"{d['todo']} names to check", ui.WARN) if d.get("todo")
                        else ("Ready to finish", ui.ACCENT))
        ui.label(b, state, 9, "semibold", color).pack(anchor="w", pady=(px(2), 0))

        def wire(x):
            if x is dots:
                return
            x.bind("<Button-1>", lambda e: self.open_project(d["key"]))
            x.config(cursor="hand2")
            for y in x.winfo_children():
                wire(y)
        wire(card)
        card.bind("<Enter>", lambda e: card.look(ui.ACCENT))
        card.bind("<Leave>", lambda e: card.look(ui.LINE))
        return card

    def _project_menu(self, d, at):
        m = self.card_menu = ui.menu(self.root)
        m.add_command(label="Open", command=lambda: self.open_project(d["key"]))
        page = os.path.join(self.done, d.get("finished") or "-")
        if os.path.exists(page):
            m.add_command(label="Open the finished page", command=lambda: open_file(page))
        m.add_separator()
        m.add_command(label="Delete...", command=lambda: self.delete_project(d))
        self._pop(m, at)

    def delete_project(self, d):
        name = d.get("title") or d.get("source") or "this project"
        if messagebox.askyesno(APP, f"Delete the saved project \"{name}\"?\n\nIts names and rows will be gone for good. "
                                    "Your original photo and any finished page are kept."):
            self.store.delete(d["key"])
            self.show_home()

    def _pop(self, m, at):
        m.tk_popup(at.winfo_rootx(), at.winfo_rooty() + at.winfo_height() + px(4))

    def go_home(self):
        if self.asking:
            self.asking.close()
        self.autosave()
        self.photo = self.bgr = self.path = self.key = self.sel = self.page = None
        self.faces = []
        self.page_turn += 1
        self._switch("home")
        self.show_home()
        self.home_canvas.yview_moveto(0)
        if not self.busy:
            self.status.set("Your work is saved.")

    def _switch(self, screen):
        self.screen = screen
        pages = {"home": self.home_screen, "editor": self.editor, "catalog": self.catalog.page}
        for p in pages.values():
            if p is not pages[screen]:
                p.pack_forget()
        if not pages[screen].winfo_manager():
            pages[screen].pack(fill="both", expand=True)
        self.root.update_idletasks()
        ui.refresh_soon(pages[screen])

    def close(self):
        self.autosave()
        self.root.destroy()

    def open_catalog(self):
        self._switch("catalog")
        self.catalog.fill()

    # ------------------------------------------------------------ working on a photo
    def _build_editor(self, page):
        head = tk.Frame(page, bg=ui.WHITE)
        head.pack(fill="x", padx=px(14), pady=px(8))
        ui.Button(head, "\u2190  Home", self.go_home, "plain").pack(side="left")
        t = ui.Field(head, self.titles[0], "Untitled page", 13, quiet=True)
        t.config(width=px(420))
        t.pack(side="left", padx=px(6))
        self.saved_note = ui.label(head, "", 9, color=ui.MUTED)
        self.saved_note.pack(side="left", padx=px(6))
        self.more = ui.Button(head, "More", lambda: self._pop(self.more_menu, self.more), "plain")
        self.more.pack(side="right")
        ui.Button(head, "How it works", self.help, "plain").pack(side="right", padx=px(4))
        m = self.more_menu = ui.menu(self.root)
        m.add_command(label="Paste names in order...", command=self.paste_names)
        m.add_command(label="All names are right", command=self.confirm_all)
        m.add_command(label="Add these people to the catalog", command=self.remember)
        m.add_separator()
        m.add_command(label="Add headshots to the catalog...", command=self.import_heads)
        m.add_command(label="Open a different photo...", command=self.open_photo)
        m.add_command(label="Open the finished pages folder", command=lambda: open_file(self.done))
        tk.Frame(page, bg=ui.LINE, height=1).pack(fill="x")

        side = tk.Frame(page, bg=ui.WHITE, width=px(376))
        side.pack(side="right", fill="y")
        side.pack_propagate(False)
        tk.Frame(page, bg=ui.LINE, width=1).pack(side="right", fill="y")
        pad = dict(padx=px(18))
        tabs = tk.Frame(side, bg=ui.WHITE)
        tabs.pack(fill="x", pady=(px(14), px(12)), **pad)
        self.tabs = {}
        for i, (key, text) in enumerate((("names", "1  Names"), ("rows", "2  Rows"), ("finish", "3  Finish"))):
            tabs.columnconfigure(i, weight=1, uniform="tabs")
            b = self.tabs[key] = ui.Button(tabs, text, lambda key=key: self.set_step(key), "plain")
            b.grid(row=0, column=i, sticky="ew", padx=px(2))
        self.next_button = ui.Button(side, "Next", self.next_step, "primary")
        self.next_button.pack(side="bottom", fill="x", pady=px(14), **pad)
        self.panels = {k: tk.Frame(side, bg=ui.WHITE) for k in ("names", "rows", "finish")}
        self._build_names(self.panels["names"])
        self._build_rows(self.panels["rows"])
        self._build_finish(self.panels["finish"])

        lf = self.list_frame = tk.Frame(side, bg=ui.WHITE)
        sb = ttk.Scrollbar(lf)
        sb.pack(side="right", fill="y")
        self.list = tk.Listbox(lf, yscrollcommand=sb.set, activestyle="none", exportselection=False, bd=0, relief="flat",
                               highlightthickness=0, bg=ui.WHITE, fg=ui.TEXT, font=ui.face(10),
                               selectbackground=ui.SOFT_DARK, selectforeground=ui.TEXT)
        self.list.pack(fill="both", expand=True)
        sb.config(command=self.list.yview)
        self.list.bind("<<ListboxSelect>>", self._list_pick)
        self.list.bind("<Configure>", lambda e: self.sel in self.list_faces and self.list.see(self.list_faces.index(self.sel)))
        self.list_faces = []

        desk = tk.Frame(page, bg=DESK)
        desk.pack(fill="both", expand=True)
        c = self.canvas = tk.Canvas(desk, bg=DESK, highlightthickness=0)
        c.pack(fill="both", expand=True)
        for what, do in (("<Configure>", lambda e: self.fit()), ("<ButtonPress-1>", self._down), ("<Double-Button-1>", self._double),
                         ("<Up>", lambda e: self.step_row(1)), ("<Down>", lambda e: self.step_row(-1)),
                         ("<B1-Motion>", self._drag), ("<ButtonRelease-1>", self._up)):
            c.bind(what, do)
        ui.on_wheel(c, self._wheel)
        ui.on_right_click(c, self._menu)
        z = self.zoom_box = tk.Frame(desk, bg=ui.WHITE, highlightthickness=1, highlightbackground=ui.LINE)
        for text, do in (("\u2212", lambda: self.zoom_by(1 / 1.3)), ("+", lambda: self.zoom_by(1.3)), ("Fit", self.fit)):
            ui.Button(z, text, do, "plain", small=True).pack(side="left", padx=1, pady=1)
        self._step_look()

    def _build_names(self, p):
        ui.label(p, "Check the names", 14, "semibold").pack(anchor="w")
        self.progress_text = ui.label(p, "", 10, color=ui.MUTED)
        self.progress_text.pack(anchor="w", pady=(px(2), px(6)))
        self.progress = ui.Bar(p)
        self.progress.pack(fill="x", pady=(0, px(12)))
        card = ui.Card(p, pad=14, fill="#fbfaff")
        card.pack(fill="x")
        b = card.body
        top = tk.Frame(b, bg="#fbfaff")
        top.pack(fill="x")
        self.thumb = tk.Label(top, bg="#fbfaff", bd=0)
        self.thumb.pack(side="left")
        words = tk.Frame(top, bg="#fbfaff")
        words.pack(side="left", padx=(px(14), 0), fill="x", expand=True)
        self.question = ui.label(words, "", 13, "semibold", wrap=190)
        self.question.pack(anchor="w")
        self.where = ui.label(words, "", 9, color=ui.MUTED, wrap=190)
        self.where.pack(anchor="w", pady=(px(3), 0))
        self.name_box = ttk.Combobox(b, textvariable=self.name, font=ui.face(11))
        self.name_box.pack(fill="x", pady=(px(12), px(10)))
        self.suggest = ui.Suggest(self.name_box, self.name, lambda: self.roster.people, lambda: self.apply_name(True))
        self.name_box.bind("<<ComboboxSelected>>", lambda e: self.apply_name(False))
        f = tk.Frame(b, bg="#fbfaff")
        f.pack(fill="x")
        self.yes_button = ui.Button(f, "Save name", lambda: self.apply_name(True), "primary", small=True)
        self.yes_button.pack(side="left")
        ui.Button(f, "Skip", self.next_check, "plain", small=True).pack(side="left", padx=px(4))
        ui.Button(f, "Not a person", self.remove, "danger", small=True).pack(side="right")
        f = tk.Frame(p, bg=ui.WHITE)
        f.pack(fill="x", pady=(px(10), 0))
        self.ask_button = ui.Button(f, "Ask me one by one", lambda: self.ask_unknown() if any(not f.name for f in self.faces) else self.confirm_all(), "tonal", small=True)
        self.ask_button.pack(side="left")
        self.add_button = ui.Button(f, "+  Add a missed face", lambda: self.mode.set("pick" if self.mode.get() == "add" else "add"), "plain", small=True)
        self.add_button.pack(side="right")

    def _build_rows(self, p):
        ui.label(p, "Check the rows", 14, "semibold").pack(anchor="w")
        ui.label(p, "Each color is one row. Row 1 is the front.", 10, color=ui.MUTED).pack(anchor="w", pady=(px(2), px(12)))
        card = ui.Card(p, pad=14, fill="#fbfaff")
        card.pack(fill="x")
        b = card.body
        self.row_who = ui.label(b, "", 12, "semibold", wrap=300)
        self.row_who.pack(anchor="w")
        self.row_where = ui.label(b, "", 9, color=ui.MUTED, wrap=300)
        self.row_where.pack(anchor="w", pady=(px(2), px(10)))
        f = tk.Frame(b, bg="#fbfaff")
        f.pack(fill="x")
        ui.Button(f, "Move forward", lambda: self.step_row(-1), "tonal", small=True).pack(side="left")
        ui.Button(f, "Move back", lambda: self.step_row(1), "tonal", small=True).pack(side="left", padx=px(6))
        ui.label(p, "Whole row wrong?", 10, "semibold").pack(anchor="w", pady=(px(14), px(6)))
        self.draw_button = ui.Button(p, "Draw across a row", self._draw_tool, "outline")
        self.draw_button.pack(fill="x")
        f = tk.Frame(p, bg=ui.WHITE)
        f.pack(fill="x", pady=(px(8), 0))
        ui.label(f, "Row to draw").pack(side="left")
        ui.Button(f, "+", lambda: self._change_draw(1), "plain", small=True).pack(side="right")
        ui.label(f, var=self.draw_row, weight="semibold", width=3, anchor="center").pack(side="right")
        ui.Button(f, "\u2212", lambda: self._change_draw(-1), "plain", small=True).pack(side="right")
        f = tk.Frame(p, bg=ui.WHITE)
        f.pack(fill="x", pady=(px(6), 0))
        ui.label(f, "How many rows?").pack(side="left")
        box = ttk.Combobox(f, width=6, state="readonly", textvariable=self.row_count, values=["Auto"] + [str(i) for i in range(1, 17)])
        box.pack(side="right")
        box.bind("<<ComboboxSelected>>", lambda e: self.redo_rows())

    def _build_finish(self, p):
        ui.label(p, "Finish the page", 14, "semibold").pack(anchor="w")
        ui.label(p, "This is how it will print. Fill in the words under the photo.", 10, color=ui.MUTED, wrap=330).pack(anchor="w", pady=(px(2), px(12)))
        for text, v, hint in zip(("Title", "Second line", "Date"), self.titles, ("Such as: Spring Conference", "Such as: the group or place", "")):
            ui.label(p, text, 9, "semibold", ui.MUTED).pack(anchor="w", pady=(0, px(3)))
            ui.Field(p, v, hint).pack(fill="x", pady=(0, px(10)))
        ui.Check(p, 'Combine couples ("Elder and Sister Doe")', self.couples).pack(anchor="w", pady=px(4))
        ui.Check(p, "Trim empty ceiling and floor", self.trim).pack(anchor="w", pady=px(4))
        self.finish_note = ui.label(p, "", 10, color=ui.WARN, wrap=330)
        self.finish_note.pack(anchor="w", pady=(px(12), 0))
        self.finish_links = tk.Frame(p, bg=ui.WHITE)
        ui.label(self.finish_links, "\u2713  Finished page saved", 11, "semibold", ui.GOOD).pack(anchor="w", pady=(px(4), px(8)))
        ui.Button(self.finish_links, "Open the page", lambda: open_file(os.path.join(self.done, self.finished)), "tonal", small=True).pack(anchor="w", pady=px(3))
        ui.Button(self.finish_links, "Add these people to the catalog", self.remember, "tonal", small=True).pack(anchor="w", pady=px(3))
        ui.Button(self.finish_links, "Start another photo", self.go_home, "tonal", small=True).pack(anchor="w", pady=px(3))

    def _draw_tool(self):
        self.mode.set("pick" if self.mode.get() == "row" else "row")

    def _change_draw(self, by):
        self.draw_row.set(max(1, int(self.draw_row_text()) + by))

    def set_step(self, step):
        self.step = step
        self.mode.set("pick")
        self._step_look()
        if self.photo is not None:
            self.fit()
            self.refresh(save=False)
            if step == "finish":
                self._make_page()

    def next_step(self):
        if self.step == "finish":
            self.save()
        else:
            self.set_step("rows" if self.step == "names" else "finish")

    def _step_look(self):
        for key, b in self.tabs.items():
            b.set(kind="tonal" if key == self.step else "plain")
        # Only touch what changes: a Mac leaves a part blank when it is taken off and put straight back.
        panel = self.panels[self.step]
        for p in self.panels.values():
            if p is not panel:
                p.pack_forget()
        if self.step == "finish":
            self.list_frame.pack_forget()
            self.zoom_box.place_forget()
        if not panel.winfo_manager():
            panel.pack(fill="x", padx=px(18), **({"before": self.list_frame} if self.list_frame.winfo_manager() else {}))
        if self.step != "finish" and not self.list_frame.winfo_manager():
            self.list_frame.pack(fill="both", expand=True, padx=(px(18), px(8)), pady=(px(10), 0))
            self.zoom_box.place(relx=1, rely=1, x=-px(16), y=-px(16), anchor="se")
        self.next_button.set({"names": "Next: check the rows", "rows": "Next: finish the page", "finish": "Check everyone and save"}[self.step])
        self._show_finished()
        ui.refresh_soon(self.tabs[self.step].master.master)

    def _show_finished(self):
        if not (self.finished and os.path.exists(os.path.join(self.done, self.finished))):
            self.finish_links.pack_forget()
        elif not self.finish_links.winfo_manager():
            self.finish_links.pack(anchor="w", pady=(px(10), 0))

    def tip(self):
        return {"names": "Click a face to name it. Double-click a face with no box to add it. Scroll to zoom, drag to move.",
                "rows": "Click a person, then move them forward or back. You can also right-click to pick a row.",
                "finish": "Before saving, the app shows you each person once to make sure the names are right."}[self.step]

    # ------------------------------------------------------------ preview of the page
    def _typed(self):
        """A title or option changed."""
        if self.loading or not self.key:
            return
        self.saved_note.config(text="Saving...")
        self.soon("save", 600, self.autosave)
        if self.step == "finish":
            self.soon("page", 500, self._make_page)

    def _make_page(self):
        if self.photo is None or not self.faces:
            return
        self.page_turn += 1
        turn, photo, faces = self.page_turn, self.photo, list(self.faces)
        titles = [v.get().strip() for v in self.titles]
        names = [f.name or "Unknown" for f in core.in_order(faces)]
        couples, trim = self.couples.get(), self.trim.get()

        def go():
            try:
                page = core.make_page(core.trim(photo, faces) if trim else photo, titles, core.join_couples(names) if couples else names)
                page.thumbnail((2000, 2000))
                self.jobs.put(("page", None, (turn, page)))
            except Exception as e:
                self.jobs.put(("say", None, f"The preview could not be made: {e}"))
        threading.Thread(target=go, daemon=True).start()

    def _show_page(self, turn, page):
        if turn == self.page_turn:
            self.page = page
            if self.step == "finish":
                self.draw()

    def _draw_page(self):
        c = self.canvas
        w, h, gap = c.winfo_width(), c.winfo_height(), px(28)
        if self.page is None:
            c.create_text(w / 2, h / 2, text="Making your page...", fill=ui.MUTED, font=ui.face(12))
            return
        k = min((w - 2 * gap) / self.page.width, (h - 2 * gap) / self.page.height)
        if k <= 0:
            return
        size = max(1, round(self.page.width * k)), max(1, round(self.page.height * k))
        self._view = ImageTk.PhotoImage(self.page.resize(size, Image.LANCZOS))
        x, y = (w - size[0]) / 2, (h - size[1]) / 2
        for i, shade in ((4, "#e3e5eb"), (2, "#d7d9e0")):
            c.create_rectangle(x - i, y - i + 2, x + size[0] + i, y + size[1] + i + 2, fill=shade, outline="")
        c.create_image(x, y, image=self._view, anchor="nw")

    def add_desktop_icon(self):
        messagebox.showinfo(APP, "The icon is on your Desktop." if desktop_shortcut() else
                            "The icon could not be added. You can still open the app from its folder.")

    def help(self):
        top = tk.Toplevel(self.root)
        top.title("How to use this app")
        box = tk.Text(top, width=84, height=34, wrap="word", padx=12, pady=10, font=ui.face(10))
        box.pack(fill="both", expand=True)
        with open(core.resource("help.txt"), encoding="utf-8") as fh:
            box.insert("1.0", fh.read())
        box.config(state="disabled")

    def _crash(self, kind, err, tb):
        self.busy = False
        with open(os.path.join(self.home, "error-log.txt"), "a", encoding="utf-8") as fh:
            traceback.print_exception(kind, err, tb, file=fh)
        messagebox.showerror(APP, f"Something went wrong:\n{err}\n\nDetails are in error-log.txt.")

    # ------------------------------------------------------------ background work
    def run(self, message, work, then):
        if self.busy:
            messagebox.showinfo(APP, "Still working. Please wait a moment.")
            return
        self.busy = True
        self.status.set(message)
        self.spin.pack(fill="x", before=self.status_label)
        self.spin.start(12)

        def go():
            try:
                self.jobs.put(("ok", then, work()))
            except Exception as e:
                self.jobs.put(("bad", None, e))
        threading.Thread(target=go, daemon=True).start()

    def _poll(self):
        try:
            while True:
                kind, then, value = self.jobs.get_nowait()
                if kind == "say":
                    self.status.set(value)
                    continue
                if kind == "page":
                    self._show_page(*value)
                    continue
                self.busy = False
                if kind == "bad":
                    self._crash(type(value), value, value.__traceback__)
                    self.status.set("")
                else:
                    then(value)
                if not self.busy:
                    self.spin.stop()
                    self.spin.pack_forget()
        except queue.Empty:
            pass
        finally:
            self.root.after(80, self._poll)

    def soon(self, what, wait, do):
        """Do something once things have been quiet for a moment."""
        if what in self._later:
            self.root.after_cancel(self._later[what])

        def go():
            self._later.pop(what, None)
            do()
        self._later[what] = self.root.after(wait, go)

    def _load_roster(self):
        if self.engine is None:
            self.engine = core.Engine()
        self.roster.load(self.engine, lambda i, n: self.jobs.put(("say", None, f"Reading headshots: {i} of {n}")))

    def _roster_ready(self, _):
        n = len(self.roster.people)
        self.status.set("Ready.")
        if self.screen == "home":
            self.show_home()
        elif self.screen == "catalog":
            self.catalog.fill()
        if self.roster.warnings:
            w = self.roster.warnings
            more = f"\n...and {len(w) - 15} more" if len(w) > 15 else ""
            messagebox.showwarning(APP, "Some headshots need a look:\n\n" + "\n".join(w[:15]) + more)

    # ------------------------------------------------------------ importing headshots
    def import_heads(self):
        paths = filedialog.askopenfilenames(title="Choose PDFs or photos of headshots", filetypes=[
            ("PDFs and photos", photo_types((".pdf", *core.IMAGE_TYPES))), ANY_FILE])
        if paths:
            self.import_files(paths)

    def import_files(self, paths):
        def ready(result):
            found, problems = result
            self.status.set(f"Found {len(found)} faces to import.")
            if problems:
                messagebox.showwarning(APP, "\n".join(problems[:15]))
            if found:
                self.importing = ImportWindow(self, found)
        self.run("Reading files...", lambda: importer.read_files(
            self.engine, paths, lambda t: self.jobs.put(("say", None, t))), ready)

    def finish_import(self, people):
        def work():
            importer.save_all(self.heads, people)
            self._load_roster()

        def ready(_):
            self._roster_ready(None)
            if self.faces:
                self._rematch()
            else:
                self.status.set(f"Added {len(people)} people to your catalog.")
        self.run("Saving headshots...", work, ready)

    def reload_heads(self):
        def ready(_):
            self._roster_ready(None)
            if self.faces:
                self._rematch()
        self.run("Reading headshots...", self._load_roster, ready)

    def _rematch(self):
        """Match again, keeping names a person already set or confirmed."""
        kept = [(f, f.name) for f in self.faces if f.sure and f.score >= 1.0]
        core.match(self.faces, self.roster)
        used = {name for _, name in kept}
        for f in self.faces:
            if f.name in used:
                f.name, f.score, f.sure = "", 0.0, False
        for f, name in kept:
            f.name, f.score, f.sure = name, 1.0, True
        self.refresh()

    # ------------------------------------------------------------ photo
    def open_photo(self):
        path = filedialog.askopenfilename(title="Choose the group photo", filetypes=[
            ("Photos", photo_types(core.IMAGE_TYPES)), ANY_FILE])
        if path:
            self.load_photo(path)

    def load_photo(self, path, fresh=False):
        """Open a group photo and start a saved project for it."""
        def work():
            try:
                photo = core.load_image(path)
                mark = projects.fingerprint(path)
            except Exception:
                return None
            old = None if fresh else self.store.find(mark)
            if old:
                return old
            bgr = core.to_bgr(photo)
            faces = self.engine.find_group(bgr)
            core.match(faces, self.roster)
            core.assign_rows(faces)
            return photo, bgr, faces, self.store.create(path, photo, mark)

        def ready(result):
            if result is None:
                self.status.set("")
                messagebox.showerror(APP, "That photo could not be opened. iPhone HEIC photos need to be "
                                          "saved as JPG first (open in Photos, then Save as).")
            elif isinstance(result, dict):
                if messagebox.askyesno(APP, "You already have a saved project for this photo. Open it?\n\n"
                                            "Choose No to start over with a new one. The saved one is kept."):
                    self.open_project(result["key"])
                else:
                    self.load_photo(path, fresh=True)
            else:
                photo, bgr, faces, key = result
                self._begin(key, path, photo, bgr, faces, {"titles": ["", "", self.today]})
                self._resume()
                self.refresh()
                self.next_check()
                self.ask_unknown()
        self.run("Finding faces and matching names...", work, ready)

    def _begin(self, key, path, photo, bgr, faces, d, finished=""):
        """Show a photo in the editor."""
        if self.asking:
            self.asking.top.destroy()
            self.asking = None
        if self.key:
            self.autosave()
        self.loading = True
        self.key, self.path, self.photo, self.bgr, self.faces = key, path, photo, bgr, faces
        self.sel = self.page = None
        self.taught, self.add_new = {}, None
        self.page_turn += 1
        self.finished = finished
        for v, t in zip(self.titles, d.get("titles", [])):
            v.set(t)
        self.couples.set(d.get("couples", True))
        self.trim.set(d.get("trim", True))
        self.row_count.set("Auto")
        self.draw_row.set(1)
        self.loading = False
        self._switch("editor")
        self.set_step("finish" if finished else "names")

    def open_project(self, key):
        """Open a saved project just as it was left."""
        def work():
            info, d = self.store.info(key), self.store.work(key)
            try:
                photo = core.load_image(self.store.path(key, info["photo"]))
                return info, d, photo, core.to_bgr(photo), self._unpack(d["faces"])
            except Exception:
                return None

        def ready(result):
            if result is None:
                self.status.set("")
                messagebox.showerror(APP, "That project could not be opened. Its photo or notes may have been moved or damaged.")
                return
            info, d, photo, bgr, faces = result
            page = info.get("finished") or ""
            if not os.path.exists(os.path.join(self.done, page or "-")):
                page = ""
            self._begin(key, info.get("source") or info["photo"], photo, bgr, faces, d, page)
            if self.step == "names":
                self.next_check()
        self.run("Opening your project...", work, ready)

    @staticmethod
    def _unpack(saved):
        return [core.Face(tuple(x["box"]), np.array(x["sig"], np.float32) if x["sig"] else None, x["name"], x["score"], x["row"],
                          [tuple(g) for g in x["guesses"]], x["sure"], x.get("row_set", False), x.get("checked", False)) for x in saved]

    def _resume(self):
        """Pick up work saved by an earlier version of the app, which kept it beside the finished pages."""
        try:
            with open(os.path.join(self.done, safe_name(os.path.basename(self.path)) + ".progress.json"), encoding="utf-8") as fh:
                d = json.load(fh)
            if d.get("size") != list(self.photo.size) or not messagebox.askyesno(
                    APP, "You worked on this photo before. Continue where you left off?"):
                return
            self.faces = self._unpack(d["faces"])
            for v, t in zip(self.titles, d["titles"]):
                v.set(t)
        except (OSError, ValueError, KeyError, TypeError):
            return

    def autosave(self):
        if not self.key:
            return
        if "save" in self._later:
            self.root.after_cancel(self._later.pop("save"))
        titles = [v.get() for v in self.titles]
        d = {"size": list(self.photo.size), "titles": titles, "couples": self.couples.get(), "trim": self.trim.get(), "faces": [
            {"box": [float(v) for v in f.box], "name": f.name, "score": float(f.score), "row": int(f.row),
             "sure": bool(f.sure), "row_set": f.row_set, "checked": f.checked, "guesses": f.guesses,
             "sig": [round(float(v), 5) for v in f.sig] if f.sig is not None else None} for f in self.faces]}
        self.store.save(self.key, d, title=titles[0].strip(), subtitle=titles[1].strip(), faces=len(self.faces),
                        todo=sum(not f.sure for f in self.faces), finished=self.finished)
        self.saved_note.config(text="\u2713 Saved")

    # ------------------------------------------------------------ drawing
    def fit(self):
        if self.photo is None:
            return
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        self.zoom = max(.01, min(w / self.photo.width, h / self.photo.height))
        self.ox = (self.photo.width - w / self.zoom) / 2
        self.oy = (self.photo.height - h / self.zoom) / 2
        self.draw()

    def draw(self):
        c = self.canvas
        c.delete("all")
        if self.photo is None:
            return
        if self.step == "finish":
            self._draw_page()
            return
        by_row = self.step == "rows" or self.mode.get() == "row"
        w, h, z = c.winfo_width(), c.winfo_height(), self.zoom
        x0, y0 = max(0, int(self.ox)), max(0, int(self.oy))
        x1 = min(self.photo.width, int(self.ox + w / z) + 1)
        y1 = min(self.photo.height, int(self.oy + h / z) + 1)
        if x1 > x0 and y1 > y0:
            size = (max(1, round((x1 - x0) * z)), max(1, round((y1 - y0) * z)))
            view = self.photo.resize(size, Image.BILINEAR, box=(x0, y0, x1, y1), reducing_gap=2)
            self._view = ImageTk.PhotoImage(view)
            c.create_image((x0 - self.ox) * z, (y0 - self.oy) * z, image=self._view, anchor="nw")
        prev = None
        for f in core.in_order(self.faces):
            color = ROW_COLORS[f.row % len(ROW_COLORS)] if by_row else CHECKED if f.sure else GUESSED if f.name else NOBODY
            x, y = (f.box[0] - self.ox) * z, (f.box[1] - self.oy) * z
            bw, bh = f.box[2] * z, f.box[3] * z
            here = ((f.cx - self.ox) * z, (f.cy - self.oy) * z)
            if prev and prev[1] == f.row and by_row:
                c.create_line(*prev[0], *here, fill=color, width=2)
            prev = (here, f.row)
            chosen = f is self.sel
            if by_row:
                c.create_text(x + bw / 2, y - px(9), text=str(f.row + 1), fill=color, font=ui.face(11, "bold"))
            c.create_rectangle(x, y, x + bw, y + bh, outline="white" if chosen else color,
                               width=4 if chosen else 2, dash=() if f.sure or by_row or bw < px(34) else (4, 3))
            if bw > 34 or chosen:
                text = (f.name or "?") + ("" if f.sure or not f.name else " ?")
                font = ui.face(9, "bold")
                c.create_text(x + bw / 2 + 1, y + bh + 9, text=text, fill="black", font=font)
                c.create_text(x + bw / 2, y + bh + 8, text=text, fill="white" if f.sure else "#ffd11a", font=font)

    def refresh(self, save=True):
        """Redraw everything after a change."""
        used = sorted({f.row for f in self.faces})
        for f in self.faces:                       # close gaps in row numbers
            f.row = used.index(f.row)
        self.list.delete(0, "end")
        self.list_faces, last = [], None
        for f in core.in_order(self.faces):
            if f.row != last:
                self.list.insert("end", f"Row {f.row + 1}" + ("  (front)" if f.row == 0 else ""))
                self.list.itemconfig("end", background="#f3f1fa", foreground="#3b2a75", selectbackground="#f3f1fa")
                self.list_faces.append(None)
                last = f.row
            self.list.insert("end", ("  \u2713  " if f.sure else "  ?  ") + (f.name or "Unknown"))
            self.list.itemconfig("end", foreground=ui.TEXT if f.sure else ui.WARN if f.name else ui.BAD)
            self.list_faces.append(f)
        todo, n = sum(not f.sure for f in self.faces), len(self.faces)
        blank = sum(not f.name for f in self.faces)
        self.progress_text.config(text=f"{n - todo} of {n} checked" if todo else f"All {n} names are checked")
        self.progress.show((n - todo) / n if n else 0)
        self.ask_button.set(f"Ask me who {blank} people are" if blank > 1 else "Ask me who 1 person is" if blank else "All names are right", enabled=bool(n))
        self.finish_note.config(text=f"{todo} names still need checking in step 1." if todo else "")
        self.draw()
        self._show_sel()
        if self.photo is not None and self.mode.get() == "pick":
            self.status.set(self.tip())
        if save:
            self.autosave()

    def _show_sel(self):
        f = self.sel
        n = px(104)
        if f is None:
            self.thumb.config(image=ui.shape(self.thumb, n, n, px(12), ui.HOVER, None, "#fbfaff"))
            self.name.set("")
            self.question.config(text="Click a face in the photo")
            self.where.config(text="Green is checked, yellow is a guess, red is unknown.")
            self.yes_button.set("Save name")
            self.row_who.config(text="Click a person in the photo")
            self.row_where.config(text="Then move them forward or back a row.")
            return
        x, y, w, h = f.box
        m = max(w, h) * .45
        crop = self.photo.crop((int(x - m), int(y - m), int(x + w + m), int(y + h + m)))
        self._thumb = ImageTk.PhotoImage(ui.rounded_photo(crop, n, n, px(12), "#fbfaff"))
        self.thumb.config(image=self._thumb)
        self.name.set(f.name)
        self.question.config(text=f.name if f.sure else f"Is this {f.name}?" if f.name else "Who is this?")
        self.where.config(text=f"Row {f.row + 1}" + (" (front)" if f.row == 0 else "") + ("  \u00b7  checked" if f.sure else ""))
        self.yes_button.set("Save" if f.sure else "Yes, that's right" if f.name else "Save name")
        self.row_who.config(text=f.name or "Unknown person")
        self.row_where.config(text=f"In row {f.row + 1}" + (", the front row" if f.row == 0 else ""))
        first = [p for p, _ in f.guesses]
        self.name_box.config(values=first + [p for p in self.roster.people if p not in first])
        if f in self.list_faces:
            i = self.list_faces.index(f)
            self.list.selection_clear(0, "end")
            self.list.selection_set(i)
            self.list.see(i)

    def choose(self, f):
        self.sel = f
        if f is not None:
            # Bring it into view when zoomed in.
            w, h = self.canvas.winfo_width() / self.zoom, self.canvas.winfo_height() / self.zoom
            if not (self.ox < f.cx < self.ox + w and self.oy < f.cy < self.oy + h):
                self.ox, self.oy = f.cx - w / 2, f.cy - h / 2
        self.draw()
        self._show_sel()

    def _list_pick(self, _):
        s = self.list.curselection()
        if s and self.list_faces[s[0]] is not None:
            self.choose(self.list_faces[s[0]])

    # ------------------------------------------------------------ mouse
    def _hint(self):
        mode = self.mode.get()
        if self.photo is not None:
            self.status.set({"pick": self.tip(), "add": "Click the missed face, or drag a box around it.",
                             "row": f"Draw a line through the heads in row {self.draw_row_text()}. It then moves on to the next row back."}[mode])
        self.add_button.set("Click the missed face..." if mode == "add" else "+  Add a missed face", "tonal" if mode == "add" else "plain")
        self.draw_button.set(f"Drawing row {self.draw_row_text()}  (click to stop)" if mode == "row" else "Draw across a row", "primary" if mode == "row" else "outline")
        self.canvas.config(cursor={"pick": "", "add": "crosshair", "row": "pencil"}[mode])
        self.draw()

    def _to_photo(self, e):
        return self.ox + e.x / self.zoom, self.oy + e.y / self.zoom

    def _down(self, e):
        if self.photo is None or self.busy or self.step == "finish":
            return
        self.canvas.focus_set()
        self.press = (e.x, e.y, self.ox, self.oy)
        self.stroke = [(e.x, e.y)]
        self.moved = False

    def _drag(self, e):
        if not self.press:
            return
        x, y, ox, oy = self.press
        if abs(e.x - x) + abs(e.y - y) > 5:
            self.moved = True
        mode = self.mode.get()
        if mode == "pick" and self.moved:
            self.ox, self.oy = ox - (e.x - x) / self.zoom, oy - (e.y - y) / self.zoom
            self.draw()
        elif mode == "row":
            self.canvas.create_line(*self.stroke[-1], e.x, e.y, fill="white", width=4)
            self.stroke.append((e.x, e.y))
        elif mode == "add":
            self.canvas.delete("new")
            self.canvas.create_rectangle(x, y, e.x, e.y, outline="white", width=3, tags="new")

    def _up(self, e):
        if not self.press:
            return
        x, y, _, _ = self.press
        self.press = None
        mode = self.mode.get()
        if mode == "pick":
            if not self.moved:
                at, up = self._to_photo(e)
                near = [(abs(f.cx - at) + abs(f.cy - up), i) for i, f in enumerate(self.faces)
                        if abs(f.cx - at) < f.box[2] * .8 and abs(f.cy - up) < f.box[3] * .8]
                self.choose(self.faces[min(near)[1]] if near else None)
        elif mode == "row":
            self.set_row_from_stroke([(self.ox + a / self.zoom, self.oy + b / self.zoom) for a, b in self.stroke])
        elif mode == "add":
            a, b = self._to_photo(e)
            c, d = self.ox + x / self.zoom, self.oy + y / self.zoom
            box = (min(a, c), min(b, d), abs(a - c), abs(b - d))
            if self.moved and min(box[2:]) * self.zoom > 6:
                self.add_face(self.engine.face_in_box(self.bgr, box))
            else:
                self.add_at(a, b)

    def _double(self, e):
        """Double-click a face with no box to add it."""
        self.press = None
        if self.photo is not None and not self.busy and self.step != "finish" and self.mode.get() == "pick":
            self.add_at(*self._to_photo(e))

    def add_at(self, x, y):
        if not (0 <= x < self.photo.width and 0 <= y < self.photo.height):
            return
        for f in self.faces:
            if abs(f.cx - x) < f.box[2] * .6 and abs(f.cy - y) < f.box[3] * .6:
                self.mode.set("pick")
                self.choose(f)
                return
        # Faces at the same height in the photo are about the same size.
        near = sorted(self.faces, key=lambda f: abs(f.cy - y) * 3 + abs(f.cx - x))[:7]
        size = float(np.median([f.box[2] for f in near])) if near else self.photo.width / 25
        self.add_face(self.engine.face_at(self.bgr, x, y, size))

    def _wheel(self, e):
        much = 1.06 if ui.MAC else 1.2         # a Mac sends many small turns
        self.zoom_by(much if e.delta > 0 else 1 / much, e.x, e.y)

    def zoom_by(self, times, x=None, y=None):
        if self.photo is None or self.step == "finish":
            return
        x = self.canvas.winfo_width() / 2 if x is None else x
        y = self.canvas.winfo_height() / 2 if y is None else y
        at = self.ox + x / self.zoom, self.oy + y / self.zoom
        self.zoom = min(12, max(.05, self.zoom * times))
        self.ox, self.oy = at[0] - x / self.zoom, at[1] - y / self.zoom
        self.draw()

    # ------------------------------------------------------------ choosing rows
    def draw_row_text(self):
        try:
            return str(max(1, int(self.draw_row.get())))
        except (tk.TclError, ValueError):
            return "1"

    def _menu(self, e):
        """Right-click a face: pick its row from a list."""
        if self.photo is None or self.busy or self.step == "finish":
            return
        x, y = self._to_photo(e)
        near = [(abs(f.cx - x) + abs(f.cy - y), i) for i, f in enumerate(self.faces)
                if abs(f.cx - x) < f.box[2] * .8 and abs(f.cy - y) < f.box[3] * .8]
        if not near:
            return
        f = self.faces[min(near)[1]]
        self.choose(f)
        m = self.menu = ui.menu(self.root)
        m.add_command(label=(f.name or "Unknown") + ": choose a row", state="disabled")
        m.add_separator()
        rows = max(o.row for o in self.faces) + 1
        for r in range(rows - 1, -1, -1):          # back row at the top, as in the photo
            label = f"Row {r + 1}" + (" (front)" if r == 0 else " (back)" if r == rows - 1 else "")
            m.add_command(label=("\u2713 " if r == f.row else "    ") + label, command=lambda r=r: self.put_in_row(f, r))
        m.add_separator()
        m.add_command(label="Start a new row just behind this one", command=lambda: self.new_row(f, f.row + 1))
        m.add_command(label="Start a new row just in front of this one", command=lambda: self.new_row(f, f.row))
        m.add_separator()
        m.add_command(label="Not a person", command=self.remove)
        m.tk_popup(e.x_root, e.y_root)

    def put_in_row(self, f, row):
        f.row, f.row_set = max(0, row), True
        self.refresh()

    def new_row(self, f, row):
        for o in self.faces:
            if o.row >= row:
                o.row += 1
        self.put_in_row(f, row)

    def step_row(self, by):
        """Up and Down arrow keys move the chosen face one row back or forward."""
        if self.sel is not None and self.sel.row + by >= 0:
            self.put_in_row(self.sel, self.sel.row + by)

    # ------------------------------------------------------------ changes
    def set_row_from_stroke(self, pts):
        """Every face the drawn line passes through joins the chosen row."""
        try:
            row = max(1, int(self.draw_row.get())) - 1
        except (tk.TclError, ValueError):
            row = 0
        steps, hit = [], 0
        for (a, b), (c, d) in zip(pts, pts[1:]):
            n = max(2, int(max(abs(c - a), abs(d - b)) / 3))
            steps += [(a + (c - a) * t / n, b + (d - b) * t / n) for t in range(n + 1)]
        for f in self.faces:
            x, y, w, h = f.box
            if any(x <= a <= x + w and y <= b <= y + h for a, b in steps):
                f.row, f.row_set = row, True
                hit += 1
        self.refresh()
        if hit:
            self.draw_row.set(row + 2)
            self.status.set(f"{hit} people put in row {row + 1}. Now draw through row {row + 2}, or click Drawing to stop.")

    def add_face(self, f):
        clash = next((o for o in self.faces if abs(o.cx - f.cx) < .4 * o.box[2] and abs(o.cy - f.cy) < .4 * o.box[3]), None)
        if clash:
            self.mode.set("pick")
            self.choose(clash)
            return
        if f.sig is not None:
            solo = [f]
            core.match(solo, self.roster)
            if f.name in {o.name for o in self.faces}:
                f.name, f.score, f.sure = "", 0.0, False
        if self.faces:
            f.row = min(self.faces, key=lambda o: abs(o.cy - f.cy) * 3 + abs(o.cx - f.cx) * .3).row
        self.faces.append(f)
        self.sel = f
        self.mode.set("pick")
        self.refresh()
        self.name_box.focus_set()
        self.status.set("Face added. Type or pick the name on the right.")

    def remove(self):
        if self.sel is not None:
            self.unteach(self.sel)
            self.faces = [f for f in self.faces if f is not self.sel]
            self.sel = None
            self.refresh()

    def apply_name(self, move_on):
        f = self.sel
        if f is None:
            return
        name = core.tidy_name(self.name.get())
        if not self.name_person(f, name, self.root):
            return
        if move_on and name:
            self.next_check()

    def name_person(self, f, name, parent):
        """A person says who this face is. Checks it against the catalog, then learns from it.
        False means they changed their mind."""
        if not name:
            self.set_name(f, "")
            return True
        known, learn = self.roster.find(name), False
        if known:
            # Saying yes to "Is this ...?" already answers the question.
            learn = f.name == known or f.sig is None or self.ask_same(f, known, parent)
            if not learn:
                return False
        elif f.sig is not None:
            if self.add_new is None:
                learn = self.ask_add(f, name, parent)
            else:
                learn = self.add_new
        self.set_name(f, known or name)
        if learn:
            self.teach(f)
        return True

    def teach(self, f):
        """Remember how this person looks here, so the app keeps up as they change."""
        if f.sig is None or not f.name or id(f) in self.taught:
            return False
        tag = safe_name(re.sub(r"[()]", "", os.path.splitext(os.path.basename(self.path))[0]))
        file = self.roster.add(self.photo, f, tag)
        if file:
            self.taught[id(f)] = f.name, file
        return bool(file)

    def unteach(self, f):
        if id(f) in self.taught:
            self.roster.forget(self.taught.pop(id(f))[1])

    def _question(self, parent, title, text, pictures, yes, no, tick=None):
        """A yes or no question with faces. Returns (answer, box ticked)."""
        top = self.question_window = dialog(parent, title)
        ui.label(top, title, 16, "semibold").pack(padx=px(32), pady=(px(22), px(4)))
        ui.label(top, text, 10, color=ui.MUTED, wrap=380).pack(padx=px(32))
        row = tk.Frame(top, bg=ui.WHITE)
        row.pack(pady=px(16), padx=px(32))
        top.pics = []
        for im, under in pictures:
            cell = tk.Frame(row, bg=ui.WHITE)
            cell.pack(side="left", padx=px(8))
            top.pics.append(ImageTk.PhotoImage(ui.rounded_photo(im, px(170), px(170), px(14)), master=top))
            tk.Label(cell, image=top.pics[-1], bg=ui.WHITE, bd=0).pack()
            ui.label(cell, under, 9, color=ui.MUTED).pack(pady=(px(6), 0))
        ticked, said = tk.BooleanVar(master=top), []
        if tick:
            ui.Check(top, tick, ticked).pack(pady=(0, px(12)))

        def answer(v):
            said.append(v)
            top.destroy()
        foot = tk.Frame(top, bg=ui.WHITE)
        foot.pack(fill="x", padx=px(32), pady=(0, px(22)))
        top.yes = ui.Button(foot, yes, lambda: answer(True), "primary")
        top.yes.pack(side="right")
        top.no = ui.Button(foot, no, lambda: answer(False), "plain")
        top.no.pack(side="right", padx=px(6))
        top.bind("<Escape>", lambda e: answer(False))
        top.geometry(f"+{parent.winfo_rootx() + px(40)}+{parent.winfo_rooty() + px(60)}")
        ui.hold(top)
        top.yes.focus_set()
        parent.wait_window(top)
        return bool(said and said[0]), ticked.get() if said else False

    def _face(self, f):
        x, y, w, h = f.box
        m = max(w, h) * .45
        return self.photo.crop((int(x - m), int(y - m), int(x + w + m), int(y + h + m)))

    def headshot(self, name, f=None):
        """The saved picture of a person, rather than the one just learned from this same face."""
        files = self.roster.files().get(self.roster.find(name) or name, [])
        own = self.taught.get(id(f), ("", ""))[1]
        for file in sorted(files, key=lambda x: x == own):
            try:
                with Image.open(os.path.join(self.heads, file)) as im:
                    return ImageOps.exif_transpose(im).convert("RGB")
            except OSError:
                pass
        return None

    def ask_same(self, f, name, parent):
        head = self.headshot(name, f)
        pics = [(self._face(f), "This photo")] + ([(head, "Your headshots")] if head else [])
        return self._question(parent, f"Is this the same {name}?", "You already have a headshot with this name. If it is someone else, choose No and "
                              "add an initial or a last name.", pics, "Yes, same person", "No, someone else")[0]

    def ask_add(self, f, name, parent):
        yes, all_new = self._question(parent, f"Add {name} to your headshots?", "The app will use this picture to recognize them next time.",
                                      [(self._face(f), name)], "Yes, add", "Not now", "Do the same for everyone new in this photo")
        if all_new:
            self.add_new = yes
        return yes

    def set_name(self, f, name):
        if id(f) in self.taught and self.taught[id(f)][0] != name:
            self.unteach(f)                # the earlier name was a mistake
        if f.name != name:
            f.checked = False
        if name:
            f.name, f.score, f.sure = name, 1.0, True
            # The same person cannot also be an unchecked guess elsewhere.
            for o in self.faces:
                if o is not f and o.name == name and not o.sure:
                    o.name, o.score = "", 0.0
        else:
            f.name, f.score, f.sure = "", 0.0, False
        self.refresh()

    def ask_unknown(self):
        if self.photo is None:
            messagebox.showinfo(APP, "Open a group photo first.")
        elif self.asking:
            self.asking.top.lift()
        elif any(not f.name for f in self.faces):
            w = WhoWindow(self)
            self.asking = w if w.top.winfo_exists() else None
        else:
            self.status.set("Everyone has a name. Yellow boxes are guesses to check.")

    def confirm_all(self):
        named = [f for f in self.faces if f.name]
        if not named:
            messagebox.showinfo(APP, "Nobody has a name yet.")
            return
        if self.busy:
            messagebox.showinfo(APP, "Still working. Please wait a moment.")
            return
        if not messagebox.askyesno(APP, f"Are all {len(named)} names right?\n\nThe app will learn how these people look now, "
                                        "so it keeps recognizing them."):
            return
        for f in named:
            f.score, f.sure = 1.0, True
        self.refresh()
        times = Counter(f.name for f in named)
        once = [f for f in named if times[f.name] == 1 and f.sig is not None]
        # A name on a face that looks nothing like that person is left for one-by-one checking.
        good = [f for f in once if self.roster.find(f.name) and self.roster.likeness(f.name, f.sig) >= core.MAYBE]
        new = [f for f in once if not self.roster.find(f.name)]
        if new and messagebox.askyesno(APP, f"{len(new)} of these people are not in your headshots yet. Add them, so the app "
                                            "knows them next time?"):
            good += new

        def work():
            return sum(self.teach(f) for f in good)
        self.run("Learning these faces...", work, lambda n: self.status.set(
            f"Learned from {n} faces." if n else "All names checked."))

    def next_check(self):
        order = core.in_order(self.faces)
        start = next((i + 1 for i, f in enumerate(order) if f is self.sel), 0)
        for f in order[start:] + order[:start]:
            if not f.sure:
                self.choose(f)
                self.name_box.focus_set()
                self.name_box.selection_range(0, "end")
                return

    def redo_rows(self):
        if self.faces:
            v = self.row_count.get()
            if any(f.row_set for f in self.faces) and not messagebox.askyesno(
                    APP, "Work out all the rows again? This replaces the rows you chose by hand."):
                return
            for f in self.faces:
                f.row_set = False
            core.assign_rows(self.faces, None if v == "Auto" else int(v))
            self.refresh()

    def paste_names(self):
        if not self.faces:
            messagebox.showinfo(APP, "Open a group photo first.")
            return
        paste_box(self.root, "Paste names in order",
                  "Paste a list of names, front to back and left to right, separated by commas. "
                  "Check the rows first: names are given out in the order shown in the list on the right.",
                  lambda text, top: self.use_names(core.split_names(text), top))

    def use_names(self, names, parent=None):
        if not names:
            return False
        order = core.in_order(self.faces)
        if len(names) != len(order) and not messagebox.askyesno(
                APP, f"The list has {len(names)} people but the photo has {len(order)} faces, so some names "
                     "will land on the wrong person. Use them anyway?", parent=parent or self.root):
            return False
        for i, f in enumerate(order):
            f.name = names[i] if i < len(names) else ""
            f.score, f.sure = 0.0, False     # still worth a look
        self.refresh()
        return True

    # ------------------------------------------------------------ results
    def remember(self):
        named = [f for f in self.faces if f.name and f.sig is not None]
        twice = {n for n, c in Counter(f.name for f in named).items() if c > 1}
        good = [f for f in named if f.sure and f.name not in twice]
        skipped = len(self.faces) - len(good)
        if not good:
            messagebox.showinfo(APP, "No checked names to remember yet.")
            return
        if not messagebox.askyesno(APP, f"Add {len(good)} checked people to your catalog, so the app "
                                        "knows them in every project?"
                                   + (f"\n\n{skipped} will be skipped (not checked, or the same name twice)." if skipped else "")):
            return
        clash = [f for f in good if (self.roster.likeness(f.name, f.sig) or 1) < DIFFERENT]
        if clash and not messagebox.askyesno(
                APP, "Your catalog already has these names, but the faces look different:\n\n"
                     + "\n".join(f.name for f in clash[:15]) + (f"\n...and {len(clash) - 15} more" if len(clash) > 15 else "")
                     + "\n\nAre they the same people? Choose No to leave these out."):
            good = [f for f in good if f not in clash]
        if good:
            self.learn(good)

    def learn(self, good):
        """Add these faces to Headshots, then read the folder again."""
        tag, photo = re.sub(r"[()]", "", os.path.splitext(os.path.basename(self.path))[0]), self.photo

        def work():
            for f in good:
                self.roster.add(photo, f, safe_name(tag))
            self._load_roster()
        self.run("Saving faces...", work, lambda _: self.status.set(
            f"Catalog updated. The app now knows {len(self.roster.people):,} people."))

    def save(self):
        if not self.faces:
            messagebox.showinfo(APP, "Open a group photo first.")
            return
        if self.busy:
            messagebox.showinfo(APP, "Still working. Please wait a moment.")
            return
        if self.asking:
            self.asking.close()
        if any(not f.checked for f in self.faces):
            w = ReviewWindow(self, self.save_page)
            self.reviewing = w if w.top.winfo_exists() else None
        else:
            self.save_page()

    def save_page(self):
        names = [f.name or "Unknown" for f in core.in_order(self.faces)]
        issues = []
        if names.count("Unknown"):
            issues.append(f"{names.count('Unknown')} faces have no name")
        guess = sum(1 for f in self.faces if f.name and not f.sure)
        if guess:
            issues.append(f"{guess} names have not been checked")
        twice = [n for n, c in Counter(names).items() if c > 1 and n != "Unknown"]
        if twice:
            issues.append("used more than once: " + ", ".join(twice))
        if issues and not messagebox.askyesno(APP, "Before saving:\n\n- " + "\n- ".join(issues) + "\n\nSave anyway?"):
            return
        titles = [v.get().strip() for v in self.titles]
        base = os.path.join(self.done, safe_name(" - ".join(t for t in titles if t)))
        mine = (self.store.info(self.key) or {}).get("finished") if self.key else ""
        if os.path.exists(base + ".pdf") and mine != os.path.basename(base) + ".pdf" and not messagebox.askyesno(
                APP, f"Replace the finished page already saved as\n{os.path.basename(base)}.pdf?"):
            return
        self.write(base, titles, names)
        self.finished = os.path.basename(base) + ".pdf"
        self.autosave()
        self._show_finished()
        self.status.set(f"Saved: {os.path.basename(base)}. It opens as a PDF.")
        open_file(base + ".pdf")

    def write(self, base, titles, names):
        listed = core.join_couples(names) if self.couples.get() else names
        photo = core.trim(self.photo, self.faces) if self.trim.get() else self.photo
        page = core.make_page(photo, titles, listed)
        try:
            page.save(base + ".pdf", resolution=300, quality=95)
        except PermissionError:
            raise PermissionError("The PDF is open in another program. Close it and save again.")
        page.save(base + ".jpg", quality=95, dpi=(300, 300))
        with open(base + ".txt", "w", encoding="utf-8-sig") as fh:
            fh.write("\n".join(t for t in titles if t) + "\n\nFront to Back, L to R\n\n" + ", ".join(listed) + "\n")


def dialog(parent, title, resizable=False):
    top = tk.Toplevel(parent, bg=ui.WHITE)
    top.title(title)
    top.transient(parent)
    top.resizable(resizable, resizable)
    return top


def paste_box(parent, title, text, use):
    """A window to paste a list into. `use` gets the text and says whether it was accepted."""
    top = dialog(parent, title)
    ui.label(top, title, 15, "semibold").pack(anchor="w", padx=px(24), pady=(px(20), px(4)))
    ui.label(top, text, 10, color=ui.MUTED, wrap=520).pack(anchor="w", padx=px(24))
    box = tk.Text(top, width=70, height=13, wrap="word", font=ui.face(10), relief="flat", padx=px(12), pady=px(10),
                  highlightthickness=1, highlightbackground="#c6c8d1", highlightcolor=ui.ACCENT)
    box.pack(padx=px(24), pady=px(14))
    f = tk.Frame(top, bg=ui.WHITE)
    f.pack(fill="x", padx=px(24), pady=(0, px(20)))
    ui.Button(f, "Use these names", lambda: use(box.get("1.0", "end"), top) and top.destroy(), "primary").pack(side="right")
    ui.Button(f, "Cancel", top.destroy, "plain").pack(side="right", padx=px(6))
    box.focus_set()
    return top


class Catalog:
    """Every saved headshot, with search. Only the pictures on screen are drawn, so it can be huge."""

    def __init__(self, app):
        self.app = app
        page = self.page = tk.Frame(app.root, bg=ui.PAGE)
        head = tk.Frame(page, bg=ui.PAGE)
        head.pack(fill="x", padx=px(24), pady=(px(14), px(8)))
        ui.Button(head, "\u2190  Home", app.go_home, "plain").pack(side="left")
        ui.label(head, "Headshot catalog", 16, "semibold").pack(side="left", padx=px(8))
        self.count = ui.label(head, "", 10, color=ui.MUTED)
        self.count.pack(side="left", padx=px(8))
        ui.Button(head, "Add headshots", app.import_heads, "primary").pack(side="right")
        self.query = tk.StringVar(master=app.root)
        self.search = ui.Field(head, self.query, "Search by name")
        self.search.config(width=px(260))
        self.search.pack(side="right", padx=px(12))
        bar = ttk.Scrollbar(page, style="Desk.Vertical.TScrollbar")
        bar.pack(side="right", fill="y")
        c = self.canvas = tk.Canvas(page, bg=ui.PAGE, highlightthickness=0, yscrollincrement=px(30))
        c.pack(fill="both", expand=True)
        bar.config(command=lambda *a: (c.yview(*a), self.draw()))
        c.config(yscrollcommand=bar.set)
        c.bind("<Configure>", lambda e: self.layout())
        ui.on_wheel(c, lambda e: (c.yview_scroll(-3 if e.delta > 0 else 3, "units"), self.draw()))
        c.bind("<Button-1>", self.click)
        ui.on_right_click(c, self.click)
        self.query.trace_add("write", lambda *a: self.filter())
        self.files, self.shown, self.pics = {}, [], {}
        self.across, self.turn = 1, 0

    def fill(self):
        self.files = self.app.roster.files()
        self.pics.clear()
        self.filter(keep=True)
        self.app.status.set("Click a person to rename or remove them. The app learns new looks as you confirm names.")

    def filter(self, keep=False):
        words = self.query.get().lower().split()
        self.shown = [p for p in self.files if all(t in p.lower() for t in words)]
        n = len(self.files)
        self.count.config(text=f"{len(self.shown):,} of {n:,}" if words else "1 person" if n == 1 else f"{n:,} people")
        if not keep:
            self.canvas.yview_moveto(0)
        self.layout()

    def layout(self):
        c = self.canvas
        w = c.winfo_width()
        self.cell = px(150), px(178)
        self.across = max(1, (w - px(40)) // self.cell[0])
        self.left = (w - self.across * self.cell[0]) // 2
        rows = -(-len(self.shown) // self.across)
        c.config(scrollregion=(0, 0, w, max(c.winfo_height(), rows * self.cell[1] + px(30))))
        self.draw()

    def draw(self):
        c = self.canvas
        c.delete("all")
        self.turn += 1
        if not self.shown:
            c.create_text(c.winfo_width() / 2, px(120), fill=ui.MUTED, font=ui.face(12),
                          text="No one by that name." if self.files else "Nobody here yet. Click Add headshots to start your catalog.")
            return
        w, h = self.cell
        n = px(126)
        top = c.canvasy(0)
        first = max(0, int(top // h)) * self.across
        last = (int((top + c.winfo_height()) // h) + 1) * self.across
        blank = ui.shape(c, n, n, px(14), "#e6e7ee", None, ui.PAGE)
        todo = []
        for i in range(first, min(last, len(self.shown))):
            name = self.shown[i]
            x, y = self.left + (i % self.across) * w + w // 2, (i // self.across) * h + px(8)
            item = c.create_image(x, y, image=self.pics.get(name, blank), anchor="n")
            if name not in self.pics:
                todo.append((item, name))
            c.create_text(x, y + n + px(8), text=name if len(name) < 21 else name[:19] + "...", fill=ui.TEXT, font=ui.face(10), anchor="n")
        self.load(todo, self.turn)

    def load(self, todo, turn):
        """Read pictures a few at a time so scrolling stays smooth."""
        if turn != self.turn:
            return
        if len(self.pics) > 400:
            self.pics = dict(list(self.pics.items())[-200:])
        n = px(126)
        for item, name in todo[:4]:
            try:
                with Image.open(os.path.join(self.app.heads, self.files[name][0])) as im:
                    im.draft("RGB", (n * 2, n * 2))
                    im = ImageOps.exif_transpose(im)
                    im.thumbnail((n * 3, n * 3))
                    self.pics[name] = ImageTk.PhotoImage(ui.rounded_photo(im, n, n, px(14), ui.PAGE), master=self.app.root)
                self.canvas.itemconfig(item, image=self.pics[name])
            except (OSError, ValueError, KeyError):
                pass
        if todo[4:]:
            self.app.root.after(5, lambda: self.load(todo[4:], turn))

    def at(self, e):
        x, y = e.x - self.left, self.canvas.canvasy(e.y)
        i = int(y // self.cell[1]) * self.across + int(x // self.cell[0])
        return self.shown[i] if 0 <= x < self.across * self.cell[0] and 0 <= i < len(self.shown) else None

    def click(self, e):
        self.canvas.focus_set()
        name = self.at(e)
        if not name:
            return
        m = self.menu = ui.menu(self.app.root)
        m.add_command(label=name, state="disabled")
        m.add_separator()
        m.add_command(label="Rename...", command=lambda: self.ask_name(name))
        m.add_command(label="Remove from catalog...", command=lambda: self.remove(name))
        m.tk_popup(e.x_root, e.y_root)

    def ask_name(self, name):
        top = self.asking = dialog(self.app.root, "Rename")
        ui.label(top, "Rename", 15, "semibold").pack(anchor="w", padx=px(24), pady=(px(20), px(10)))
        v = self.new_name = tk.StringVar(master=top, value=name)
        f = ui.Field(top, v, "Name")
        f.config(width=px(320))
        f.pack(padx=px(24))
        go = lambda e=None: self.rename(name, v.get(), top) and top.destroy()
        f.entry.bind("<Return>", go)
        row = tk.Frame(top, bg=ui.WHITE)
        row.pack(fill="x", padx=px(24), pady=px(18))
        ui.Button(row, "Save", go, "primary").pack(side="right")
        ui.Button(row, "Cancel", top.destroy, "plain").pack(side="right", padx=px(6))
        top.geometry(f"+{self.app.root.winfo_rootx() + px(320)}+{self.app.root.winfo_rooty() + px(200)}")
        f.entry.focus_set()
        f.entry.selection_range(0, "end")

    def rename(self, old, new, parent=None):
        new = core.tidy_name(new)
        if not new or new == old:
            return True
        if any(p.lower() == new.lower() and p != old for p in self.files):
            messagebox.showinfo(APP, f"Your catalog already has {new}. Add an initial or a last name to tell them apart.",
                                parent=parent or self.app.root)
            return False
        if self.app.busy:
            messagebox.showinfo(APP, "Still working. Please wait a moment.", parent=parent or self.app.root)
            return False
        self.app.roster.rename(old, new)
        self.app.reload_heads()
        return True

    def remove(self, name):
        if not self.app.busy and messagebox.askyesno(
                APP, f"Remove {name} from your catalog?\n\nTheir headshot will be deleted for good, and new projects will not "
                     "recognize them. Projects you already have are not changed."):
            self.app.roster.remove(name)
            self.app.reload_heads()


class ImportWindow:
    """Check each headshot and its name before anything is saved."""

    def __init__(self, app, found):
        self.app, self.found = app, found
        top = self.top = dialog(app.root, "Check the headshots", True)
        top.geometry(f"{px(880)}x{min(px(720), app.root.winfo_screenheight() - 120)}")
        ui.label(top, "Does each name match its face?", 16, "semibold").pack(anchor="w", padx=px(24), pady=(px(20), px(4)))
        ui.label(top, "Fix any that are wrong, and write names the way you want them on the page, such as 'Elder Doe'. "
                      "Clear a name to leave that person out. Yellow means the same name is used twice.",
                 10, color=ui.MUTED, wrap=820).pack(anchor="w", padx=px(24), pady=(0, px(10)))
        foot = tk.Frame(top, bg=ui.WHITE)
        foot.pack(side="bottom", fill="x", padx=px(24), pady=px(14))
        tk.Frame(top, bg=ui.LINE, height=1).pack(side="bottom", fill="x")
        self.count = tk.StringVar(master=top)
        ui.label(foot, var=self.count, color=ui.MUTED).pack(side="left")
        ui.Button(foot, "Save these people", self.save, "primary").pack(side="right")
        ui.Button(foot, "Cancel", top.destroy, "plain").pack(side="right", padx=px(6))
        ui.Button(foot, "Fill names from a list", self.fill, "tonal").pack(side="right")
        bar = ttk.Scrollbar(top)
        bar.pack(side="right", fill="y")
        canvas = tk.Canvas(top, yscrollcommand=bar.set, highlightthickness=0, bg=ui.WHITE)
        canvas.pack(fill="both", expand=True)
        bar.config(command=canvas.yview)
        grid = tk.Frame(canvas, bg=ui.WHITE)
        canvas.create_window(px(12), 0, window=grid, anchor="nw")
        grid.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        wheel = lambda e: canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")
        ui.on_wheel(top, wheel)
        self.pics, self.names, self.boxes = [], [], []
        self.titling, self.asked = None, False
        for i, f in enumerate(found):
            cell = tk.Frame(grid, bg=ui.WHITE, padx=px(9), pady=px(9))
            cell.grid(row=i // 5, column=i % 5)
            pic = ImageTk.PhotoImage(ui.rounded_photo(f.image, px(136), px(136), px(12)), master=top)
            self.pics.append(pic)
            tk.Label(cell, image=pic, bg=ui.WHITE, bd=0).pack(pady=(0, px(6)))
            v = tk.StringVar(master=top, value=f.name)
            box = tk.Entry(cell, textvariable=v, width=20, justify="center", relief="flat", font=ui.face(10),
                           highlightthickness=1, highlightbackground="#c6c8d1", highlightcolor=ui.ACCENT)
            box.pack(ipady=px(4))
            box.bind("<FocusIn>", lambda e, c=cell: self._see(canvas, grid, c))
            v.trace_add("write", lambda *a: self.check())
            self.names.append(v)
            self.boxes.append(box)
        self.check()

    def _see(self, canvas, grid, cell):
        """Keep the box being typed in on screen when tabbing."""
        total = max(1, grid.winfo_height())
        top, bottom = (v * total for v in canvas.yview())
        y0, y1 = cell.winfo_y(), cell.winfo_y() + cell.winfo_height()
        if y0 < top:
            canvas.yview_moveto(y0 / total)
        elif y1 > bottom:
            canvas.yview_moveto((y1 - (bottom - top)) / total)

    def values(self):
        return [core.tidy_name(v.get()) for v in self.names]

    def check(self):
        names = self.values()
        times = Counter(n.lower() for n in names if n)
        for n, b in zip(names, self.boxes):
            b.config(bg="#ffe27a" if times.get(n.lower(), 0) > 1 else "white" if n else "#f3d0d0")
        blank = names.count("")
        self.count.set(f"{len(names) - blank} named" + (f", {blank} with no name (left out)" if blank else ""))
        return [n for n, c in times.items() if c > 1]

    def fill(self):
        paste_box(self.top, "Fill names from a list",
                  "Paste the names in the same order as the faces, left to right and top to bottom, one name on each line.",
                  self.use_list)

    def use_list(self, text, parent=None):
        names = [importer.clean_name(t) for t in text.splitlines() if t.strip()]
        if not names:
            return False
        if len(names) != len(self.names) and not messagebox.askyesno(
                APP, f"The list has {len(names)} names but there are {len(self.names)} faces, so some names "
                     "will land on the wrong person. Use them anyway?", parent=parent or self.top):
            return False
        for v, n in zip(self.names, names):
            v.set(n)
        return True

    def save(self):
        twice = self.check()
        if twice:
            messagebox.showwarning(APP, "These names are used more than once. Add an initial, such as "
                                        "'Elder J. Doe', or clear one of them:\n\n" + "\n".join(twice[:15]),
                                   parent=self.top)
            return
        people = [(n, f.image) for n, f in zip(self.values(), self.found) if n]
        if not people:
            messagebox.showinfo(APP, "No names filled in yet.", parent=self.top)
            return
        if self.app.busy:
            messagebox.showinfo(APP, "Still working. Please wait a moment.", parent=self.top)
            return
        plain = [i for i, n in enumerate(self.values()) if n and not core.HAS_TITLE.match(n)]
        if plain and not self.asked:
            answer = messagebox.askyesnocancel(
                APP, "Do any of these people have titles, such as Elder, Sister or Doctor?\n\n"
                     "Yes shows you each person so you can pick one. The title takes the place of the first name.\n"
                     "No saves the names as they are.", parent=self.top)
            if answer is None:
                return
            if answer:
                self.titling = TitleWindow(self, plain)
                return
        clash = self.strangers(people)
        if clash:
            if not messagebox.askyesno(
                    APP, "Your catalog already has these names, but the faces look different:\n\n" + "\n".join(clash[:15])
                         + (f"\n...and {len(clash) - 15} more" if len(clash) > 15 else "")
                         + "\n\nAre they the same people? Yes updates their headshots. If not, choose No and add an "
                           "initial or a last name, such as 'Elder J. Doe'.", parent=self.top):
                return
        self.top.destroy()
        self.app.finish_import(people)

    def use_titles(self, names):
        """The titles are picked. Put the new names in the boxes, then carry on saving."""
        for i, n in names.items():
            self.names[i].set(n)
        self.asked = True
        self.save()

    def strangers(self, people):
        """Names already in the catalog that belong to a different face."""
        have, out = {p.lower() for p in self.app.roster.people}, []
        self.top.config(cursor="watch")
        self.top.update_idletasks()
        for name, picture in people:
            if name.lower() in have:
                seen = self.app.engine.find_one(core.to_bgr(picture.convert("RGB")))
                if seen and self.app.roster.likeness(name, seen[0].sig) < DIFFERENT:
                    out.append(name)
        self.top.config(cursor="")
        return out


class TitleWindow:
    """Goes through new headshots one at a time to give people titles: 'John Doe' -> 'Elder Doe'."""
    TITLES = ("Elder", "Sister", "President", "Brother", "Doctor")

    def __init__(self, owner, which):
        self.owner, self.which = owner, which
        self.names = owner.values()
        self.at, self.picked = 0, {}            # place in the list -> (title, last name)
        top = self.top = dialog(owner.top, "Titles")
        head = tk.Frame(top, bg=ui.WHITE)
        head.pack(fill="x", padx=px(32), pady=(px(20), px(6)))
        self.count = ui.label(head, "", 10, color=ui.MUTED)
        self.count.pack(side="left")
        self.back = ui.Button(head, "Go back one", self.undo, "plain", small=True)
        self.back.pack(side="right")
        self.bar = ui.Bar(top)
        self.bar.pack(fill="x", padx=px(32))
        self.title = ui.label(top, "", 18, "semibold", wrap=480)
        self.title.pack(padx=px(32), pady=(px(16), px(12)))
        self.pic = tk.Label(top, bg=ui.WHITE, bd=0)
        self.pic.pack()
        grid = tk.Frame(top, bg=ui.WHITE)
        grid.pack(fill="x", padx=px(32), pady=(px(18), px(4)))
        self.buttons = {}
        for i, t in enumerate((*self.TITLES, "")):
            grid.columnconfigure(i % 2, weight=1, uniform="titles", minsize=px(240))
            b = self.buttons[t] = ui.Button(grid, t or "No title", lambda t=t: self.pick(t), "tonal" if t else "outline")
            b.grid(row=i // 2, column=i % 2, sticky="ew", padx=px(4), pady=px(4))
        more = tk.Frame(top, bg=ui.WHITE)
        more.pack(fill="x", padx=px(36), pady=(px(8), 0))
        self.last, self.other = tk.StringVar(master=top), tk.StringVar(master=top)
        for i, (text, v, hint) in enumerate((("Last name", self.last, ""), ("A different title", self.other, "Such as: Coach"))):
            more.columnconfigure(i, weight=1, uniform="more")
            ui.label(more, text, 9, "semibold", ui.MUTED).grid(row=0, column=i, sticky="w", padx=px(4), pady=(0, px(3)))
            field = ui.Field(more, v, hint)
            field.config(width=px(150))
            field.grid(row=1, column=i, sticky="ew", padx=px(4))
        field.entry.bind("<Return>", lambda e: self.pick_other())
        self.use = ui.Button(more, "Use it", self.pick_other, "tonal")
        self.use.grid(row=1, column=2, padx=px(4))
        self.last.trace_add("write", lambda *a: self.words())
        self.other.trace_add("write", lambda *a: self.words())
        self.rest = ui.Button(top, "No titles for everyone left", self.finish, "plain", small=True)
        self.rest.pack(pady=(px(12), px(18)))
        top.geometry(f"+{owner.top.winfo_rootx() + px(120)}+{max(0, owner.top.winfo_rooty() - px(20))}")
        self.show()
        ui.hold(top)

    def show(self):
        i = self.which[self.at]
        name, found = self.names[i], self.owner.found[i]
        self.count.config(text=f"{self.at + 1} of {len(self.which)}")
        self.bar.show(self.at / len(self.which))
        self.back.set(enabled=self.at > 0)
        self.title.config(text=f"Does {name} have a title?")
        self.shown = ImageTk.PhotoImage(ui.rounded_photo(found.image, px(230), px(230), px(16)), master=self.top)
        self.pic.config(image=self.shown)
        title, last = self.picked.get(i, ("", core.last_name(name, found.full)))
        self.other.set(title if title not in self.TITLES else "")
        self.last.set(last)
        self.top.focus_set()

    def words(self):
        """The buttons show the name each one would give."""
        last = self._last()
        for t, b in self.buttons.items():
            if t:
                name = f"{t} {last}"
                b.set(name if len(name) < 27 else name[:25] + "...")
        self.use.set(enabled=bool(self.other.get().strip()))

    def _last(self):
        i = self.which[self.at]
        return re.sub(r"\s+", " ", self.last.get()).strip() or core.last_name(self.names[i], self.owner.found[i].full)

    def pick(self, title):
        self.picked[self.which[self.at]] = (title, self._last())
        self.at += 1
        if self.at == len(self.which):
            self.finish()
        else:
            self.show()

    def pick_other(self):
        title = re.sub(r"[,\s]+", " ", self.other.get()).strip()
        if title:
            self.pick(title)

    def undo(self):
        if self.at:
            self.at -= 1
            self.show()

    def finish(self):
        """Anyone not reached keeps their name. Closing the window instead changes nothing."""
        done = self.which[:self.at]
        rows = [i for i, n in enumerate(self.names) if n]
        new = core.with_titles([(self.names[i], *(self.picked[i] if i in done else ("", ""))) for i in rows])
        self.top.destroy()
        self.owner.use_titles(dict(zip(rows, new)))


class ReviewWindow:
    """The last check before a page is made: each face beside that person's headshot."""

    def __init__(self, app, done):
        self.app, self.done = app, done
        self.face, self.past = None, []
        top = self.top = dialog(app.root, "Check everyone")
        top.protocol("WM_DELETE_WINDOW", self.stop)
        self.total = len(app.faces)
        head = tk.Frame(top, bg=ui.WHITE)
        head.pack(fill="x", padx=px(32), pady=(px(20), px(6)))
        self.count = ui.label(head, "", 10, color=ui.MUTED)
        self.count.pack(side="left")
        self.back = ui.Button(head, "Go back one", self.undo, "plain", small=True)
        self.back.pack(side="right")
        self.bar = ui.Bar(top)
        self.bar.pack(fill="x", padx=px(32))
        self.title = ui.label(top, "", 18, "semibold")
        self.title.pack(pady=(px(16), px(12)))
        row = tk.Frame(top, bg=ui.WHITE)
        row.pack(padx=px(32))
        self.pics, self.under = [], []
        for i in (0, 1):
            cell = tk.Frame(row, bg=ui.WHITE)
            cell.grid(row=0, column=i, padx=px(8))
            self.pics.append(tk.Label(cell, bg=ui.WHITE, bd=0, compound="center", fg=ui.MUTED, font=ui.face(11)))
            self.pics[-1].pack()
            self.under.append(ui.label(cell, "", 10, color=ui.MUTED))
            self.under[-1].pack(pady=(px(6), 0))
        # yes or no
        self.ask = tk.Frame(top, bg=ui.WHITE)
        line = tk.Frame(self.ask, bg=ui.WHITE)
        line.pack()
        self.no_button = ui.Button(line, "No", self.no, "outline")
        self.no_button.config(width=px(130))
        self.no_button.pack(side="left", padx=px(6))
        self.yes_button = ui.Button(line, "Yes, correct", self.yes, "primary")
        self.yes_button.config(width=px(220))
        self.yes_button.pack(side="left", padx=px(6))
        self.rest = ui.Button(self.ask, "Everyone left is right", self.skip_rest, "plain", small=True)
        self.rest.pack(pady=(px(10), 0))
        # who is it, then?
        self.fix = tk.Frame(top, bg=ui.WHITE)
        self.others = tk.Frame(self.fix, bg=ui.WHITE)
        self.others.pack()
        ui.label(self.fix, "Or type the right name", 10, color=ui.MUTED).pack(anchor="w", pady=(px(10), px(4)))
        self.name = tk.StringVar(master=top)
        self.box = ttk.Combobox(self.fix, textvariable=self.name, font=ui.face(12), width=38)
        self.box.pack(fill="x")
        self.suggest = ui.Suggest(self.box, self.name, lambda: app.roster.people, self.rename)
        ui.Button(self.fix, "Save name", self.rename, "primary").pack(fill="x", pady=(px(10), px(6)))
        line = tk.Frame(self.fix, bg=ui.WHITE)
        line.pack()
        ui.Button(line, "I don't know", self.unknown, "plain", small=True).pack(side="left")
        ui.Button(line, "Not a person", self.not_person, "plain", small=True).pack(side="left", padx=px(4))
        top.geometry(f"+{app.root.winfo_rootx() + max(0, (app.root.winfo_width() - px(560)) // 2)}+{app.root.winfo_rooty() + px(20)}")
        ui.hold(top)
        self.next()

    def waiting(self):
        return [f for f in core.in_order(self.app.faces) if not f.checked]

    def next(self):
        todo = self.waiting()
        if not todo:
            self.finish()
        else:
            self.show(todo[0])

    def show(self, f):
        self.face = f
        self.app.choose(f)
        left = len(self.waiting())
        total = max(1, len(self.app.faces))
        self.count.config(text=f"{total - left + 1} of {total}   \u00b7   Row {f.row + 1}")
        self.bar.show((total - left) / total)
        self.back.set(enabled=bool(self.past))
        n = px(230)
        self.shown = [ImageTk.PhotoImage(ui.rounded_photo(self.app._face(f), n, n, px(16)), master=self.top)]
        self.pics[0].config(image=self.shown[0])
        self.under[0].config(text="Group photo")
        if not f.name:
            self.no()
            return
        self.fix.pack_forget()
        self.title.config(text=f"Is this {f.name}?")
        head = self.app.headshot(f.name, f)
        self.shown.append(ImageTk.PhotoImage(ui.rounded_photo(head, n, n, px(16)), master=self.top) if head else
                          ui.shape(self.top, n, n, px(16), ui.HOVER, None, ui.WHITE))
        self.pics[1].config(image=self.shown[1], text="" if head else "No headshot yet")
        self.under[1].config(text=f.name)
        self.pics[1].master.grid()
        if not self.ask.winfo_manager():
            self.ask.pack(padx=px(32), pady=(px(20), px(20)))
        self.rest.set(enabled=left > 1)
        self.yes_button.focus_set()
        ui.refresh_soon(self.top)

    def _settle(self, f):
        """This face is dealt with. On to the next one."""
        f.checked = True
        self.past.append(f)
        self.app.refresh()
        ui.hold(self.top)
        self.next()

    def yes(self):
        f = self.face
        f.score, f.sure = 1.0, True
        if self.app.roster.find(f.name):
            self.app.teach(f)
        self._settle(f)

    def no(self):
        """Offer the next best matches, or ask for the name."""
        f = self.face
        self.ask.pack_forget()
        self.pics[1].master.grid_remove()
        self.title.config(text="Who is this?")
        for w in self.others.winfo_children():
            w.destroy()
        self.small, self.choices = [], [n for n, _ in f.guesses if n != f.name and self.app.roster.find(n)][:4]
        if self.choices:
            ui.label(self.others, "Is it one of these?", 10, color=ui.MUTED).grid(row=0, column=0, columnspan=4, pady=(0, px(6)))
        for i, name in enumerate(self.choices):
            head = self.app.headshot(name)
            n = px(96)
            self.small.append(ImageTk.PhotoImage(ui.rounded_photo(head, n, n, px(12)), master=self.top) if head else
                              ui.shape(self.top, n, n, px(12), ui.HOVER, None, ui.WHITE))
            b = tk.Label(self.others, image=self.small[-1], text=name if len(name) < 17 else name[:15] + "...", compound="top", bg=ui.WHITE,
                         fg=ui.TEXT, font=ui.face(9), cursor="hand2", bd=0, pady=px(4))
            b.grid(row=1, column=i, padx=px(6))
            b.bind("<Button-1>", lambda e, name=name: self.pick(name))
        self.box.config(values=self.choices + [p for p in self.app.roster.people if p not in self.choices])
        self.name.set("")
        if not self.fix.winfo_manager():
            self.fix.pack(padx=px(32), pady=(px(16), px(20)))
        self.box.focus_set()
        ui.refresh_soon(self.top)

    def _free(self, name):
        """If the name is on another face, ask whether to move it here."""
        for o in self.app.faces:
            if o is not self.face and o.name.lower() == name.lower():
                if o.sure and not messagebox.askyesno(
                        APP, f"{o.name} is on another face in this photo. Move the name to this face instead?\n\n"
                             "The app will ask you who the other person is.", parent=self.top):
                    return False
                self.app.set_name(o, "")
        return True

    def pick(self, name):
        """One of the pictures was clicked, so the faces have already been compared."""
        if self._free(name):
            self.app.set_name(self.face, name)
            self.app.teach(self.face)
            self._settle(self.face)

    def rename(self):
        name = core.tidy_name(self.name.get())
        if name and self._free(name):
            if self.app.name_person(self.face, name, self.top):
                self._settle(self.face)
            else:
                ui.hold(self.top)
                self.box.focus_set()

    def unknown(self):
        self.app.set_name(self.face, "")
        self._settle(self.face)

    def not_person(self):
        self.app.sel = self.face
        self.app.remove()
        self.next()

    def undo(self):
        while self.past:
            f = self.past.pop()
            if f in self.app.faces:
                f.checked = False
                self.show(f)
                return

    def skip_rest(self):
        todo = self.waiting()
        if messagebox.askyesno(APP, f"Mark the other {len(todo)} people as right without checking them one by one?", parent=self.top):
            self.all_right()

    def all_right(self):
        todo = self.waiting()
        for f in todo:
            f.checked = True
            if f.name:
                f.score, f.sure = 1.0, True
        self.app.refresh()
        self.finish([f for f in todo if f.sig is not None and (self.app.roster.likeness(f.name, f.sig) or 0) >= core.MAYBE])

    def stop(self):
        self.app.reviewing = None
        self.top.destroy()
        self.app.autosave()
        self.app.status.set("Your checks are saved. Click Check everyone and save to carry on.")

    def finish(self, learn=()):
        self.app.reviewing = None
        self.top.destroy()
        self.app.refresh()
        if self.app.step == "finish":
            self.app._make_page()
        for f in learn:
            self.app.teach(f)
        self.done()


class WhoWindow:
    """Asks 'Who is this?' for each face the app does not know."""

    def __init__(self, app):
        self.app = app
        self.skipped = []
        self.face = None
        top = self.top = tk.Toplevel(app.root)
        top.title("Who is this?")
        top.transient(app.root)
        top.resizable(False, False)
        top.protocol("WM_DELETE_WINDOW", self.close)
        top.configure(bg=ui.WHITE)
        ui.label(top, "Who is this?", 20, "semibold").pack(pady=(px(20), px(2)))
        self.left = tk.StringVar(master=top)
        ui.label(top, var=self.left, color=ui.MUTED).pack(pady=(0, px(12)))
        self.pic = tk.Label(top, bg=ui.WHITE, bd=0)
        self.pic.pack(padx=px(40))
        self.name = tk.StringVar(master=top)
        self.box = ttk.Combobox(top, textvariable=self.name, width=30, font=ui.face(12))
        self.box.pack(padx=px(40), pady=(px(16), px(8)), fill="x")
        self.suggest = ui.Suggest(self.box, self.name, lambda: app.roster.people, self.answer)
        ui.Button(top, "Save name", self.answer, "primary").pack(fill="x", padx=px(40), pady=(px(10), px(6)))
        f = tk.Frame(top, bg=ui.WHITE)
        f.pack(pady=(0, px(16)))
        ui.Button(f, "I don't know", self.skip, "plain", small=True).pack(side="left")
        ui.Button(f, "Not a person", self.not_person, "plain", small=True).pack(side="left", padx=px(4))
        ui.Button(f, "Stop asking", self.close, "plain", small=True).pack(side="left")
        top.geometry(f"+{app.root.winfo_rootx() + 60}+{app.root.winfo_rooty() + 90}")
        self.next()

    def waiting(self):
        return [f for f in core.in_order(self.app.faces) if not f.name and f not in self.skipped]

    def next(self):
        todo = self.waiting()
        if not todo:
            self.close()
            return
        f = self.face = todo[0]
        self.app.choose(f)
        x, y, w, h = f.box
        m = max(w, h) * .7
        crop = self.app.photo.crop((int(x - m), int(y - m), int(x + w + m), int(y + h + m)))
        k = 300 / max(crop.size)
        crop = crop.resize((max(1, round(crop.width * k)), max(1, round(crop.height * k))), Image.LANCZOS)
        at = ((x - int(x - m)) * k, (y - int(y - m)) * k)
        ImageDraw.Draw(crop).rounded_rectangle((*at, at[0] + w * k, at[1] + h * k), 14, outline="#ffd43b", width=4)
        self._pic = ImageTk.PhotoImage(ui.rounded_photo(crop, px(280), px(280), px(16)), master=self.top)
        self.pic.config(image=self._pic)
        more = len(todo) - 1
        self.left.set(f"Row {f.row + 1} from the front. " + (f"{more} more to go." if more else "This is the last one."))
        taken = {o.name for o in self.app.faces if o.sure}
        first = [n for n, _ in f.guesses if n not in taken]
        self.box.config(values=first + [p for p in self.app.roster.people if p not in first and p not in taken])
        self.name.set("")
        self.box.focus_set()

    def answer(self):
        name = core.tidy_name(self.name.get())
        if not name:
            return
        f = self.face
        if any(o.name == name and o.sure for o in self.app.faces if o is not f) and not messagebox.askyesno(
                APP, f"{name} is already in this photo. Use the name twice? If they are two people, "
                     "add an initial instead, such as 'Elder J. Doe'.", parent=self.top):
            return
        if self.app.name_person(f, name, self.top):
            self.next()
        else:
            self.box.focus_set()
            self.box.icursor("end")

    def skip(self):
        self.skipped.append(self.face)
        self.next()

    def not_person(self):
        self.app.sel = self.face
        self.app.remove()
        self.next()

    def close(self):
        self.app.asking = None
        self.top.destroy()
        self.app.next_check()


def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    try:                    # show our own icon on the taskbar, not Python's
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except (AttributeError, OSError):
        pass
    hide_app_files()
    root = tk.Tk() if ui.WINDOWS else tk.Tk(className=APP_ID)
    try:
        root.iconbitmap(default=core.resource("icon.ico"))
    except tk.TclError:
        pass
    App(root)
    set_icon(root)
    set_pin_details(root)
    root.after(300, lambda: set_icon(root))
    root.after(600, lambda: pin_tip(root))
    root.mainloop()


if __name__ == "__main__":
    main()
