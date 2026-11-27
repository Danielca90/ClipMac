import queue
import subprocess
import threading

from .ffmpeg import PLAYBACK_FPS, VIEWER_SIZE, playback_command
from .process import media_tool, popen


class Player:
    def __init__(self):
        self.frames = queue.Queue(maxsize=1)
        self.cancelled = threading.Event()
        self.finished = threading.Event()
        self.audio_available = media_tool("ffplay") is not None
        self.error = None
        self.processes = []
        self.lock = threading.Lock()

    def start(self, source, position):
        threading.Thread(target=self.run, args=(source, position), daemon=True).start()

    def launch(self, command, stdout):
        with self.lock:
            if self.cancelled.is_set():
                return None
            process = popen(command, stdin=subprocess.DEVNULL,
                                       stdout=stdout, stderr=subprocess.DEVNULL)
            self.processes.append(process)
            return process

    def run(self, source, position):
        try:
            video = self.launch(playback_command(source, position), subprocess.PIPE)
            if video is None:
                return
            with video.stdout:
                size = VIEWER_SIZE[0] * VIEWER_SIZE[1] * 3
                for number, frame in enumerate(read_frames(video.stdout, size, self.cancelled)):
                    if number == 0 and self.audio_available:
                        self.launch(["ffplay", "-v", "quiet", "-nodisp", "-vn", "-autoexit",
                                     "-ss", str(position), str(source)], subprocess.DEVNULL)
                    try:
                        self.frames.get_nowait()
                    except queue.Empty:
                        pass
                    self.frames.put_nowait((position + number / PLAYBACK_FPS, frame))
            if not self.cancelled.is_set() and video.wait(timeout=3):
                self.error = "No se pudo reproducir el montaje."
        except (OSError, subprocess.SubprocessError) as exc:
            self.error = str(exc)
        finally:
            self.stop()
            for process in self.processes:
                process.wait()
            self.finished.set()

    def stop(self):
        with self.lock:
            self.cancelled.set()
            for process in self.processes:
                if process.poll() is None:
                    process.kill()


def read_frames(stream, size, cancelled):
    while not cancelled.is_set() and len(frame := stream.read(size)) == size:
        yield frame
