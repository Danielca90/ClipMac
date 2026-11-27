"""Camera controls and clip inspector."""

from fractions import Fraction
from tkinter import DoubleVar, StringVar, Toplevel, ttk

from ..video.ffmpeg import CAMERA_DISPLAY_SIZE, CAMERA_SIZE, ROTATIONS
from ..video.platform_input import WINDOWS
from .widgets import Monitor, clock, toggle


class CameraPanel(ttk.Frame):
    def __init__(self, parent, record, stop, mark_start, mark_end, detect, input_changed):
        super().__init__(parent, padding=(12, 10))
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        header = ttk.Frame(self)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(header, text="Cámara", style="Section.TLabel").pack(side="left")
        self.signal = ttk.Label(header, text="Sin señal", style="Muted.TLabel")
        self.signal.pack(side="right")
        self.framing_window = None
        self.input_changed = input_changed
        self.orientation = StringVar(self, value="Auto")
        self.input_description = StringVar(self, value="Entrada sin señal")
        self.framing_mode = StringVar(self, value="Imagen completa")
        self.format_boxes = []
        self.can_rotate = False
        self.framing = [DoubleVar(self, value=value) for value in (1, 0, 0)]
        ttk.Button(header, text="Encuadre…", command=self.open_framing).pack(side="right", padx=5)
        self.monitor = Monitor(self, CAMERA_DISPLAY_SIZE, "Esperando cámara", source_size=CAMERA_SIZE)
        self.monitor.grid(row=1, column=0, sticky="nsew")
        clock_row = ttk.Frame(self)
        clock_row.grid(row=2, column=0, sticky="ew", pady=(6, 3))
        self.elapsed = ttk.Label(clock_row, style="Clock.TLabel", text="00:00")
        self.elapsed.pack(side="left")
        ttk.Label(clock_row, text="Tiempo grabado", style="Muted.TLabel").pack(side="right")
        main_buttons = ttk.Frame(self)
        main_buttons.grid(row=3, column=0, sticky="ew", pady=(0, 4))
        self.record = ttk.Button(main_buttons, text="● Grabar", command=record, style="Record.TButton")
        self.stop = ttk.Button(main_buttons, text="Detener", command=stop)
        self.record.pack(side="left", expand=True, fill="x", padx=(0, 3))
        self.stop.pack(side="left", expand=True, fill="x")
        marker_buttons = ttk.Frame(self)
        marker_buttons.grid(row=4, column=0, sticky="ew")
        modifier = "Ctrl+" if WINDOWS else "⌘"
        self.mark_in = ttk.Button(marker_buttons, text=f"Inicio  {modifier}I", command=mark_start)
        self.mark_out = ttk.Button(marker_buttons, text=f"Fin  {modifier}F", command=mark_end)
        self.mark_in.pack(side="left", expand=True, fill="x", padx=(0, 3))
        self.mark_out.pack(side="left", expand=True, fill="x")
        ttk.Separator(self).grid(row=5, column=0, sticky="ew", pady=7)
        devices = ttk.Frame(self)
        devices.grid(row=6, column=0, sticky="ew")
        devices.columnconfigure(1, weight=1)
        self.inputs = {}
        for row, (kind, name) in enumerate((("video", "Video"), ("audio", "Audio"))):
            ttk.Label(devices, text=name, style="Muted.TLabel").grid(row=row, column=0, sticky="w")
            box = ttk.Combobox(devices, width=15, state="readonly")
            box.grid(row=row, column=1, sticky="ew", padx=(7, 0), pady=2, columnspan=2)
            self.inputs[kind] = box
        ttk.Label(devices, text="FPS", style="Muted.TLabel").grid(row=2, column=0, sticky="w")
        rates = ("30", "29.97", "25", "24", "23.976", "50", "60", "59.94")
        self.fps = ttk.Combobox(devices, width=5, state="readonly",
                                values=("Auto", *rates) if WINDOWS else rates)
        self.fps.current(0)
        self.fps.grid(row=2, column=1, padx=7, pady=2, sticky="w")
        self.detect = ttk.Button(devices, text="Detectar", command=lambda: detect(refresh=True))
        self.detect.grid(row=2, column=2, sticky="e")
        self.preferred_camera = ""
        self.inputs["video"].bind("<<ComboboxSelected>>", self.choose_camera)
        self.fps.bind("<<ComboboxSelected>>", lambda _: input_changed())
        self.devices = {}

    def choose_camera(self, _):
        self.preferred_camera = self.inputs["video"].get().partition(" · ")[2]
        self.input_changed()

    def open_framing(self):
        if self.framing_window and self.framing_window.winfo_exists():
            self.framing_window.lift()
            return
        window = self.framing_window = Toplevel(self)
        window.title("Encuadre del visor de cámara")
        window.transient(self.winfo_toplevel())
        window.resizable(False, False)
        panel = ttk.Frame(window, padding=14)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text="Ajustes del visor en vivo", style="Section.TLabel").pack(anchor="w")
        for label, variable, low, high in zip(
                ("Zoom", "Horizontal", "Vertical"), self.framing, (1, -1, -1), (4, 1, 1)):
            row = ttk.Frame(panel)
            row.pack(fill="x", pady=(5, 0))
            ttk.Label(row, text=label, width=11).pack(side="left")
            ttk.Scale(row, from_=low, to=high, variable=variable, length=190,
                      command=lambda _: self.apply_framing()).pack(side="left")
        ttk.Separator(panel).pack(fill="x", pady=(10, 6))
        ttk.Label(panel, textvariable=self.input_description, style="Muted.TLabel").pack(anchor="w")
        self.format_boxes = [
            self.framing_choice(panel, "Formato 9:16", self.framing_mode,
                                ("Imagen completa", "Llenar 9:16")),
            self.framing_choice(panel, "Orientación", self.orientation, tuple(ROTATIONS)),
        ]
        ttk.Button(panel, text="Restablecer zoom", command=self.reset_framing).pack(anchor="e", pady=(9, 0))

    def framing_choice(self, panel, label, variable, values):
        row = ttk.Frame(panel)
        row.pack(fill="x", pady=(5, 0))
        ttk.Label(row, text=label).pack(side="left")
        box = ttk.Combobox(row, state="readonly", width=16, values=values, textvariable=variable)
        box.pack(side="right")
        box.bind("<<ComboboxSelected>>", lambda _: self.input_changed())
        toggle(box, self.can_rotate)
        return box

    @property
    def fills_frame(self):
        return self.framing_mode.get() == "Llenar 9:16"

    def apply_framing(self):
        self.monitor.frame_view(*(value.get() for value in self.framing))

    def reset_framing(self):
        for value, default in zip(self.framing, (1, 0, 0)):
            value.set(default)
        self.apply_framing()

    def set_input_format(self, video_format):
        text = "Entrada sin señal"
        if video_format:
            width, height, sar_width, sar_height = video_format
            ratio = Fraction(width * sar_width, height * sar_height).limit_denominator(50)
            text = f"Entrada  {width} × {height}  ·  {ratio.numerator}:{ratio.denominator}"
        if self.input_description.get() != text:
            self.input_description.set(text)

    def set_devices(self, devices):
        self.devices = devices
        for kind, box in self.inputs.items():
            names = list(devices[kind])
            current_name = box.get().partition(" · ")[2]
            if kind == "video":
                current_name = self.preferred_camera or current_name
                self.preferred_camera = current_name
            box.configure(values=names)
            kept = next((label for label in names if label.partition(" · ")[2] == current_name), None)
            preferred = next((label for label in names if "behringer" in label.casefold()), "")
            box.set(kept or preferred or (names[0] if names else ""))

    def device(self, kind):
        return self.devices.get(kind, {}).get(self.inputs[kind].get())

    def set_signal(self, message, recording=False):
        self.signal.configure(text=message, style="Live.TLabel" if recording else "Muted.TLabel")

    def set_time(self, seconds):
        value = clock(seconds)
        if self.elapsed.cget("text") != value:
            self.elapsed.configure(text=value)

    def controls(self, available, recording, pending):
        editable = available and not recording
        self.can_rotate = editable
        for box in self.format_boxes:
            if box.winfo_exists():
                toggle(box, editable)
        toggle(self.record, editable and self.device("video") is not None and self.device("audio") is not None)
        toggle(self.stop, available and recording)
        toggle(self.mark_in, available and recording and not pending)
        toggle(self.mark_out, available and recording and pending)
        for widget in (*self.inputs.values(), self.fps, self.detect):
            toggle(widget, editable)


class Inspector(ttk.Frame):
    def __init__(self, parent, apply):
        super().__init__(parent, padding=(13, 10))
        ttk.Label(self, text="Propiedades", style="Section.TLabel").pack(anchor="w", pady=(0, 9))
        ttk.Separator(self).pack(fill="x")
        self.name = ttk.Label(self, text="Selecciona un clip", style="Section.TLabel")
        self.name.pack(anchor="w", pady=(12, 5))
        self.length = self.detail("Duración en montaje")
        self.original = self.detail("Toma original")
        ttk.Separator(self).pack(fill="x", pady=13)
        ttk.Label(self, text="Recorte", style="Section.TLabel").pack(anchor="w", pady=(0, 5))
        self.fields = []
        for caption in ("Inicio (s)", "Fin (s)"):
            row = ttk.Frame(self)
            row.pack(fill="x", pady=3)
            ttk.Label(row, text=caption, style="Muted.TLabel").pack(side="left")
            value = StringVar()
            entry = ttk.Entry(row, textvariable=value, width=9, justify="right")
            entry.pack(side="right")
            entry.bind("<Return>", lambda _: apply())
            self.fields.append((value, entry))
        self.apply = ttk.Button(self, text="Aplicar recorte", command=apply)
        self.apply.pack(fill="x", pady=(7, 0))
        ttk.Separator(self).pack(fill="x", pady=13)
        ttk.Label(self, text="Salida", style="Section.TLabel").pack(anchor="w", pady=(0, 5))
        self.detail("Encuadre", "Vertical 9:16")
        self.detail("Resolución", "720 × 1280")
        self.detail("Formato", "MP4 · 30 FPS")

    def detail(self, caption, text="—"):
        row = ttk.Frame(self)
        row.pack(fill="x", pady=3)
        ttk.Label(row, text=caption, style="Muted.TLabel").pack(side="left")
        value = ttk.Label(row, text=text)
        value.pack(side="right")
        return value

    def show(self, clip):
        self.name.configure(text=clip.name if clip else "Selecciona un clip")
        self.length.configure(text=clock(clip.length, precise=True) if clip else "—")
        self.original.configure(text=clock(clip.source_duration, precise=True) if clip else "—")
        values = (clip.start, clip.end) if clip else (None, None)
        for (variable, _), value in zip(self.fields, values):
            variable.set(f"{value:.3f}" if value is not None else "")

    def bounds(self):
        return tuple(float(value.get().replace(",", ".")) for value, _ in self.fields)

    def controls(self, enabled):
        toggle(self.apply, enabled)
        for _, entry in self.fields:
            toggle(entry, enabled)
