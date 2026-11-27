"""Single camera input, with a preview stream shared by live and recording modes."""

import queue
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from .ffmpeg import CAMERA_SIZE, capture_command, duration, input_format
from .process import popen


@dataclass(frozen=True)
class Recording:
    source: Path
    duration: float
    marks: tuple
    error: str


class Capture:
    def __init__(self):
        self.process = None
        self.source = None
        self.position = 0.0
        self.format = None
        self.pending = None
        self.marks = []
        self.stopping = False
        self.frames = queue.Queue(maxsize=1)
        self.events = queue.SimpleQueue()
        self.after_stop = None
        self.stop_deadline = None

    @property
    def recording(self):
        return self.source is not None

    def start(self, video, fps, audio=None, source=None, orientation="Auto", fill=False):
        command = capture_command(video, fps, audio, source, orientation, fill)
        self.process = popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE)
        self.frames = queue.Queue(maxsize=1)
        self.source = source
        self.position = 0.0
        self.format = None
        self.pending = None
        self.marks = []
        threading.Thread(target=self.read_streams,
                         args=(self.process, source, self.frames), daemon=True).start()

    def stop(self, callback=None):
        if self.stopping:
            return
        if self.process is None:
            if callback:
                callback()
            return
        self.stopping = True
        self.after_stop = callback
        self.stop_deadline = time.monotonic() + 3.5
        try:
            self.process.stdin.write(b"q\n")
            self.process.stdin.flush()
        except OSError:
            pass

    def mark_start(self):
        if self.recording and not self.stopping and self.position > 0 and self.pending is None:
            self.pending = self.position
            return True
        return False

    def mark_end(self):
        if (self.recording and not self.stopping and self.pending is not None
                and self.position > self.pending):
            self.marks.append((self.pending, self.position))
            self.pending = None
            return True
        return False

    def poll(self):
        if self.stop_deadline and time.monotonic() >= self.stop_deadline:
            self.stop_deadline = None
            if self.process.poll() is None:
                self.process.kill()
        while not self.events.empty():
            kind, value = self.events.get_nowait()
            if kind == "time":
                self.position = max(self.position, value)
            elif kind == "format":
                self.format = value
            else:
                return self.finish(*value)
        return None

    def finish(self, length, error):
        source, callback = self.source, self.after_stop
        requested = self.stopping
        try:
            self.process.stdin.close()
        except OSError:
            pass
        self.process = self.source = self.after_stop = self.stop_deadline = None
        self.stopping = False
        if self.pending is not None and self.pending < length:
            self.marks.append((self.pending, length))
        recording = Recording(source, length, tuple(self.marks), error) if source else None
        return recording, callback, "" if requested or source else error or "La cámara dejó de enviar imagen."

    def read_streams(self, process, source, frames):
        logs = deque(maxlen=250)
        status = threading.Thread(target=self.read_status, args=(process.stderr, logs), daemon=True)
        status.start()
        with process.stdout as stream:
            size = CAMERA_SIZE[0] * CAMERA_SIZE[1] * 3
            while len(frame := stream.read(size)) == size:
                put_latest(frames, frame)
        code = process.wait()
        status.join()
        length = 0
        log = "\n".join(logs)
        if source:
            try:
                length = duration(source)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                log = f"{log}\n{exc}"
            try:
                source.with_suffix(".log").write_text(log, encoding="utf-8")
            except OSError as exc:
                log = f"{log}\n{exc}"
        failure = code or (source and length <= 0)
        self.events.put(("finished", (length, (log[-1400:] or "FFmpeg interrumpió la captura.") if failure else "")))

    def read_status(self, stream, logs):
        current_format = None
        with stream:
            for raw in stream:
                line = raw.decode(errors="replace").strip()
                if "Parsed_showinfo" in line:
                    new_format = input_format(line)
                    if new_format and new_format != current_format:
                        current_format = new_format
                        self.events.put(("format", new_format))
                    continue
                key, _, value = line.partition("=")
                if key == "out_time_us" and value.isdigit():
                    self.events.put(("time", int(value) / 1_000_000))
                elif "[" in line or "=" not in line:
                    logs.append(line)


def put_latest(inbox, item):
    try:
        inbox.get_nowait()
    except queue.Empty:
        pass
    inbox.put_nowait(item)
