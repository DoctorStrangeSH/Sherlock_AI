"""Desktop palette, keyboard-friendly actions and reusable Tk surfaces."""
from pathlib import Path
import tkinter as tk
from tkinter import ttk

BACKGROUND = "#0f1017"
SIDEBAR = "#14151f"
SURFACE = "#191b27"
INPUT = "#232535"
LINE = "#2b2d3e"
TEXT = "#f4f3fc"
MUTED = "#a3a6bc"
ACCENT = "#bba5ff"
ACTIVE = "#2b2543"
SUCCESS = "#79debd"
WARN = "#ffba93"
FONT = "Segoe UI"
TONES = {"Тёплый": "warm", "Краткий": "concise", "Деловой": "professional"}
ASSETS = Path(__file__).with_name("assets")
ICONS = "chat day tasks notes memory history tools telegram settings plus arrow save up stop down lock search close bolt mark".split()


def icon(widget, name, tint=0):
    root = widget._root()
    if not hasattr(root, "_symbols"):
        root._symbols = {}
        root._atlas = tk.PhotoImage(master=root, file=ASSETS / "icons.png")
    key = (name, tint)
    if key not in root._symbols:
        image = tk.PhotoImage(master=root, width=20, height=20)
        x, y = ICONS.index(name)*20, tint*20
        image.tk.call(image, "copy", root._atlas, "-from", x, y, x+20, y+20)
        root._symbols[key] = image
    return root._symbols[key]


def configure_theme(window):
    style = ttk.Style(window)
    style.theme_use("clam")
    window.option_add("*Font", "{Segoe UI} 10")
    window.option_add("*Button.cursor", "hand2")
    window.option_add("*Button.borderWidth", 0)
    window.option_add("*Button.highlightThickness", 0)
    window.option_add("*Button.activeBackground", ACTIVE)
    window.option_add("*Button.activeForeground", TEXT)
    window.option_add("*Entry.highlightThickness", 1)
    window.option_add("*Entry.highlightBackground", LINE)
    window.option_add("*Entry.highlightColor", ACCENT)
    window.option_add("*TCombobox*Listbox.background", INPUT)
    window.option_add("*TCombobox*Listbox.foreground", TEXT)
    for item in ("*Checkbutton", "*Text"):
        window.option_add(item+".highlightBackground", LINE)
        window.option_add(item+".highlightColor", ACCENT)
    window.option_add("*Checkbutton.highlightBackground", SURFACE)
    style.configure(".", background=BACKGROUND, foreground=TEXT, bordercolor=LINE,
                    lightcolor=LINE, darkcolor=LINE, focuscolor=ACCENT, font=(FONT, 10))
    style.configure("Sherlock.TFrame", background=BACKGROUND)
    style.configure("Sherlock.TNotebook", background=BACKGROUND, borderwidth=0)
    style.layout("Embedded.TNotebook.Tab", [])
    style.layout("Embedded.TNotebook", [("Notebook.client", {"sticky": "nswe"})])
    style.configure("Embedded.TNotebook", bordercolor=BACKGROUND, lightcolor=BACKGROUND, darkcolor=BACKGROUND, background=BACKGROUND, borderwidth=0, tabmargins=0)
    style.configure("Sherlock.TNotebook.Tab", background=INPUT, foreground=TEXT, padding=(14, 9))
    style.map("Sherlock.TNotebook.Tab", background=[("selected", ACTIVE), ("active", SURFACE)],
              foreground=[("selected", ACCENT)])
    style.configure("Sherlock.Treeview", background=SURFACE, fieldbackground=SURFACE,
                    foreground=TEXT, rowheight=39, borderwidth=0, relief="flat")
    style.map("Sherlock.Treeview", background=[("selected", "#413763")],
              foreground=[("selected", TEXT)])
    style.configure("Sherlock.Treeview.Heading", background=INPUT, foreground=MUTED,
                    font=(FONT, 9, "bold"), padding=(6, 10), relief="flat")
    style.map("Sherlock.Treeview.Heading", background=[("active", ACTIVE)])
    style.configure("Sherlock.TCombobox", fieldbackground=INPUT, background=INPUT,
                    foreground=TEXT, arrowcolor=MUTED, padding=(8, 6), borderwidth=0)
    style.map("Sherlock.TCombobox", fieldbackground=[("readonly", INPUT)],
              foreground=[("readonly", TEXT)], selectbackground=[("readonly", INPUT)],
              selectforeground=[("readonly", TEXT)])
    style.configure("Sherlock.TButton", background=INPUT, foreground=TEXT,
                    padding=(11, 8), borderwidth=0, relief="flat")
    style.map("Sherlock.TButton", background=[("active", ACTIVE), ("pressed", ACTIVE)],
              foreground=[("disabled", MUTED)])
    style.layout("Horizontal.TProgressbar", [
        ("Horizontal.Progressbar.trough", {"sticky": "nswe", "children": [
            ("Horizontal.Progressbar.pbar", {"side": "left", "sticky": "ns"})]})])
    style.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=INPUT,
                    borderwidth=0, lightcolor=ACCENT, darkcolor=ACCENT, thickness=5)
    style.configure("Vertical.TScrollbar", troughcolor=BACKGROUND, background=LINE,
                    borderwidth=0, arrowsize=11, arrowcolor=MUTED)
    style.map("Vertical.TScrollbar", background=[("active", INPUT)])


def rounded(canvas, width, height, radius, fill, outline):
    r = min(radius * 1.65, height//2, width//2)
    canvas.create_polygon(1, r, 1, 1, r, 1, width-r, 1, width-1, 1, width-1, r,
                          width-1, height-r, width-1, height-1, width-r, height-1,
                          r, height-1, 1, height-1, 1, height-r, smooth=True,
                          splinesteps=20, fill=fill, outline=outline)


class Action(tk.Canvas):
    """A flexible icon button with visible focus, hover, pressed and selected states."""
    def __init__(self, parent, label, symbol, command, *, width=130, height=40,
                 primary=False, plain=False, tint=0, align="center", background=None):
        base = background or parent.cget("bg")
        super().__init__(parent, width=width, height=height, bg=base, bd=0,
                         highlightthickness=0, takefocus=True, cursor="hand2")
        self.label, self.symbol, self.command = label, symbol, command
        self.primary, self.plain, self.tint, self.align = primary, plain, tint, align
        self.tip = None
        self.selected = self.compact = self.hover = self.pressed = False
        for seq in ("<Configure>", "<FocusIn>", "<FocusOut>", "<Enter>", "<Leave>",
                    "<ButtonPress-1>", "<ButtonRelease-1>"):
            self.bind(seq, self.draw)
        for seq in ("<Return>", "<space>"):
            self.bind(seq, lambda _e: self.invoke())

    def invoke(self):
        if self.cget("state") != "disabled":
            self.command()
        return "break"

    def draw(self, event=None):
        kind = event.type if event else None
        if kind == tk.EventType.Enter:
            self.hover = True
            if (self.compact and self.label) or not self.label:
                self.tip = tk.Label(self.winfo_toplevel(), bg=INPUT, fg=TEXT, padx=10, pady=6,
                                    text=self.label or ("Отправить" if self.symbol == "up" else "Остановить"),
                                    font=(FONT, -13))
                x = self.winfo_rootx() - self.tip.master.winfo_rootx()
                y = self.winfo_rooty() - self.tip.master.winfo_rooty()
                if x < 100:
                    self.tip.place(x=x+self.winfo_width()+8, y=y)
                else:
                    self.tip.place(x=x+self.winfo_width(), y=y-5, anchor="se")
                self.tip.lift()
        if self.tip and kind in (tk.EventType.Leave, tk.EventType.ButtonPress, tk.EventType.FocusOut):
            self.tip.destroy()
            self.tip = None
        if kind == tk.EventType.Leave:
            self.hover = self.pressed = False
        if kind == tk.EventType.ButtonPress:
            self.pressed = True
        activate = kind == tk.EventType.ButtonRelease and self.pressed
        if activate:
            self.pressed = False
        w, h = self.winfo_width(), self.winfo_height()
        fill = self.cget("bg") if self.plain else SURFACE
        if self.hover:
            fill = INPUT
        if self.selected or self.pressed:
            fill = ACTIVE
        if self.primary:
            fill = "#cbbaff" if self.hover else ACCENT
        self.delete("all")
        stroke = fill if self.plain or self.primary else LINE
        rounded(self, w, h, 11, fill, ACCENT if self.focus_get() == self else stroke)
        label = "" if self.compact else self.label
        color = BACKGROUND if self.primary else ACCENT if self.selected else TEXT
        tint = 2 if self.primary else 1 if self.selected else self.tint
        left = self.align == "left" and label
        gap = 30 if self.symbol and label else 0
        if label:
            text = self.create_text(0, h//2, text=label, anchor="w", fill=color,
                                    font=(FONT, -14, "bold" if self.primary else "normal"))
            size = self.bbox(text)[2]
            x = 14 if left else (w-size-gap)//2
            self.coords(text, x+gap, h//2)
        else:
            x = w//2-10
        if self.symbol:
            self.create_image(x+10, h//2, image=icon(self, self.symbol, tint))
        if activate:
            self.invoke()


def panel(parent, *, fill=SURFACE, border=LINE, pad=18, radius=18):
    """Return a frame whose canvas draws only the rounded edge."""
    surface = tk.Canvas(parent, highlightthickness=0, bd=0, bg=parent.cget("bg"), height=1, width=1)
    inner = tk.Frame(surface, bg=fill)
    inner.pack(fill="both", expand=True, padx=pad, pady=pad)

    def paint(event):
        surface.delete("all")
        rounded(surface, event.width, event.height, radius, fill, border)
    surface.bind("<Configure>", paint)
    return surface, inner


def scroller(parent):
    canvas = tk.Canvas(parent, highlightthickness=0, bg=BACKGROUND)
    bar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)
    inner = tk.Frame(canvas, bg=BACKGROUND)
    item = canvas.create_window((0, 0), window=inner, anchor="nw")
    inner.bind("<Configure>", lambda _: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>", lambda e: canvas.itemconfigure(item, width=e.width))
    return canvas, inner


def text_view(parent, **options):
    frame = tk.Frame(parent, bg=SURFACE)
    text = tk.Text(frame, **options)
    bar = ttk.Scrollbar(frame, command=text.yview)
    text.configure(yscrollcommand=bar.set, bd=0, highlightthickness=0)
    bar.pack(side="right", fill="y")
    text.pack(fill="both", expand=True)
    return frame, text


def heading(parent, title, caption):
    tk.Label(parent, text=title, bg=BACKGROUND, fg=TEXT,
             font=(FONT, -27, "bold")).pack(anchor="w", padx=28, pady=(24, 4))
    tk.Label(parent, text=caption, bg=BACKGROUND, fg=MUTED, justify="left",
             wraplength=590, font=(FONT, -14)).pack(anchor="w", padx=28, pady=(0, 20))
