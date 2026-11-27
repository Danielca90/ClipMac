"""Session storage and the clips that make up a Short."""

import json
import math
import subprocess
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from .video.ffmpeg import duration


@dataclass(frozen=True)
class Clip:
    name: str
    source: str
    start: float
    end: float
    source_duration: float

    @property
    def length(self):
        return self.end - self.start

    def trimmed(self, start, end):
        floor = min(0.10, self.source_duration)
        end = min(end, self.source_duration) if end <= self.source_duration + 0.001 else end
        if (not 0 <= start < end <= self.source_duration
                or end - start < floor - 0.0005):
            raise ValueError(f"Elige un intervalo válido entre 0 y {self.source_duration:.3f} s.")
        return replace(self, start=start, end=end)

    def to_record(self):
        return {"nombre": self.name, "archivo": self.source, "inicio": self.start,
                "fin": self.end, "duracion": self.source_duration}

    @classmethod
    def from_record(cls, record):
        source = record["archivo"]
        start, end, total = (float(record[key]) for key in ("inicio", "fin", "duracion"))
        if (not source or Path(source).name != source or source in (".", "..")
                or not math.isfinite(total) or not 0 <= start < end <= total):
            raise ValueError("La sesión contiene un clip con datos inválidos.")
        return cls(record["nombre"], source, start, end, total)


class Session:
    def __init__(self, folder=None, clips=(), recorded=0.0):
        self.folder = folder
        self.clips = tuple(clips)
        self.recorded = recorded

    @classmethod
    def create(cls, parent):
        folder = Path(parent) / datetime.now().strftime("Servicio_%Y%m%d_%H%M%S_%f")
        folder.mkdir()
        session = cls(folder)
        session.save(())
        return session

    @classmethod
    def open(cls, folder):
        folder = Path(folder)
        data = json.loads((folder / "clips.json").read_text(encoding="utf-8"))
        if data.get("version") == 2:
            clips = [Clip.from_record(record) for record in data["clips"]]
        else:
            clips = cls.legacy_clips(folder, data)
        known = {clip.source: clip.source_duration for clip in clips}
        for source in folder.glob("captura*.mkv"):
            if source.name not in known:
                try:
                    known[source.name] = duration(source)
                except (OSError, ValueError, subprocess.SubprocessError):
                    continue
        return cls(folder, clips, sum(known.values()))

    @staticmethod
    def legacy_clips(folder, data):
        source = folder / "captura.mkv"
        total = duration(source)
        ranges = list(data["clips"])
        pending = data.get("inicio_pendiente")
        if pending is not None and pending < total:
            ranges.append(("Fragmento", pending, total))
        return [Clip(name, source.name, start, min(end, total), total)
                for name, start, end in ranges or [("Captura", 0, total)]
                if 0 <= start < min(end, total)]

    def new_source(self):
        return self.folder / datetime.now().strftime("captura_%Y%m%d_%H%M%S_%f.mkv")

    def save(self, clips):
        clips = tuple(clips)
        path = self.folder / "clips.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"version": 2, "clips": [clip.to_record() for clip in clips]},
                                        ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(path)
        self.clips = clips

    def add_recording(self, source, total, marks):
        timestamp = datetime.strptime(source.stem, "captura_%Y%m%d_%H%M%S_%f")
        ranges = [(start, min(end, total)) for start, end in marks if start < min(end, total)]
        clips = [Clip(timestamp.strftime("Clip %H:%M:%S"), source.name, start, end, total)
                 for start, end in ranges or [(0, total)]]
        first = len(self.clips)
        self.save((*self.clips, *clips))
        self.recorded += total
        return first


def locate(clips, position):
    """Return the clip index and its offset at a montage time."""
    for index, clip in enumerate(clips):
        if position < clip.length or index == len(clips) - 1:
            return index, min(clip.length, max(0, position))
        position -= clip.length
    return None, 0
