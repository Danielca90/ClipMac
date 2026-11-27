"""In-app montage playback, transport, and still previews."""

import queue
from tkinter import ttk

from ..video.frames import FrameReader
from ..video.ffmpeg import VIEWER_SIZE
from ..video.player import Player
from .widgets import Monitor, clock, toggle


class Viewer(ttk.Frame):
    def __init__(self, parent, play, seek, start):
        super().__init__(parent, padding=(11, 10))
        self.player = None
        self.reader = FrameReader(VIEWER_SIZE, latest=True)
        self.request = self.timer = None
        self.updating = False

        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        header = ttk.Frame(self)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(header, text="Montaje", style="Section.TLabel").pack(side="left")
        ttk.Label(header, text="9:16", style="Muted.TLabel").pack(side="right")
        self.monitor = Monitor(self, VIEWER_SIZE, "El montaje aparecerá aquí")
        self.monitor.grid(row=1, column=0, sticky="nsew")
        transport = ttk.Frame(self)
        transport.grid(row=2, column=0, sticky="ew", pady=(7, 0))
        self.restart = ttk.Button(transport, text="|◀", width=3, command=start)
        self.play_button = ttk.Button(transport, text="▶  Reproducir", width=13, command=play)
        self.restart.pack(side="left", padx=(0, 4))
        self.play_button.pack(side="left")
        self.slider = ttk.Scale(transport, orient="horizontal", command=lambda value: self.scrub(value, seek))
        self.slider.pack(side="left", expand=True, fill="x", padx=9)
        self.elapsed = ttk.Label(transport, text="00:00.00 / 00:00.00", style="Time.TLabel")
        self.elapsed.pack(side="right")

    def controls(self, enabled):
        for widget in (self.restart, self.play_button, self.slider):
            toggle(widget, enabled)
        self.play_button.configure(text="Ⅱ  Pausar" if self.player else "▶  Reproducir")

    def scrub(self, value, seek):
        if not self.updating:
            seek(float(value))

    def show_time(self, position, total):
        self.updating = True
        self.slider.configure(to=max(0.001, total))
        self.slider.set(position)
        self.updating = False
        self.elapsed.configure(text=f"{clock(position, True)} / {clock(total, True)}")

    def still(self, source, position):
        # Keep the previous image visible while scrubbing through the media.
        self.cancel_still()
        self.request = object()
        self.timer = self.after(55, self.submit, self.request, source, position)

    def submit(self, key, source, position):
        self.timer = None
        self.reader.submit(key, source, position)

    def cancel_still(self):
        if self.timer:
            self.after_cancel(self.timer)
            self.timer = None
        self.request = None

    def clear(self):
        self.cancel_still()
        self.monitor.clear("El montaje aparecerá aquí")

    def play(self, source, position):
        self.cancel_still()
        self.player = Player()
        self.player.start(source, position)
        return self.player.audio_available

    def pause(self):
        if self.player:
            self.player.stop()
            self.player = None

    def poll(self, on_position, on_finish):
        for key, frame in self.reader.collect():
            if key is self.request:
                if frame:
                    self.monitor.show(frame)
                else:
                    self.monitor.clear("Sin imagen en este punto")
        if not self.player:
            return
        try:
            position, frame = self.player.frames.get_nowait()
        except queue.Empty:
            pass
        else:
            self.monitor.show(frame)
            on_position(position)
        if self.player.finished.is_set():
            error = self.player.error
            self.player = None
            on_finish(error)

    def close(self):
        self.pause()
        self.reader.close()
