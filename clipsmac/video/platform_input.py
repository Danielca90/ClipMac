"""Translate the camera and microphone options into platform capture inputs."""

import re
import sys

WINDOWS = sys.platform == "win32"


def device_scan_arguments():
    return ["-f", "dshow" if WINDOWS else "avfoundation", "-list_devices", "true", "-i",
            "dummy" if WINDOWS else ""]


def capture_input_arguments(video, fps, audio):
    if WINDOWS:
        source = f"video={video}"
        if audio is not None:
            source += f":audio={audio}"
        rate = [] if fps == "Auto" else ["-framerate", fps]
        return ["-f", "dshow", "-rtbufsize", "128M", *rate, "-i", source]
    return ["-f", "avfoundation", "-framerate", fps, "-pixel_format", "uyvy422",
            "-i", f"{video}:{audio if audio is not None else 'none'}"]


def parse_dshow_devices(output):
    devices = {"video": {}, "audio": {}}
    current = None
    for line in output.splitlines():
        match = re.search(r'\]\s+"(.+)"\s+\(([^)]+)\)\s*$', line)
        if match:
            name, media_types = match.groups()
            current = [(kind, name) for kind in devices if kind in media_types.split(", ")]
            continue
        alternative = re.search(r'Alternative name "(.+)"', line)
        if alternative and current:
            for kind, name in current:
                count = len(devices[kind])
                devices[kind][f"{count} · {name}"] = alternative.group(1)
            current = None
    return devices
