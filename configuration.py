"""Load and validate render settings shared by Flask and the CLI."""

import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PRESETS = ("ultrafast", "veryfast", "fast", "medium")
CURVES = {
    "linear": "{p}",
    "ease-in": "pow({p},2)",
    "ease-out": "1-pow(1-({p}),2)",
    "smoothstep": "pow({p},2)*(3-2*({p}))",
}


def defaults():
    return json.loads((ROOT / "defaults.json").read_text(encoding="utf-8"))


def upload_directory(folder):
    root = Path(os.environ.get("HADIKINO_USER_ASSETS") or ROOT / "assets")
    return root / folder


def asset_path(folder, name):
    uploaded = upload_directory(folder) / name
    return uploaded if uploaded.is_file() else ROOT / "assets" / folder / name


def asset_names(folder):
    extensions = {"fonts": {".ttf", ".otf"}, "logos": {".png"}}[folder]
    files = set()
    for directory in (ROOT / "assets" / folder, upload_directory(folder)):
        if directory.is_dir():
            files.update(path.name for path in directory.iterdir()
                         if path.is_file() and path.suffix.lower() in extensions)
    return sorted(files)


def merge(base, overrides):
    if not isinstance(overrides, dict):
        raise ValueError("Settings must be an object.")
    for key, value in overrides.items():
        if key not in base:
            raise ValueError(f"Unknown setting: {key}")
        base[key] = merge(base[key], value) if isinstance(base[key], dict) else value
    return base


def number(value, name, minimum, maximum, integer=False):
    types = (int,) if integer else (int, float)
    if type(value) not in types or not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}.")


def settings(overrides):
    cfg = merge(defaults(), overrides)
    for key in ("width", "height"):
        number(cfg[key], key, 64, 3840, integer=True)
        if cfg[key] % 2:
            raise ValueError(f"{key} must be even.")
    number(cfg["fps"], "Frame rate", 1, 60, integer=True)
    if cfg["preset"] not in PRESETS:
        raise ValueError("Invalid encoding preset.")
    if cfg["duration"] is not None:
        number(cfg["duration"], "Duration", 0.1, 3599)
    for key in ("background", "audio"):
        number(cfg[f"{key}_start"], f"{key} start", 0, 1)
        if cfg[f"{key}_curve"] not in list(CURVES):
            raise ValueError(f"Invalid {key} curve.")
    fonts = asset_names("fonts")
    for key in ("countdown", "heading"):
        layer = cfg[key]
        if layer["font"] not in fonts:
            raise ValueError(f"Unknown {key} font.")
        if not isinstance(layer["color"], str) or not re.fullmatch(r"#[\da-fA-F]{6}", layer["color"], re.ASCII):
            raise ValueError(f"Invalid {key} color.")
        number(layer["size"], f"{key} size", .01, .8)
        for axis in ("x", "y"):
            number(layer[axis], f"{key} {axis}", 0, 1)
    heading = cfg["heading"]["text"]
    if not isinstance(heading, str) or len(heading) > 160 or any(ord(char) < 32 for char in heading):
        raise ValueError("Heading must be a single line of up to 160 characters.")
    logos = ["", *asset_names("logos")]
    for logo in cfg["logos"].values():
        if logo["file"] not in logos:
            raise ValueError("Unknown logo file.")
        number(logo["width"], "Logo width", .01, .5)
        number(logo["margin"], "Logo margin", 0, .25)
    return cfg
