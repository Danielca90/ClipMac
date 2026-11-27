"""Shared styling, monitor, and time display."""

from functools import lru_cache
from operator import itemgetter
import tkinter as tk
from tkinter import ttk

BG = "#101319"
PANEL = "#191e27"
INSET = "#10151e"
LINE = "#2a3342"
TEXT = "#edf2fa"
MUTED = "#a2aec0"
ACCENT = "#a8b7ff"
PRIMARY = "#b8c4ff"
DANGER = "#ff817e"


def install_theme(root):
    root.configure(bg=BG)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=("Helvetica Neue", 12), background=PANEL, foreground=TEXT)
    for name in ("TFrame", "TLabel"):
        style.configure(name, background=PANEL, foreground=TEXT)
        style.configure(f"Shell.{name}", background=BG, foreground=TEXT)
    style.configure("Title.TLabel", font=("Helvetica Neue", 17, "bold"))
    style.configure("Section.TLabel", font=("Helvetica Neue", 13, "bold"))
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Status.TLabel", background=BG, foreground=MUTED, font=("Helvetica Neue", 11))
    style.configure("Clock.TLabel", font=("Menlo", 24, "bold"), foreground=TEXT)
    style.configure("Time.TLabel", font=("Menlo", 11), foreground=MUTED)
    style.configure("Live.TLabel", foreground=DANGER, font=("Helvetica Neue", 11, "bold"))
    style.configure("TButton", background="#252d3a", foreground=TEXT, bordercolor=LINE,
                    lightcolor=LINE, darkcolor=LINE, padding=(9, 5), focusthickness=1)
    style.map("TButton", background=[("pressed", "#3a4658"), ("active", "#303a49")],
              foreground=[("disabled", "#788497")])
    style.configure("Primary.TButton", background=PRIMARY, foreground="#141b35", bordercolor=PRIMARY,
                    lightcolor=PRIMARY, darkcolor=PRIMARY)
    style.map("Primary.TButton", background=[("disabled", "#2d354b"), ("pressed", "#95a5f5"),
                                            ("active", "#cad3ff")])
    style.configure("Record.TButton", foreground=DANGER)
    for name in ("TEntry", "TCombobox"):
        style.configure(name, fieldbackground=INSET, foreground=TEXT, bordercolor=LINE,
                        lightcolor=LINE, darkcolor=LINE, arrowcolor=MUTED, padding=4)
        style.map(name, fieldbackground=[("readonly", INSET), ("disabled", PANEL)],
                  foreground=[("readonly", TEXT), ("disabled", MUTED)])
    style.configure("TSeparator", background=LINE)
    style.configure("Horizontal.TScrollbar", background="#455165", troughcolor=INSET,
                    bordercolor=PANEL, arrowcolor=MUTED, lightcolor=LINE, darkcolor=LINE)
    style.configure("Horizontal.TScale", background="#586888", troughcolor=INSET,
                    bordercolor=PANEL, lightcolor=LINE, darkcolor=LINE)
    root.option_add("*TCombobox*Listbox.background", INSET)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", "#3b4c73")


def clock(seconds, precise=False):
    minutes, rest = divmod(round(max(0, seconds) * 100), 6000)
    seconds, fraction = divmod(rest, 100)
    text = f"{minutes:02d}:{seconds:02d}"
    return f"{text}.{fraction:02d}" if precise else text


def toggle(widget, enabled):
    widget.state(["!disabled"] if enabled else ["disabled"])


def image_for(frame, dimensions):
    width, height = dimensions
    header = f"P6\n{width} {height}\n255\n".encode()
    return tk.PhotoImage(data=header + frame, format="PPM")


@lru_cache(maxsize=12)
def resize_map(source, target, crop):
    width, _ = source
    new_width, new_height = target
    left, top, crop_width, crop_height = crop
    columns = [3 * (left + (2 * x + 1) * crop_width // (2 * new_width)) + channel
               for x in range(new_width) for channel in range(3)]
    rows = [(top + (2 * y + 1) * crop_height // (2 * new_height)) * width * 3
            for y in range(new_height)]
    return itemgetter(*columns), rows


def resize_rgb(frame, source, target, crop=None):
    if source == target and crop is None:
        return frame
    select, rows = resize_map(source, target, crop or (0, 0, *source))
    stride = source[0] * 3
    return b"".join(bytes(select(frame[row:row + stride])) for row in rows)


class Monitor(tk.Canvas):
    def __init__(self, parent, dimensions, placeholder, source_size=None):
        width, height = dimensions
        super().__init__(parent, width=width + 20, height=height + 12, bg=INSET,
                         highlightthickness=1, highlightbackground=LINE)
        self.dimensions = dimensions
        self.source_size = source_size or dimensions
        self.crop = None
        self.frame = self.photo = None
        self.display_size = dimensions
        self.border = self.create_rectangle(0, 0, 0, 0, outline=LINE)
        self.screen = self.create_image(0, 0)
        self.caption = self.create_text(0, 0, text=placeholder, fill=MUTED,
                                        font=("Helvetica Neue", 11))
        self.bind("<Configure>", self.recenter)

    def recenter(self, event):
        x, y = event.width / 2, event.height / 2
        source_width, _ = self.dimensions
        units = source_width // 9
        visible_units = max(1, min(units, (event.width - 8) // 9, (event.height - 8) // 16))
        width, height = visible_units * 9, visible_units * 16
        if (width, height) != self.display_size:
            self.display_size = width, height
            self.paint()
        self.coords(self.border, x - width / 2 - 1, y - height / 2 - 1,
                    x + width / 2 + 1, y + height / 2 + 1)
        self.coords(self.screen, x, y)
        self.coords(self.caption, x, y)

    def show(self, frame):
        self.frame = frame
        self.paint()
        self.itemconfigure(self.caption, text="")

    def paint(self):
        if self.frame is None:
            return
        resized = resize_rgb(self.frame, self.source_size, self.display_size, self.crop)
        self.photo = image_for(resized, self.display_size)
        self.itemconfigure(self.screen, image=self.photo)

    def frame_view(self, zoom, horizontal, vertical):
        width, height = self.source_size
        units = max(1, round(width / (9 * zoom)))
        crop_width, crop_height = 9 * units, 16 * units
        left = round((width - crop_width) * (horizontal + 1) / 2)
        top = round((height - crop_height) * (vertical + 1) / 2)
        self.crop = (left, top, crop_width, crop_height) if zoom > 1 else None
        self.paint()

    def clear(self, message):
        self.itemconfigure(self.screen, image="")
        self.frame = self.photo = None
        self.itemconfigure(self.caption, text=message)
