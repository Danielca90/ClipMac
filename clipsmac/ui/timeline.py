"""Time ruler, thumbnail track, and drag-to-trim interaction."""

import math
import tkinter as tk
from collections import OrderedDict
from dataclasses import dataclass, replace
from tkinter import ttk

from ..video.frames import FrameReader
from ..video.ffmpeg import THUMBNAIL_SIZE
from ..session import Clip
from .widgets import ACCENT, INSET, LINE, MUTED, TEXT, clock, image_for, toggle

ORIGIN = 12
RULER = 28
TRACK_TOP = 38
TRACK_BOTTOM = 125
CAPTION = 20


@dataclass
class TrimDrag:
    index: int
    edge: str
    origin: float
    original: Clip
    clip: Clip
    pointer: float


class Timeline(ttk.Frame):
    def __init__(self, parent, seek, draft, trim, move, remove):
        super().__init__(parent)
        self.on_seek, self.on_draft, self.on_trim = seek, draft, trim
        self.clips = ()
        self.folder = self.selected = self.drag = None
        self.scrubbing = False
        self.enabled = False
        self.positions = []
        self.length = self.position = 0.0
        self.scale = 70.0
        self.redraw_pending = False
        self.cache = OrderedDict()
        self.pending = set()
        self.reader = FrameReader(THUMBNAIL_SIZE)

        bar = ttk.Frame(self, padding=(12, 6))
        bar.pack(fill="x")
        ttk.Label(bar, text="Línea de tiempo", style="Section.TLabel").pack(side="left", padx=(0, 12))
        self.total = ttk.Label(bar, text="0 clips", style="Muted.TLabel")
        self.total.pack(side="left", padx=(0, 12))
        self.left = ttk.Button(bar, text="←", width=3, command=lambda: move(-1))
        self.right = ttk.Button(bar, text="→", width=3, command=lambda: move(1))
        self.remove = ttk.Button(bar, text="Quitar clip", command=remove)
        for button in (self.left, self.right, self.remove):
            button.pack(side="left", padx=(0, 3))
        self.zoom_value = tk.DoubleVar(master=self, value=self.scale)
        ttk.Scale(bar, orient="horizontal", from_=16, to=170, length=100,
                  variable=self.zoom_value,
                  command=self.zoom).pack(side="right")
        ttk.Label(bar, text="Zoom", style="Muted.TLabel").pack(side="right", padx=(0, 6))

        body = ttk.Frame(self)
        body.pack(fill="x")
        track = ttk.Frame(body, width=83, height=142, padding=(9, 0))
        track.pack(side="left", fill="y")
        track.pack_propagate(False)
        ttk.Label(track, text="Video", style="Section.TLabel").pack(anchor="w", pady=(53, 0))
        ttk.Label(track, text="Principal", style="Muted.TLabel").pack(anchor="w", pady=2)
        self.canvas = tk.Canvas(body, height=142, highlightthickness=0, background=INSET,
                                takefocus=False)
        self.canvas.pack(side="left", fill="x", expand=True)
        self.scroll = ttk.Scrollbar(self, orient="horizontal", command=self.canvas.xview)
        self.scroll.pack(fill="x", padx=(83, 0))
        self.canvas.configure(xscrollcommand=self.did_scroll)
        self.canvas.bind("<Configure>", self.resize)
        self.canvas.bind("<Button-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.motion)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<Shift-MouseWheel>", self.wheel)

    def refresh(self, folder, clips, selection, reveal=False):
        self.folder, self.clips, self.selected = folder, clips, selection
        self.layout()
        self.total.configure(text=f"{len(clips)} clips  ·  {clock(self.length, True)}")
        if reveal and selection is not None:
            self.reveal(ORIGIN + self.positions[selection] * self.scale)
        self.request_draw()

    def layout(self):
        self.positions = []
        position = 0
        for index, clip in enumerate(self.clips):
            self.positions.append(position)
            position += self.drag.clip.length if self.drag and self.drag.index == index else clip.length
        self.length = position
        self.canvas.configure(scrollregion=(0, 0, self.extent(), 142))

    def extent(self):
        return max(self.canvas.winfo_width(), ORIGIN * 2 + self.length * self.scale + 32)

    def controls(self, editable):
        self.enabled = editable
        index = self.selected
        toggle(self.left, editable and index is not None and index > 0)
        toggle(self.right, editable and index is not None and index + 1 < len(self.clips))
        toggle(self.remove, editable and index is not None)

    def zoom(self, value):
        anchor = self.canvas.canvasx(self.canvas.winfo_width() / 2)
        position = max(0, (anchor - ORIGIN) / self.scale)
        self.scale = float(value)
        self.layout()
        self.canvas.xview_moveto(max(0, ORIGIN + position * self.scale
                                     - self.canvas.winfo_width() / 2) / self.extent())
        self.request_draw()

    def resize(self, _):
        self.canvas.configure(scrollregion=(0, 0, self.extent(), 142))
        self.request_draw()

    def wheel(self, event):
        steps = max(1, abs(int(event.delta / 20)))
        self.canvas.xview_scroll(-steps if event.delta > 0 else steps, "units")
        return "break"

    def did_scroll(self, first, last):
        self.scroll.set(first, last)
        self.request_draw()

    def request_draw(self):
        if not self.redraw_pending:
            self.redraw_pending = True
            self.after_idle(self.draw)

    def draw(self):
        self.redraw_pending = False
        canvas = self.canvas
        canvas.delete("track")
        left, right = canvas.canvasx(0), canvas.canvasx(canvas.winfo_width())
        canvas.create_rectangle(left, TRACK_TOP, right, TRACK_BOTTOM, outline="", fill="#1c2534",
                                tags="track")
        self.draw_ruler(left, right)
        if not self.clips:
            canvas.create_text(left + 20, 81, anchor="w",
                               text="Graba una toma para añadirla al montaje.",
                               fill=MUTED, tags="track")
        for index, clip in enumerate(self.clips):
            if self.drag and self.drag.index == index:
                clip = self.drag.clip
            start = ORIGIN + self.positions[index] * self.scale
            end = start + clip.length * self.scale
            if end >= left and start <= right:
                self.draw_clip(index, clip, start, end, left, right)
        if self.drag:
            x = self.drag.pointer
            canvas.create_line(x, TRACK_TOP - 5, x, TRACK_BOTTOM + 2,
                               fill=ACCENT, dash=(2, 3), tags="track")
        self.set_position(self.position)

    def draw_ruler(self, left, right):
        canvas = self.canvas
        canvas.create_line(left, RULER, right, RULER, fill=LINE, tags="track")
        step = next(value for value in (1, 2, 5, 10, 15, 30) if value * self.scale >= 58)
        first = max(0, math.floor((left - ORIGIN) / (step * self.scale)) * step)
        last = math.ceil((right - ORIGIN) / self.scale)
        for second in range(first, last + step, step):
            x = ORIGIN + second * self.scale
            canvas.create_line(x, RULER - 6, x, RULER, fill=MUTED, tags="track")
            canvas.create_text(x + 3, 9, text=clock(second), anchor="w", fill=MUTED,
                               font=("Menlo", 10), tags="track")
            for minor in range(1, 4):
                mark = x + self.scale * step * minor / 4
                canvas.create_line(mark, RULER - 3, mark, RULER, fill=LINE, tags="track")

    def draw_clip(self, index, clip, left, right, viewport_left, viewport_right):
        canvas = self.canvas
        active = index == self.selected
        edge = ACCENT if active else "#5e7197"
        x2 = max(left + 1, right - 1)
        canvas.create_rectangle(left, TRACK_TOP, x2, TRACK_BOTTOM, fill="#293856",
                                outline=edge, tags="track")
        width = x2 - left
        if width > 12:
            canvas.create_rectangle(left + 1, TRACK_TOP + CAPTION, x2 - 1, TRACK_BOTTOM - 1,
                                    fill="#172032", outline="", tags="track")
            self.draw_thumbnails(clip, left + 5, x2 - 5, viewport_left, viewport_right)
        if width >= 95:
            canvas.create_text(left + 7, TRACK_TOP + 10, text=clip.name, anchor="w", fill=TEXT,
                               font=("Helvetica Neue", 10, "bold"), tags="track")
        if width >= 170:
            canvas.create_text(x2 - 7, TRACK_TOP + 10, text=clock(clip.length, True), anchor="e",
                               fill=TEXT, font=("Menlo", 10), tags="track")
        if active and width >= 9:
            for x in (left + 2, x2 - 2):
                canvas.create_line(x, TRACK_TOP + CAPTION + 16, x, TRACK_BOTTOM - 18,
                                   fill=edge, width=3, tags="track")

    def draw_thumbnails(self, clip, left, right, viewport_left, viewport_right):
        width, _ = THUMBNAIL_SIZE
        slots = int((right - left) // width)
        if not slots:
            return
        first = max(0, int((viewport_left - left) // width))
        last = min(slots, 1 + int((viewport_right - left) // width))
        for index in range(first, last):
            offset = (index + 0.5) * clip.length / slots
            # Quantize the sample times so adjacent zoom levels can reuse frames.
            sample = max(clip.start, min(clip.end - 0.04, round((clip.start + offset) * 5) / 5))
            key = self.folder / clip.source, round(sample, 3)
            if key in self.cache:
                photo = self.cache[key]
                self.cache.move_to_end(key)
                if photo:
                    self.canvas.create_image(left + index * width, TRACK_TOP + CAPTION + 1,
                                             image=photo, anchor="nw", tags="track")
            elif not self.drag and key not in self.pending and len(self.pending) < 24:
                self.pending.add(key)
                self.reader.submit(key, *key)

    def collect(self):
        changed = False
        for key, frame in self.reader.collect():
            self.pending.discard(key)
            self.cache[key] = image_for(frame, THUMBNAIL_SIZE) if frame else None
            while len(self.cache) > 180:
                self.cache.popitem(last=False)
            changed = True
        if changed:
            self.request_draw()

    def set_position(self, position, follow=False):
        self.position = position
        self.canvas.delete("cursor")
        if not self.clips:
            return
        x = ORIGIN + min(self.length, position) * self.scale
        self.canvas.create_line(x, 17, x, 137, fill="#e0e7ff", width=1, tags="cursor")
        self.canvas.create_polygon(x - 5, 17, x + 5, 17, x + 5, 24, x, 29, x - 5, 24,
                                   fill="#e0e7ff", tags="cursor")
        if follow:
            self.reveal(x)

    def reveal(self, x):
        visible = self.canvas.winfo_width()
        left = self.canvas.canvasx(0)
        if x < left or x > left + visible - 25:
            self.canvas.xview_moveto(max(0, x - 36) / self.extent())

    def press(self, event):
        if not self.enabled or not self.clips:
            return
        x = self.canvas.canvasx(event.x)
        position = max(0, min(self.length, (x - ORIGIN) / self.scale))
        if self.selected is not None and TRACK_TOP <= event.y <= TRACK_BOTTOM:
            index = self.selected
            clip = self.clips[index]
            left = ORIGIN + self.positions[index] * self.scale
            right = left + clip.length * self.scale
            distance = min(6, max(2, (right - left) / 3))
            edge = "start" if abs(x - left) <= distance else "end" if abs(x - right) <= distance else None
            if edge:
                self.drag = TrimDrag(index, edge, x, clip, clip, x)
                self.on_draft(index, clip, edge)
                return
        self.scrubbing = True
        self.on_seek(position)

    def motion(self, event):
        x = self.canvas.canvasx(event.x)
        if self.drag:
            drag = self.drag
            clip = drag.original
            current = getattr(clip, drag.edge) + (x - drag.origin) / self.scale
            minimum = min(clip.length, 0.10)
            if drag.edge == "start":
                start, end = max(0, min(clip.end - minimum, current)), clip.end
            else:
                start, end = clip.start, min(clip.source_duration, max(clip.start + minimum, current))
            drag.clip = replace(clip, start=start, end=end)
            drag.pointer = drag.origin + (getattr(drag.clip, drag.edge)
                                          - getattr(clip, drag.edge)) * self.scale
            self.layout()
            self.request_draw()
            self.on_draft(drag.index, drag.clip, drag.edge)
        elif self.scrubbing:
            self.on_seek(max(0, min(self.length, (x - ORIGIN) / self.scale)))

    def release(self, _):
        self.scrubbing = False
        if self.drag:
            drag, self.drag = self.drag, None
            self.layout()
            self.request_draw()
            self.on_trim(drag.index, drag.clip)
