"""Clean, rounded building blocks for the window: buttons, cards, fields, check boxes."""
import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

ACCENT, ACCENT_DARK = "#6750a4", "#553f91"
SOFT, SOFT_DARK = "#ece6fb", "#ddd3f7"
PAGE, WHITE, HOVER, LINE = "#f8f8fc", "#ffffff", "#f0f0f5", "#dfe1e8"
TEXT, MUTED = "#1f1f24", "#5f6368"
GOOD, WARN, BAD = "#1e8e4e", "#b06000", "#b3261e"

KINDS = {   # fill, fill when pointed at, text, outline
    "primary": (ACCENT, ACCENT_DARK, WHITE, None),
    "tonal": (SOFT, SOFT_DARK, "#3b2a75", None),
    "outline": (WHITE, HOVER, "#3b2a75", LINE),
    "plain": (None, HOVER, "#44464f", None),
    "danger": (None, "#fce8e6", BAD, None),
}
_scale = 1.0
WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"
_family = "Segoe UI"


def px(n):
    """Sizes grow with the display's zoom setting."""
    return max(1, round(n * _scale))


def face(size=10, weight="normal"):
    if WINDOWS:
        return ("Segoe UI", size, weight) if weight != "semibold" else ("Segoe UI Semibold", size)
    # Mac and Linux measure points differently, so ask for an exact height in pixels.
    return (_family, -px(size * 96 / 72), "bold" if weight == "semibold" else weight)


def pick_family(root):
    """The first clean font this computer has."""
    have = set(tkfont.families(root))
    for name in ("Helvetica Neue", "Noto Sans", "Ubuntu", "Cantarell", "Open Sans", "DejaVu Sans", "Liberation Sans"):
        if name in have:
            return name
    return tkfont.nametofont("TkDefaultFont", root=root).actual("family")


def on_wheel(widget, do):
    """Scrolling. Linux reports the wheel as two extra mouse buttons."""
    widget.bind("<MouseWheel>", do)
    if not WINDOWS and not MAC:
        def turned(delta):
            def go(e):
                e.delta = delta
                return do(e)
            return go
        widget.bind("<Button-4>", turned(120))
        widget.bind("<Button-5>", turned(-120))


def on_right_click(widget, do):
    """Right-click. Macs call it button 2, and also use Control-click."""
    widget.bind("<Button-3>", do)
    if MAC:
        widget.bind("<Button-2>", do)
        widget.bind("<Control-Button-1>", do)


def hold(top):
    """Keep clicks in this window until it closes. Linux needs it on screen first."""
    if not WINDOWS and not top.winfo_viewable():
        top.wait_visibility()
    top.grab_set()


def repaint(widget):
    """Ask a widget and everything in it to draw again."""
    if not widget.winfo_exists():
        return
    for w in (widget, *widget.winfo_children()):
        if w is widget:
            if w.winfo_viewable():
                w.event_generate("<Expose>", x=0, y=0, width=w.winfo_width(), height=w.winfo_height())
        elif w.winfo_toplevel() is widget.winfo_toplevel():
            repaint(w)


def refresh_soon(widget):
    """Macs can leave parts that were just put on screen blank, so draw them again a moment later."""
    if MAC:
        for ms in (20, 150, 500):
            widget.after(ms, lambda: repaint(widget))


def setup(root):
    """Flat, light styling for the standard controls that are still used."""
    global _scale, _family
    _scale = max(1.0, root.winfo_fpixels("1i") / 96)
    if not WINDOWS:
        _family = pick_family(root)
    root._shapes = {}
    root.configure(bg=PAGE)
    root.option_add("*Font", face(10))
    root.option_add("*TCombobox*Listbox.font", face(10))
    root.option_add("*TCombobox*Listbox.background", WHITE)
    root.option_add("*TCombobox*Listbox.selectBackground", SOFT)
    root.option_add("*TCombobox*Listbox.selectForeground", TEXT)
    root.option_add("*TCombobox*Listbox.borderWidth", 0)
    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", background=WHITE, foreground=TEXT, font=face(10), bordercolor=LINE, focuscolor=ACCENT)
    s.configure("TCombobox", fieldbackground=WHITE, background=WHITE, bordercolor="#c6c8d1", lightcolor=WHITE,
                darkcolor=WHITE, arrowcolor=MUTED, arrowsize=px(14), padding=px(7), relief="flat")
    s.map("TCombobox", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)], darkcolor=[("focus", ACCENT)],
          fieldbackground=[("readonly", WHITE)], selectbackground=[("readonly", WHITE), ("!readonly", SOFT_DARK)],
          selectforeground=[("readonly", TEXT), ("!readonly", TEXT)])
    s.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
    s.configure("Vertical.TScrollbar", background="#c9cad3", troughcolor=WHITE, bordercolor=WHITE, lightcolor="#c9cad3",
                darkcolor="#c9cad3", gripcount=0, width=px(8), arrowsize=px(8), relief="flat")
    s.map("Vertical.TScrollbar", background=[("active", "#a9abb7"), ("disabled", WHITE)],
          lightcolor=[("disabled", WHITE)], darkcolor=[("disabled", WHITE)])
    s.configure("Desk.Vertical.TScrollbar", troughcolor=PAGE, bordercolor=PAGE)
    s.map("Desk.Vertical.TScrollbar", background=[("active", "#a9abb7"), ("disabled", PAGE)],
          lightcolor=[("disabled", PAGE)], darkcolor=[("disabled", PAGE)])
    s.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=SOFT, bordercolor=SOFT, lightcolor=ACCENT,
                darkcolor=ACCENT, thickness=px(4))


def shape(widget, w, h, r, fill, outline, behind, width=1):
    """A smooth rounded rectangle picture, remembered so it is only drawn once."""
    store = widget.winfo_toplevel()
    while not hasattr(store, "_shapes"):
        store = store.master.winfo_toplevel()
    key = (w, h, r, fill, outline, behind, width)
    if key not in store._shapes:
        if len(store._shapes) > 600:
            store._shapes.clear()
        k = 4
        im = Image.new("RGB", (w * k, h * k), behind)
        ImageDraw.Draw(im).rounded_rectangle((0, 0, w * k - 1, h * k - 1), min(r, h // 2, w // 2) * k, fill=fill or behind,
                                             outline=outline, width=width * k if outline else 0)
        store._shapes[key] = ImageTk.PhotoImage(im.resize((w, h), Image.LANCZOS), master=store)
    return store._shapes[key]


def focused(widget):
    """True if this control has the keyboard. (Tk trips over open drop-down lists.)"""
    try:
        return widget.focus_get() is widget
    except (KeyError, tk.TclError):
        return False


def back(widget):
    return widget.cget("bg") if "bg" in widget.keys() else WHITE


class Button(tk.Canvas):
    def __init__(self, parent, text, command=None, kind="tonal", small=False):
        self.text, self.command, self.kind, self.small = text, command, kind, small
        self.font = tkfont.Font(root=parent.winfo_toplevel(), font=face(9 if small else 10, "semibold"))
        self.over, self.enabled = False, True
        super().__init__(parent, bg=back(parent), highlightthickness=0, bd=0, cursor="hand2", takefocus=1)
        self._fit()
        self.bind("<Configure>", lambda e: self.paint())
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.bind("<ButtonRelease-1>", lambda e: 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height() and self.press())
        self.bind("<Return>", lambda e: self.press())
        self.bind("<space>", lambda e: self.press())
        self.bind("<FocusIn>", lambda e: self.paint())
        self.bind("<FocusOut>", lambda e: self.paint())

    def _fit(self):
        self.configure(width=self.font.measure(self.text) + px(22 if self.small else 34), height=px(30 if self.small else 38))

    def _hover(self, over):
        self.over = over
        self.paint()

    def press(self):
        if self.enabled and self.command:
            self.command()

    def set(self, text=None, kind=None, enabled=None):
        if text is not None and text != self.text:
            self.text = text
            self._fit()
        self.kind = kind or self.kind
        if enabled is not None:
            self.enabled = enabled
            self.config(cursor="hand2" if enabled else "arrow")
        self.paint()

    def paint(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4 or h < 4:
            return
        fill, over, ink, line = KINDS[self.kind]
        if not self.enabled:
            fill, ink, line = (HOVER if fill else None), "#a0a2ab", None
        elif self.over:
            fill = over
        on = focused(self)
        if on and self.enabled:
            line = ACCENT_DARK if self.kind != "primary" else "#2b1a5e"
        self.delete("all")
        self.create_image(0, 0, image=shape(self, w, h, h // 2, fill, line, self["bg"], 2 if on else 1), anchor="nw")
        self.create_text(w // 2, h // 2, text=self.text, fill=ink, font=self.font)


class Card(tk.Canvas):
    """A white rounded panel. Put things in .body"""

    def __init__(self, parent, pad=16, fill=WHITE, line=LINE, radius=14):
        super().__init__(parent, bg=back(parent), highlightthickness=0, bd=0, height=px(40))
        self.pad, self.fill, self.line, self.radius = px(pad), fill, line, px(radius)
        self.body = tk.Frame(self, bg=fill)
        self.win = self.create_window(self.pad, self.pad, window=self.body, anchor="nw")
        self.body.bind("<Configure>", self._grow)
        self.bind("<Configure>", self._draw)

    def _grow(self, e):
        self.configure(height=self.body.winfo_reqheight() + 2 * self.pad)

    def _draw(self, e=None):
        w, h = self.winfo_width(), self.winfo_height()
        self.itemconfigure(self.win, width=max(1, w - 2 * self.pad))
        self.delete("back")
        if w > 4 and h > 4:
            self.create_image(0, 0, image=shape(self, w, h, self.radius, self.fill, self.line, self["bg"]), anchor="nw", tags="back")
            self.tag_lower("back")

    def look(self, line):
        self.line = line
        self._draw()


class Field(tk.Canvas):
    """A rounded text box with a hint shown while it is empty."""

    def __init__(self, parent, var, hint="", size=10, quiet=False):
        super().__init__(parent, bg=back(parent), highlightthickness=0, bd=0, height=px(40))
        self.quiet, self.var = quiet, var
        self.entry = tk.Entry(self, textvariable=var, bd=0, relief="flat", font=face(size), bg=WHITE, fg=TEXT,
                              insertbackground=ACCENT, selectbackground=SOFT_DARK, selectforeground=TEXT, highlightthickness=0)
        self.hint = tk.Label(self.entry, text=hint, fg="#8a8d96", bg=WHITE, font=face(size), cursor="xterm", bd=0, padx=0, pady=0)
        self.hint.bind("<Button-1>", lambda e: self.entry.focus_set())
        self.win = self.create_window(px(12), px(20), window=self.entry, anchor="w")
        self.bind("<Configure>", lambda e: self._draw())
        self.entry.bind("<FocusIn>", lambda e: self._draw(), add="+")
        self.entry.bind("<FocusOut>", lambda e: self._draw(), add="+")
        var.trace_add("write", lambda *a: self._tip())
        self._tip()

    def _tip(self):
        try:
            self.hint.place_forget() if self.var.get() else self.hint.place(x=1, rely=.5, anchor="w")
        except tk.TclError:
            pass

    def _draw(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 8 or h < 8:
            return
        on = focused(self.entry)
        line = ACCENT if on else (None if self.quiet else "#c6c8d1")
        self.itemconfigure(self.win, width=w - px(24))
        self.delete("back")
        self.create_image(0, 0, image=shape(self, w, h, px(9), WHITE, line, self["bg"], 2 if on else 1), anchor="nw", tags="back")
        self.tag_lower("back")


class Check(tk.Frame):
    """A check box drawn to match."""

    def __init__(self, parent, text, var, command=None):
        super().__init__(parent, bg=back(parent), cursor="hand2", takefocus=1)
        self.var, self.command = var, command
        self.box = tk.Label(self, bg=self["bg"], bd=0)
        self.box.pack(side="left", padx=(0, px(8)))
        label = tk.Label(self, text=text, bg=self["bg"], fg=TEXT, font=face(10), justify="left")
        label.pack(side="left")
        for w in (self, self.box, label):
            w.bind("<Button-1>", self.flip)
        self.bind("<space>", self.flip)
        self.bind("<FocusIn>", lambda e: self.paint())
        self.bind("<FocusOut>", lambda e: self.paint())
        var.trace_add("write", lambda *a: self.paint())
        self.paint()

    def flip(self, e=None):
        self.var.set(not self.var.get())
        if self.command:
            self.command()

    def paint(self):
        if not self.winfo_exists():
            return
        n, k, on = px(18), 4, self.var.get()
        im = Image.new("RGB", (n * k, n * k), self["bg"])
        d = ImageDraw.Draw(im)
        edge = ACCENT if on or focused(self) else "#8a8d96"
        d.rounded_rectangle((0, 0, n * k - 1, n * k - 1), 4 * k, fill=ACCENT if on else WHITE, outline=edge, width=2 * k)
        if on:
            d.line([(n * k * .24, n * k * .52), (n * k * .43, n * k * .70), (n * k * .77, n * k * .32)], fill=WHITE, width=round(2.4 * k), joint="curve")
        self.pic = ImageTk.PhotoImage(im.resize((n, n), Image.LANCZOS), master=self)
        self.box.config(image=self.pic)


class Bar(tk.Canvas):
    """A thin progress line."""

    def __init__(self, parent):
        super().__init__(parent, bg=back(parent), highlightthickness=0, bd=0, height=px(8))
        self.part = 0
        self.bind("<Configure>", lambda e: self.show(self.part))

    def show(self, part):
        self.part = part
        w, h = self.winfo_width(), px(8)
        if w < 10:
            return
        self.delete("all")
        self.create_image(0, 0, image=shape(self, w, h, h // 2, SOFT, None, self["bg"]), anchor="nw")
        if part > 0:
            self.create_image(0, 0, image=shape(self, max(h, round(w * min(1, part))), h, h // 2, GOOD if part >= 1 else ACCENT, None, SOFT), anchor="nw")


def label(parent, text="", size=10, weight="normal", color=TEXT, wrap=None, var=None, **more):
    w = tk.Label(parent, text=text, font=face(size, weight), fg=color, bg=back(parent), justify="left", bd=0, **more)
    if var is not None:
        w.config(textvariable=var)
    if wrap:
        w.config(wraplength=px(wrap))
    return w


def menu(parent):
    return tk.Menu(parent, tearoff=0, bg=WHITE, fg=TEXT, activebackground=SOFT, activeforeground=TEXT, bd=0,
                   relief="flat", font=face(10), activeborderwidth=px(4), disabledforeground=MUTED)


def rounded_photo(im, w, h, r, behind=WHITE):
    """Fill a w x h rounded frame with a picture, cropping what does not fit."""
    k = max(w / im.width, h / im.height)
    im = im.convert("RGB").resize((max(w, round(im.width * k)), max(h, round(im.height * k))), Image.LANCZOS)
    x, y = (im.width - w) // 2, (im.height - h) // 2
    im = im.crop((x, y, x + w, y + h))
    mask = Image.new("L", (w * 4, h * 4), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * 4 - 1, h * 4 - 1), r * 4, fill=255)
    out = Image.new("RGB", (w, h), behind)
    out.paste(im, (0, 0), mask.resize((w, h), Image.LANCZOS))
    return out


def flowing(w):
    """Wrap a label to whatever width it is given."""
    w.config(anchor="w")
    w.bind("<Configure>", lambda e: w.config(wraplength=max(px(80), e.width - 2)) if abs(int(str(w["wraplength"])) - e.width + 2) > 2 else None)
    return w


class Suggest:
    """While a name is being typed, lists the people it could be."""

    def __init__(self, box, var, people, done):
        self.box, self.var, self.people, self.done = box, var, people, done
        self.top = None
        box.bind("<KeyRelease>", self.typed)
        box.bind("<Down>", lambda e: self.move(1))
        box.bind("<Up>", lambda e: self.move(-1))
        box.bind("<Escape>", lambda e: self.hide())
        box.bind("<FocusOut>", lambda e: box.after(150, self.hide))
        box.bind("<Unmap>", lambda e: self.hide())
        box.bind("<Return>", self.enter)

    def find(self):
        words = self.var.get().lower().split()
        if not words:
            return []
        hits = [p for p in self.people() if all(any(q.startswith(t) for q in p.lower().replace("-", " ").split()) for t in words)]
        return hits[:8]

    def typed(self, e):
        if e.keysym in ("Return", "Escape", "Up", "Down", "Tab", "Shift_L", "Shift_R", "Left", "Right"):
            return
        self.show()

    def show(self):
        hits = self.find()
        if not hits or [h.lower() for h in hits] == [self.var.get().strip().lower()]:
            self.hide()
            return
        if self.top is None:
            self.top = tk.Toplevel(self.box, bg=LINE)
            self.top.overrideredirect(True)
            if MAC:             # otherwise the list takes the keyboard away from the box
                try:
                    self.top.tk.call("::tk::unsupported::MacWindowStyle", "style", self.top._w, "help", "noActivates")
                except tk.TclError:
                    pass
            self.list = tk.Listbox(self.top, activestyle="none", bd=0, relief="flat", highlightthickness=0, bg=WHITE, fg=TEXT,
                                   font=face(11), selectbackground=SOFT, selectforeground=TEXT, exportselection=False, takefocus=0)
            self.list.pack(fill="both", expand=True, padx=1, pady=1)
            self.list.bind("<Motion>", lambda e: self.mark(self.list.nearest(e.y)))
            self.list.bind("<ButtonPress-1>", lambda e: (self.mark(self.list.nearest(e.y)), self.pick(), "break")[2])
        self.list.delete(0, "end")
        for h in hits:
            self.list.insert("end", "  " + h)
        self.list.config(height=len(hits))
        self.top.update_idletasks()
        self.top.geometry(f"{self.box.winfo_width()}x{self.top.winfo_reqheight()}+{self.box.winfo_rootx()}+{self.box.winfo_rooty() + self.box.winfo_height() + 2}")
        self.top.lift()

    def mark(self, i):
        self.list.selection_clear(0, "end")
        self.list.selection_set(i)

    def move(self, by):
        if self.top is None:
            return None
        at = self.list.curselection()
        self.mark(max(0, min(self.list.size() - 1, at[0] + by if at else 0)))
        return "break"

    def pick(self):
        at = self.top is not None and self.list.curselection()
        if at:
            self.var.set(self.list.get(at[0]).strip())
            self.box.icursor("end")
        self.hide()

    def enter(self, e):
        self.pick()
        self.done()
        return "break"

    def hide(self):
        if self.top is not None:
            top, self.top = self.top, None
            top.destroy()
