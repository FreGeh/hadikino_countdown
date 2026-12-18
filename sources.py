"""Acquire and inspect local media using command-line tools."""

import json
import math
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

MAX_UPLOAD = 250 * 1024 * 1024
IMAGE_FORMATS = "png_pipe,jpeg_pipe,webp_pipe,bmp_pipe,tiff_pipe,avif"
LOCAL_INPUT = ["-protocol_whitelist", "file", "-format_whitelist",
               f"{IMAGE_FORMATS},mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpeg,mpegts,flv,ogg,asf"]
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}


@dataclass(frozen=True)
class Media:
    kind: str
    duration: float | None
    video: int
    audio: int | None


def run(args, timeout, *, cwd=None):
    try:
        return subprocess.run(args, capture_output=True, text=True, errors="replace",
                              check=True, timeout=timeout, cwd=cwd).stdout
    except FileNotFoundError as exc:
        raise ValueError(f"Required tool is missing: {args[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"{args[0]} timed out.") from exc
    except subprocess.CalledProcessError as exc:
        error = exc.stderr.strip().splitlines()
        raise ValueError(error[-1][:500] if error else f"{args[0]} failed.") from exc


def probe(path):
    return json.loads(run(["ffprobe", "-v", "error", *LOCAL_INPUT, "-show_format",
                           "-show_streams", "-of", "json", str(path.resolve())], 30))


def inspect(path):
    try:
        info = probe(path)
    except ValueError as exc:
        raise ValueError(f"Could not read the media. {exc}") from exc
    streams = info.get("streams", [])
    video = next((s for s in streams if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if not video or not video.get("width") or not video.get("height"):
        raise ValueError("Select an image or a video with a picture track.")
    audio = next((s["index"] for s in streams if s["codec_type"] == "audio"), None)
    fmt = info["format"]
    formats = set(fmt["format_name"].split(","))
    if formats.intersection(IMAGE_FORMATS.split(",")) or fmt.get("tags", {}).get("major_brand") == "avif":
        return Media("image", None, video["index"], None)
    for value in (video.get("duration"), fmt.get("duration")):
        try:
            duration = float(value)
        except (ValueError, TypeError):
            continue
        if math.isfinite(duration) and duration > 0:
            return Media("video", duration, video["index"], audio)
    raise ValueError("Could not determine the video duration.")


def youtube_url(value):
    try:
        url = urlsplit(value)
        if (url.scheme not in {"https", "http"} or url.hostname not in YOUTUBE_HOSTS
                or url.username is not None or url.port is not None):
            raise ValueError
        if url.hostname == "youtu.be":
            video_id = url.path.removeprefix("/")
        elif url.path == "/watch":
            video_id = parse_qs(url.query).get("v", [""])[0]
        else:
            match = re.fullmatch(r"/(?:shorts|live|embed)/([^/]+)", url.path)
            video_id = match[1] if match else ""
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
            return f"https://www.youtube.com/watch?v={video_id}"
    except (ValueError, TypeError):
        pass
    raise ValueError("Enter a YouTube video URL.")


def download(url, directory):
    url = youtube_url(url)
    try:
        output = run([sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-playlist",
                      "--no-progress", "--abort-on-unavailable-fragments", "--match-filter", "!is_live",
                      "--socket-timeout", "20", "--max-filesize", str(MAX_UPLOAD),
                      "-f", "bv*[height<=1080]+ba/b[height<=1080]",
                      "--merge-output-format", "mp4", "--print", "after_move:filepath",
                      "-o", str(directory.resolve() / "youtube.%(ext)s"), "--", url], 600)
    except ValueError as exc:
        raise ValueError(f"YouTube import failed. {exc}") from exc
    lines = output.strip().splitlines()
    path = Path(lines[-1]) if lines else None
    if not path or path.parent != directory.resolve() or not path.is_file():
        raise ValueError("YouTube import did not produce a file. Check availability and size.")
    if path.stat().st_size > MAX_UPLOAD:
        raise ValueError("The downloaded media exceeds 250 MiB.")
    return path


def preview(path, media, destination):
    run(["ffmpeg", "-v", "error", "-nostdin", *LOCAL_INPUT, "-i", str(path.resolve()),
         "-map", f"0:{media.video}", "-vf", "scale=960:540:force_original_aspect_ratio=decrease:reset_sar=1",
         "-frames:v", "1", "-threads", "1", "-y", str(destination.resolve())], 30)
    if not destination.is_file():
        raise ValueError("Could not decode a preview frame.")


def save_asset(data, folder, name, directory):
    """Validate an uploaded asset and publish it atomically."""
    with TemporaryDirectory(prefix="asset-", dir=directory) as temp:
        temp = Path(temp)
        source = temp / "input"
        source.write_bytes(data)
        if folder == "logos":
            info = probe(source)
            if not set(info["format"]["format_name"].split(",")) & {"png_pipe", "jpeg_pipe", "webp_pipe"}:
                raise ValueError("Choose a PNG, JPEG or WebP logo.")
            result = temp / "logo.png"
            run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", *LOCAL_INPUT, "-i", str(source),
                 "-vf", "scale='min(iw,1024)':'min(ih,1024)':force_original_aspect_ratio=decrease",
                 "-frames:v", "1", "-threads", "1", "-pix_fmt", "rgba", str(result)], 20)
        else:
            result = source
            run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-f", "lavfi", "-i", "color=s=64x64",
                 "-vf", "drawtext=fontfile=input:text=00", "-frames:v", "1", "-f", "null", "-"],
                15, cwd=temp)
        if not result.is_file():
            raise ValueError("Could not decode the uploaded asset.")
        result.replace(directory / name)
