import re
import tempfile
import time
from pathlib import Path

from .platform_input import WINDOWS, capture_input_arguments, device_scan_arguments, parse_dshow_devices
from .process import run

def detect_devices(refresh=False):
    devices = scan_devices()
    if WINDOWS:
        return devices
    # Continuity Camera can reappear after AVFoundation releases the live input.
    for delay in (0.4, 0.8, 1.2):
        iphone_visible = any("iphone" in label.casefold() for label in devices["video"])
        if devices["video"] and (not refresh or iphone_visible):
            break
        time.sleep(delay)
        devices = scan_devices()
    return devices


def scan_devices():
    result = run(
        ["ffmpeg", "-hide_banner", *device_scan_arguments()],
        capture_output=True, text=True, errors="replace", timeout=5,
    )
    return parse_dshow_devices(result.stderr) if WINDOWS else parse_devices(result.stderr)


def parse_devices(output):
    devices = {"video": {}, "audio": {}}
    kind = None
    for line in output.splitlines():
        if "AVFoundation video devices:" in line:
            kind = "video"
        elif "AVFoundation audio devices:" in line:
            kind = "audio"
        elif kind and (match := re.search(r"\]\s+\[(\d+)\]\s+(.+)$", line)):
            index, name = match.groups()
            devices[kind][f"{index} · {name}"] = index
    return devices

def render(folder, clips, target, size=(720, 1280), preset="fast"):
    width, height = size
    with tempfile.TemporaryDirectory(dir=target.parent) as directory:
        output = Path(directory) / "video.mp4"
        sources = list(dict.fromkeys(clip.source for clip in clips))
        inputs = [arg for source in sources for arg in ("-i", str(folder / source))]
        filters, segments = [], []
        source_indices = {source: index for index, source in enumerate(sources)}
        for index, clip in enumerate(clips):
            source = source_indices[clip.source]
            start, end = clip.start, clip.end
            filters.extend([
                f"[{source}:v]trim=start={start}:end={end},setpts=PTS-STARTPTS,"
                f"{vertical_filter(width, height)},fps=30[v{index}]",
                f"[{source}:a]atrim=start={start}:end={end},asetpts=PTS-STARTPTS,"
                f"aformat=sample_rates=48000:channel_layouts=stereo[a{index}]",
            ])
            segments.append(f"[v{index}][a{index}]")
        filters.append(f"{''.join(segments)}concat=n={len(clips)}:v=1:a=1[v][a]")
        run(["ffmpeg", "-nostdin", "-v", "error", *inputs,
                "-filter_complex", ";".join(filters), "-map", "[v]", "-map", "[a]",
                "-c:v", "libx264", "-preset", preset, "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-movflags", "+faststart", str(output)], check=True)
        output.replace(target)


CAMERA_SIZE = (324, 576)
CAMERA_DISPLAY_SIZE = (162, 288)
VIEWER_SIZE = (216, 384)
THUMBNAIL_SIZE = (36, 64)
PLAYBACK_FPS = 24


def vertical_filter(width, height):
    return (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease:"
        f"force_divisible_by=2:reset_sar=1,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    )


def raw_video_output(*options):
    return [*options, "-c:v", "rawvideo", "-threads:v", "1", "-pix_fmt", "rgb24",
            "-f", "rawvideo", "pipe:1"]


def frame_at(source, position, dimensions):
    width, height = dimensions
    command = ["ffmpeg", "-v", "error", "-nostdin", "-ss", str(max(0, position)),
               "-i", str(source), "-map", "0:v:0", "-vf", vertical_filter(width, height)]
    result = run(command + raw_video_output("-frames:v", "1"), capture_output=True,
                    check=True, timeout=10)
    return result.stdout if len(result.stdout) == width * height * 3 else None


def playback_command(source, position):
    return [
        "ffmpeg", "-v", "error", "-nostdin", "-ss", str(position), "-re", "-i",
        str(source), "-map", "0:v:0", "-vf",
        f"fps={PLAYBACK_FPS},{vertical_filter(*VIEWER_SIZE)}",
        *raw_video_output(),
    ]


ROTATIONS = {
    "Auto": "",
    "90° derecha": "transpose=clock",
    "90° izquierda": "transpose=cclock",
    "180°": "hflip,vflip",
}


def capture_framing(width, height, fill=False):
    if not fill:
        return vertical_filter(width, height)
    sar = "if(gt(sar,0),sar,1)"
    return (f"crop=w='min(iw,ih*9/16/{sar})':h='min(ih,iw*16/9*{sar})',"
            f"scale={width}:{height},setsar=1")


def input_format(line):
    if "Parsed_showinfo" not in line:
        return None
    match = re.search(r"\bsar:(\d+)/(\d+)\s+s:(\d+)x(\d+)", line)
    if not match:
        return None
    numerator, denominator, width, height = map(int, match.groups())
    return width, height, numerator or 1, denominator or 1


def capture_command(video, fps, audio=None, target=None, orientation="Auto", fill=False):
    rotation = ROTATIONS[orientation]
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "info", "-n",
        *capture_input_arguments(video, fps, audio if target else None), "-nostats",
    ]
    if target:
        record_filters = [rotation, capture_framing(720, 1280, fill=True) if fill else ""]
        record_filter = ",".join(filter(None, record_filters))
        command += [
            "-stats_period", "0.1", "-progress", "pipe:2",
            "-map", "0:v:0", "-map", "0:a:0",
            *(["-vf", record_filter] if record_filter else []),
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", str(target),
        ]
    preview = ["fps=12", "showinfo=checksum=0", rotation, capture_framing(*CAMERA_SIZE, fill=fill)]
    return command + [
        "-map", "0:v:0", "-vf", ",".join(filter(None, preview)), *raw_video_output(),
    ]


def duration(source):
    result = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                     "-of", "csv=p=0", str(source)], capture_output=True, text=True,
                    check=True, timeout=10)
    return float(result.stdout)
