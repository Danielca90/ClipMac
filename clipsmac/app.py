"""ClipsMac desktop entry point and application coordination."""

import queue
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .video.capture import Capture
from .video.ffmpeg import detect_devices, render
from .video.platform_input import WINDOWS
from .ui.panels import CameraPanel, Inspector
from .session import Session, locate
from .ui.timeline import Timeline
from .ui.viewer import Viewer
from .ui.widgets import install_theme, toggle


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("ClipsMac")
        self.geometry("1130x800")
        self.minsize(865, 760)
        install_theme(self)

        self.session = Session()
        self.capture = Capture()
        self.jobs = queue.SimpleQueue()
        self.busy = self.closing = False
        self.selection = None
        self.position = self.total = 0.0
        self.live_frame_seen = False
        self.proxy_folder = tempfile.TemporaryDirectory(prefix="clipsmac-")
        self.proxy = None

        self.build_workspace()
        self.refresh_controls()
        modifier = "Control" if WINDOWS else "Command"
        self.bind(f"<{modifier}-i>", lambda _: self.mark_start())
        self.bind(f"<{modifier}-f>", lambda _: self.mark_end())
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(250, self.detect)
        self.after(30, self.poll)

    def build_workspace(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        toolbar = ttk.Frame(self, padding=(14, 8))
        toolbar.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 6))
        ttk.Label(toolbar, text="ClipsMac", style="Title.TLabel").pack(side="left")
        self.project = ttk.Label(toolbar, text="Sin sesión", style="Muted.TLabel")
        self.project.pack(side="left", padx=14)
        self.export_button = ttk.Button(toolbar, text="Exportar short…", style="Primary.TButton",
                                        command=self.export)
        self.export_button.pack(side="right")
        self.open_button = ttk.Button(toolbar, text="Abrir sesión…", command=self.open_session)
        self.open_button.pack(side="right", padx=(0, 7))

        workspace = ttk.Frame(self, style="Shell.TFrame")
        workspace.grid(row=1, column=0, sticky="nsew", padx=8)
        workspace.rowconfigure(0, weight=1)
        workspace.columnconfigure(0, minsize=242, weight=1)
        workspace.columnconfigure(1, minsize=355, weight=5)
        workspace.columnconfigure(2, minsize=216, weight=1)
        self.camera = CameraPanel(workspace, self.start_recording, self.stop_recording,
                                  self.mark_start, self.mark_end, self.detect, self.restart_camera)
        self.viewer = Viewer(workspace, self.toggle_play, self.seek, lambda: self.seek(0))
        self.inspector = Inspector(workspace, self.apply_trim)
        self.camera.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        self.viewer.grid(row=0, column=1, sticky="nsew", padx=(0, 5))
        self.inspector.grid(row=0, column=2, sticky="nsew")

        self.timeline = Timeline(self, self.select_time, self.draft_trim, self.commit_trim,
                                 self.move, self.remove)
        self.timeline.grid(row=2, column=0, sticky="ew", padx=8, pady=(6, 0))
        self.status = tk.StringVar(value="Buscando entradas…")
        ttk.Label(self, textvariable=self.status, style="Status.TLabel", padding=(8, 5)).grid(
            row=3, column=0, sticky="ew", padx=8)

    @property
    def editable(self):
        return not (self.busy or self.capture.stopping or self.capture.recording or self.closing)

    def refresh_controls(self):
        available = not (self.busy or self.capture.stopping or self.closing)
        self.camera.controls(available, self.capture.recording, self.capture.pending is not None)
        self.viewer.controls(self.editable and bool(self.session.clips))
        self.inspector.controls(self.editable and self.selection is not None)
        self.timeline.controls(self.editable)
        toggle(self.open_button, self.editable)
        toggle(self.export_button, self.editable and bool(self.session.clips))

    def show_error(self, error):
        self.status.set("La operación terminó con un error.")
        messagebox.showerror("ClipsMac", str(error), parent=self)

    def task(self, operation, done):
        self.busy = True
        self.refresh_controls()

        def worker():
            try:
                self.jobs.put((done, operation()))
            except Exception as error:
                self.jobs.put((None, error))

        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        capture_result = self.capture.poll()
        if capture_result:
            self.finish_capture(*capture_result)
            if self.closing:
                return
        self.poll_camera()
        while not self.jobs.empty():
            callback, result = self.jobs.get_nowait()
            self.busy = False
            if callback:
                callback(result)
            else:
                if isinstance(result, FileNotFoundError):
                    self.camera.monitor.clear("FFmpeg no está disponible")
                self.show_error(result)
            self.refresh_controls()
        self.timeline.collect()
        self.viewer.poll(self.playback_position, self.playback_finished)
        self.after(30, self.poll)

    def poll_camera(self):
        self.camera.set_input_format(self.capture.format if self.capture.process else None)
        if self.capture.recording:
            self.camera.set_time(self.session.recorded + self.capture.position)
        if self.capture.process is None or self.capture.stopping:
            return
        try:
            frame = self.capture.frames.get_nowait()
        except queue.Empty:
            return
        self.camera.monitor.show(frame)
        if not self.live_frame_seen:
            self.live_frame_seen = True
            recording = self.capture.recording
            self.camera.set_signal("● Grabando" if recording else "● En vivo", recording)
            if recording:
                self.status.set("Grabando. Marca fragmentos o pulsa Detener.")
            elif self.camera.device("audio") is None:
                self.status.set("Selecciona una entrada de audio para grabar.")

    def detect(self, refresh=False):
        if not self.editable:
            return
        self.status.set("Buscando entradas…")
        self.stop_camera(lambda: self.task(lambda: detect_devices(refresh),
                                           lambda devices: self.show_devices(devices, refresh)))

    def show_devices(self, devices, refresh=False):
        self.camera.set_devices(devices)
        if self.camera.device("video") is None:
            self.camera.monitor.clear("Cámara sin señal")
            self.camera.set_signal("Sin señal")
            self.status.set("Windows no devolvió cámaras. Revisa el acceso a la cámara en Configuración."
                            if WINDOWS else
                            "macOS no devolvió cámaras. Si usas el iPhone, prueba conectarlo por USB.")
        else:
            iphone = any("iphone" in label.casefold() for label in devices["video"])
            if refresh and not WINDOWS and not iphone:
                self.status.set("Lista actualizada. El iPhone no aparece entre las cámaras de macOS.")
            else:
                self.status.set("Lista actualizada. Elige la cámara en Video." if refresh
                                else "Cámara seleccionada.")
            self.start_camera()

    def start_camera(self, source=None):
        video = self.camera.device("video")
        if video is None or self.closing:
            return
        try:
            self.capture.start(video, self.camera.fps.get(), self.camera.device("audio"),
                               source, self.camera.orientation.get(), self.camera.fills_frame)
        except OSError as error:
            self.show_error(error)
            return
        self.live_frame_seen = False
        self.camera.set_signal("Conectando")
        self.refresh_controls()

    def stop_camera(self, callback=None):
        self.capture.stop(callback)
        self.refresh_controls()

    def restart_camera(self):
        if self.editable:
            self.stop_camera(self.start_camera)

    def start_recording(self):
        if not self.editable:
            return
        if self.session.folder is None:
            directory = filedialog.askdirectory(parent=self, title="Guardar sesión en")
            if not directory:
                return
            try:
                self.session = Session.create(directory)
            except OSError as error:
                self.show_error(error)
                return
            self.project.configure(text=self.session.folder.name)
        self.viewer.pause()
        source = self.session.new_source()
        self.status.set("Abriendo cámara y audio…")
        self.stop_camera(lambda: self.start_camera(source))

    def stop_recording(self):
        if self.capture.recording and not self.capture.stopping:
            self.status.set("Guardando grabación…")
            self.stop_camera(self.start_camera)

    def finish_capture(self, recording, callback, camera_error):
        if recording:
            if recording.duration > 0:
                try:
                    index = self.session.add_recording(recording.source, recording.duration,
                                                       recording.marks)
                except OSError as error:
                    self.show_error(error)
                else:
                    self.update_edit(index)
                    self.status.set("Grabación guardada en la línea de tiempo.")
            self.camera.set_time(self.session.recorded)
            if recording.error:
                self.show_error(recording.error)
        elif camera_error:
            self.camera.monitor.clear("Cámara sin señal")
            self.camera.set_signal("Sin señal")
            name = self.camera.inputs["video"].get().partition(" · ")[2]
            detail = next((line.rsplit("] ", 1)[-1] for line in camera_error.splitlines()
                           if "supported" in line.casefold() or "permission" in line.casefold()), "")
            self.status.set(f"No se pudo abrir {name or 'la cámara'}. "
                            f"{detail or 'Vuelve a Detectar o prueba otro FPS.'}")
        if self.closing:
            self.shutdown()
            return
        if callback:
            callback()
        elif recording:
            self.start_camera()
        self.refresh_controls()

    def mark_start(self):
        if self.capture.mark_start():
            self.status.set(f"Inicio del fragmento en {self.capture.pending:.2f} s.")
            self.refresh_controls()

    def mark_end(self):
        if self.capture.mark_end():
            self.status.set("Fragmento marcado. Se agrega al detener la grabación.")
            self.refresh_controls()

    def open_session(self):
        directory = filedialog.askdirectory(parent=self, title="Abrir carpeta de sesión")
        if directory:
            self.viewer.pause()
            self.status.set("Abriendo sesión…")
            self.task(lambda: Session.open(directory), self.load_session)

    def load_session(self, session):
        self.session = session
        self.project.configure(text=session.folder.name)
        self.camera.set_time(session.recorded)
        self.update_edit(0 if session.clips else None)
        self.status.set("Sesión abierta.")

    def save_edit(self, clips, index):
        try:
            self.session.save(clips)
        except OSError as error:
            self.show_error(error)
            self.update_edit(self.selection)
        else:
            self.update_edit(index)

    def update_edit(self, index):
        self.viewer.pause()
        self.proxy = None
        self.total = sum(clip.length for clip in self.session.clips)
        self.selection = index
        self.timeline.refresh(self.session.folder, self.session.clips, index, reveal=True)
        self.inspector.show(self.session.clips[index] if index is not None else None)
        self.seek(sum(clip.length for clip in self.session.clips[:index]) if index is not None else 0)
        self.refresh_controls()

    def select_time(self, position):
        index, _ = locate(self.session.clips, position)
        if index != self.selection:
            self.selection = index
            self.timeline.refresh(self.session.folder, self.session.clips, index)
            self.inspector.show(self.session.clips[index])
        self.seek(position)
        self.refresh_controls()

    def seek(self, position):
        self.viewer.pause()
        self.set_position(position)
        index, offset = locate(self.session.clips, self.position)
        if index is None:
            self.viewer.clear()
        else:
            clip = self.session.clips[index]
            self.viewer.still(self.session.folder / clip.source,
                              clip.start + min(offset, max(0, clip.length - 0.045)))
        self.refresh_controls()

    def set_position(self, position, follow=False):
        self.position = max(0, min(position, self.total))
        self.timeline.set_position(self.position, follow)
        self.viewer.show_time(self.position, self.total)

    def draft_trim(self, index, clip, edge):
        self.viewer.pause()
        self.inspector.show(clip)
        start = self.timeline.positions[index]
        position = start if edge == "start" else start + max(0, clip.length - 0.045)
        self.timeline.set_position(position)
        self.viewer.show_time(position, self.timeline.length)
        self.viewer.still(self.session.folder / clip.source,
                          clip.start if edge == "start" else max(clip.start, clip.end - 0.045))
        self.refresh_controls()

    def commit_trim(self, index, clip):
        original = self.session.clips[index]
        if clip != original:
            clips = list(self.session.clips)
            clips[index] = clip
            self.save_edit(clips, index)
        else:
            self.seek(self.position)

    def apply_trim(self):
        if self.selection is None or not self.editable:
            return
        try:
            clip = self.session.clips[self.selection].trimmed(*self.inspector.bounds())
        except ValueError as error:
            self.show_error(error)
            return
        self.commit_trim(self.selection, clip)

    def move(self, offset):
        index = self.selection
        if index is None or not self.editable:
            return
        other = index + offset
        clips = list(self.session.clips)
        if 0 <= other < len(clips):
            clips.insert(other, clips.pop(index))
            self.save_edit(clips, other)

    def remove(self):
        index = self.selection
        if index is None or not self.editable:
            return
        clips = list(self.session.clips)
        del clips[index]
        self.save_edit(clips, min(index, len(clips) - 1) if clips else None)

    def toggle_play(self):
        if self.viewer.player:
            self.viewer.pause()
            self.refresh_controls()
            return
        if not self.editable or not self.session.clips:
            return
        if self.position >= self.total - 0.06:
            self.seek(0)
        if self.proxy:
            self.play_proxy(self.proxy)
        else:
            folder, clips = self.session.folder, self.session.clips
            target = Path(self.proxy_folder.name) / "montaje.mp4"
            self.status.set("Preparando la vista previa del montaje…")
            self.task(lambda: render(folder, clips, target, size=(270, 480), preset="ultrafast"),
                      lambda _: self.play_proxy(target))

    def play_proxy(self, target):
        self.proxy = target
        audio = self.viewer.play(target, self.position)
        self.status.set("Reproduciendo montaje." if audio else
                        "Reproduciendo imagen. El audio de la vista previa requiere ffplay.")
        self.refresh_controls()

    def playback_position(self, position):
        self.set_position(position, follow=True)

    def playback_finished(self, error):
        self.status.set(error or "Fin del montaje.")
        if not error:
            self.set_position(self.total)
        self.refresh_controls()

    def export(self):
        self.viewer.pause()
        self.refresh_controls()
        filename = filedialog.asksaveasfilename(parent=self, initialfile="short.mp4",
                                                defaultextension=".mp4",
                                                filetypes=[("Video MP4", "*.mp4")])
        if filename:
            folder, clips, target = self.session.folder, self.session.clips, Path(filename)
            if target.suffix.lower() != ".mp4":
                self.show_error("El montaje debe guardarse con la extensión .mp4.")
                return
            self.status.set("Exportando Short…")
            self.task(lambda: render(folder, clips, target),
                      lambda _: self.status.set(f"Short guardado en {target.name}"))

    def close(self):
        if self.busy:
            self.status.set("Espera a que termine la operación antes de cerrar.")
            return
        self.closing = True
        self.viewer.pause()
        if self.capture.process:
            self.stop_camera()
        else:
            self.shutdown()

    def shutdown(self):
        self.viewer.close()
        self.timeline.reader.close()
        self.proxy_folder.cleanup()
        self.destroy()
