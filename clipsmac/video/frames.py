"""FFmpeg frame decoding outside Tk's event loop."""

import queue
import subprocess
import threading

from .ffmpeg import frame_at


class FrameReader:
    def __init__(self, dimensions, latest=False):
        self.dimensions = dimensions
        self.latest = latest
        self.requests = queue.Queue(maxsize=1 if latest else 0)
        self.results = queue.SimpleQueue()
        threading.Thread(target=self.read, daemon=True).start()

    def submit(self, key, source, position):
        if self.latest:
            self.clear_requests()
        self.requests.put_nowait((key, source, position))

    def clear_requests(self):
        while True:
            try:
                self.requests.get_nowait()
            except queue.Empty:
                return

    def read(self):
        while (request := self.requests.get()) is not None:
            key, source, position = request
            try:
                frame = frame_at(source, position, self.dimensions)
            except (OSError, subprocess.SubprocessError):
                frame = None
            self.results.put((key, frame))

    def collect(self):
        while True:
            try:
                yield self.results.get_nowait()
            except queue.Empty:
                return

    def close(self):
        self.clear_requests()
        self.requests.put_nowait(None)
