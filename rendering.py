"""Render and validate a countdown with FFmpeg."""

import math
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread

from configuration import CURVES, asset_path
from sources import LOCAL_INPUT, inspect, probe


def timing(media, cfg):
    duration = cfg["duration"] if cfg["duration"] is not None else media.duration
    if duration is None:
        raise ValueError("Set a duration for an image.")
    if duration > 3599:
        raise ValueError("Set a countdown duration of 3599 seconds or less.")
    frames = max(2, math.ceil(duration * cfg["fps"]))
    return frames, frames / cfg["fps"]


def gain(start, curve, time, end):
    fraction = f"clip({time}/{end},0,1)"
    progression = CURVES[curve].format(p=fraction)
    return f"{start}+(1-{start})*({progression})"


def text_filter(layer, name, height, content):
    shutil.copyfile(asset_path("fonts", layer["font"]), f"{name}.ttf")
    size = max(1, round(layer["size"] * height))
    return (f"drawtext=fontfile={name.name}.ttf:{content}:fontsize={size}"
            f":fontcolor={layer['color']}:x=w*{layer['x']}-tw/2:y=h*{layer['y']}-th/2"
            ":shadowcolor=black@0.75:shadowx=2:shadowy=2")


def background_filters(media, cfg, frames, duration):
    width, height, fps = cfg["width"], cfg["height"], cfg["fps"]
    still = "trim=end_frame=1," if media.kind == "image" else ""
    fit = (
        f"[0:{media.video}]{still}setpts=PTS-STARTPTS,fps={fps}:round=up,"
        f"scale={width}:{height}:force_original_aspect_ratio=decrease:"
        "force_divisible_by=2:reset_sar=1,format=yuv420p,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
        f"tpad=stop_mode=clone:stop={frames},trim=end_frame={frames}"
    )
    if cfg["background_start"] == 1:
        return [f"{fit}[background]"]

    opacity = gain(cfg["background_start"], cfg["background_curve"], "T", (frames - 1) / fps)
    # Evaluate the curve on a 2×2 mask instead of at every output pixel.
    level = f"round(255*({opacity}))"
    return [
        f"{fit}[base]",
        f"color=black:s={width}x{height}:r={fps}:d={duration},format=yuv420p[black]",
        f"nullsrc=s=2x2:r={fps}:d={duration},format=yuv420p,"
        f"geq=lum='{level}':cb='{level}':cr='{level}',"
        f"scale={width}:{height}:flags=neighbor[mask]",
        "[black][base][mask]maskedmerge[background]",
    ]


def text_filters(cfg, directory, frames):
    height, fps = cfg["height"], cfg["fps"]
    # FFmpeg's frame counter is zero-based. Reserve the final frame for 00:00.
    seconds = rf"if(gte(n\,{frames - 1})\,0\,ceil(({frames}-n)/{fps}))"
    digits = rf"text='%{{eif\:floor(({seconds})/60)\:d\:2}}\:%{{eif\:mod({seconds}\,60)\:d\:2}}'"
    overlays = [text_filter(cfg["countdown"], directory / "countdown", height, digits)]
    if cfg["heading"]["text"]:
        (directory / "heading.txt").write_text(cfg["heading"]["text"], encoding="utf-8")
        overlays.append(text_filter(cfg["heading"], directory / "heading", height,
                                    "textfile=heading.txt:expansion=none"))
    return f"[background]{','.join(overlays)}[text]"


def graph(path, media, cfg, directory, frames, duration):
    width, height = cfg["width"], cfg["height"]
    inputs = [*LOCAL_INPUT, "-i", str(path)]
    filters = background_filters(media, cfg, frames, duration)
    filters.append(text_filters(cfg, directory, frames))
    picture = "text"

    active_logos = [(corner, logo) for corner, logo in cfg["logos"].items() if logo["file"]]
    for index, (corner, logo) in enumerate(active_logos, 1):
        inputs.extend(["-i", str(asset_path("logos", logo["file"]))])
        margin = round(min(width, height) * logo["margin"])
        x = str(margin) if corner.endswith("left") else f"W-w-{margin}"
        y = str(margin) if corner.startswith("top") else f"H-h-{margin}"
        max_width = max(1, round(width * logo["width"]))
        filters.extend([
            f"[{index}:v]format=rgba,scale={max_width}:{height - 2 * margin}:"
            f"force_original_aspect_ratio=decrease[logo{index}]",
            f"[{picture}][logo{index}]overlay={x}:{y}[overlay{index}]",
        ])
        picture = f"overlay{index}"

    maps = ["-map", f"[{picture}]"]
    if media.audio is not None:
        end = (frames - 1) / cfg["fps"]
        volume = gain(cfg["audio_start"], cfg["audio_curve"], "t", end)
        filters.append(f"[0:{media.audio}]asetpts=PTS-STARTPTS,aresample=48000,apad,"
                       f"atrim=duration={duration},volume='{volume}':eval=frame[audio]")
        maps.extend(["-map", "[audio]", "-c:a", "aac", "-b:a", "192k", "-ac", "2"])
    return inputs, ";".join(filters), maps


def validate(path, cfg, frames, duration, audio_expected):
    info = probe(path)
    streams = info.get("streams", [])
    video = next((s for s in streams if s["codec_type"] == "video"), {})
    audio = next((s for s in streams if s["codec_type"] == "audio"), {})
    if not (video.get("codec_name") == "h264" and video.get("pix_fmt") == "yuv420p"
            and video.get("width") == cfg["width"] and video.get("height") == cfg["height"]
            and video.get("nb_frames") == str(frames)
            and (audio.get("codec_name") == "aac" if audio_expected else not audio)
            and "mp4" in info["format"]["format_name"].split(",")
            and abs(float(info["format"]["duration"]) - duration) <= 1 / cfg["fps"] + .05):
        raise ValueError("The rendered MP4 failed validation.")


class RenderStopped(Exception):
    """The caller requested cancellation."""


def check_stopped(cancel):
    if cancel is not None and cancel.is_set():
        raise RenderStopped()


def stop_process(process, cancel, finished):
    while not finished.wait(.1):
        if cancel.is_set():
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
            return


def encode(command, directory, duration, progress, cancel):
    with (directory / "stderr.log").open("w+") as errors:
        try:
            with subprocess.Popen(command, cwd=directory, stdout=subprocess.PIPE,
                                  stderr=errors, text=True) as process:
                finished = Event()
                watcher = None
                if cancel is not None:
                    watcher = Thread(target=stop_process, args=(process, cancel, finished))
                    watcher.start()
                try:
                    for line in process.stdout:
                        key, _, value = line.strip().partition("=")
                        if key == "out_time_us" and value.lstrip("-").isdigit():
                            progress(max(0, min(99, int(value) / 10000 / duration)))
                    status = process.wait()
                finally:
                    finished.set()
                    if watcher is not None:
                        watcher.join()
        except FileNotFoundError as exc:
            raise ValueError("FFmpeg is missing.") from exc
        check_stopped(cancel)
        if status:
            errors.seek(0)
            detail = errors.read(700).strip()
            raise ValueError(f"FFmpeg could not render the video. {detail}")


def render(source, destination, cfg, progress=lambda value: None, *, cancel=None):
    check_stopped(cancel)
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if source == destination or destination.suffix.lower() != ".mp4":
        raise ValueError("Choose a separate output path ending in .mp4.")
    media = inspect(source)
    frames, duration = timing(media, cfg)
    with TemporaryDirectory(prefix="countdown-", dir=destination.parent) as temp:
        directory = Path(temp)
        result = directory / "output.mp4"
        inputs, filters, maps = graph(source, media, cfg, directory, frames, duration)
        command = ["ffmpeg", "-hide_banner", "-v", "error", "-nostdin", "-xerror", "-progress", "pipe:1",
                   "-filter_complex_threads", "2", *inputs, "-filter_complex", filters,
                   *maps, "-t", str(duration), "-c:v", "libx264", "-threads", "4",
                   "-pix_fmt", "yuv420p", "-preset", cfg["preset"], "-crf", "19",
                   "-movflags", "+faststart", str(result)]
        check_stopped(cancel)
        encode(command, directory, duration, progress, cancel)
        validate(result, cfg, frames, duration, media.audio is not None)
        check_stopped(cancel)
        result.replace(destination)
    progress(100)
