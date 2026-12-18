"""Single-process Flask interface and local background jobs."""

import errno
import os
import shutil
import socket
import sys
import time
import webbrowser
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from uuid import uuid4

from flask import Flask, abort, jsonify, render_template, request, send_from_directory
from werkzeug.serving import make_server
from werkzeug.utils import secure_filename

from configuration import CURVES, PRESETS, asset_names, asset_path, defaults, settings, upload_directory
from rendering import RenderStopped, render, timing
from sources import MAX_UPLOAD, download, inspect, preview, save_asset, youtube_url

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD
workspace = TemporaryDirectory(prefix="hadikino-")
lock = Lock()
jobs = {}
ACTIVE = {"importing", "rendering", "stopping"}
BUSY = "An import or render is already running. Try again when it finishes."
ASSET_LIMIT = 8 * 1024 * 1024
RETENTION = 6 * 3600


@app.errorhandler(413)
def too_large(_error):
    return {"error": "Uploads are limited to 250 MiB."}, 413


@app.get("/")
def index():
    return render_template("index.html", settings=defaults(), curves=list(CURVES), presets=PRESETS,
                           fonts=asset_names("fonts"), logos=asset_names("logos"))


@app.get("/assets/<folder>/<name>")
def asset(folder, name):
    if folder not in {"fonts", "logos"} or name not in asset_names(folder):
        abort(404)
    return send_from_directory(asset_path(folder, name).parent, name)


@app.post("/assets/<folder>")
def upload_asset(folder):
    extensions = {"logos": {".png", ".jpg", ".jpeg", ".webp"}, "fonts": {".ttf", ".otf"}}
    if folder not in extensions:
        abort(404)
    upload = request.files.get("file")
    if not upload:
        return {"error": "Select an asset to upload."}, 400
    filename = Path(upload.filename)
    suffix = filename.suffix.lower()
    if suffix not in extensions[folder]:
        return {"error": "Choose a PNG, JPEG or WebP logo, or a TTF or OTF font."}, 400
    data = upload.stream.read(ASSET_LIMIT + 1)
    if not data or len(data) > ASSET_LIMIT:
        return {"error": "Assets must be between 1 byte and 8 MiB."}, 400
    if folder == "fonts" and data[:4] not in {b"OTTO", b"\x00\x01\x00\x00", b"true"}:
        return {"error": "Could not read the font."}, 400
    stem = secure_filename(filename.stem)[:64] or "asset"
    name = f"upload-{uuid4().hex[:12]}-{stem}{'.png' if folder == 'logos' else suffix}"
    try:
        directory = upload_directory(folder)
        directory.mkdir(parents=True, exist_ok=True)
        save_asset(data, folder, name, directory)
    except ValueError as exc:
        return {"error": f"Could not read the asset. {exc}"}, 400
    except OSError:
        app.logger.exception("Asset save failed")
        return {"error": "Could not save the asset."}, 500
    return {"name": name, "label": filename.name}, 201


def update(job, **changes):
    with lock:
        job.update(changes, updated=time.monotonic())


def run_job(job, task, failure_state, *args):
    try:
        result = task(job, *args)
    except RenderStopped:
        result = {"state": "stopped"}
    except (ValueError, OSError) as exc:
        result = {"state": failure_state, "error": str(exc)}
    except Exception:
        app.logger.exception("Job failed")
        result = {"state": failure_state, "error": "Job failed unexpectedly."}

    with lock:
        cancel = job.pop("cancel", None)
        if cancel and cancel.is_set():
            result = {"state": "stopped"}
        job.update(result, updated=time.monotonic())


def acquire(job, url):
    directory = job["directory"]
    path = download(url, directory) if url else directory / "upload"
    media = inspect(path)
    preview(path, media, directory / "preview.jpg")
    return {"state": "ready", "path": path, "media": media}


@app.post("/jobs")
def create_job():
    upload = request.files.get("file")
    url = request.form.get("url", "").strip()
    if bool(upload) == bool(url):
        return {"error": "Select one file or enter a YouTube URL."}, 400
    if url:
        try:
            url = youtube_url(url)
        except ValueError as exc:
            return {"error": str(exc)}, 400
    with lock:
        if any(job["state"] in ACTIVE for job in jobs.values()):
            return {"error": BUSY}, 503
        now = time.monotonic()
        for key, old in list(jobs.items()):
            if now - old["updated"] > RETENTION:
                shutil.rmtree(old["directory"], ignore_errors=True)
                del jobs[key]
        if len(jobs) >= 24:
            oldest = min(jobs, key=lambda key: jobs[key]["updated"])
            shutil.rmtree(jobs.pop(oldest)["directory"], ignore_errors=True)
        key = uuid4().hex
        directory = Path(workspace.name) / key
        directory.mkdir()
        job = jobs[key] = {"directory": directory, "state": "importing", "updated": now}
    try:
        if upload:
            upload.save(directory / "upload")
        Thread(target=run_job, args=(job, acquire, "failed", url)).start()
    except (OSError, RuntimeError) as exc:
        update(job, state="failed", error=str(exc))
        return {"error": "Could not start the import."}, 500
    return {"id": key}, 202


def find_job(key):
    job = jobs.get(key)
    if job is None:
        abort(404)
    job["updated"] = time.monotonic()
    return job


@app.get("/jobs/<key>")
def status(key):
    with lock:
        job = find_job(key)
        result = {field: job[field] for field in ("state", "progress", "error") if field in job}
        if media := job.get("media"):
            result.update(kind=media.kind, duration=media.duration, has_audio=media.audio is not None)
    return jsonify(result)


def export(job, cfg):
    render(job["path"], job["directory"] / "countdown.mp4", cfg,
           lambda value: update(job, progress=round(value)), cancel=job["cancel"])
    return {"state": "done"}


@app.post("/jobs/<key>/render")
def start_render(key):
    try:
        cfg = settings(request.get_json(silent=True))
        with lock:
            job = find_job(key)
            if any(item["state"] in ACTIVE for item in jobs.values()):
                return {"error": BUSY}, 503
            if not job.get("media"):
                return {"error": "The source is not ready to render."}, 409
            timing(job["media"], cfg)
            worker = Thread(target=run_job, args=(job, export, "render_failed", cfg))
            job.update(state="rendering", progress=0, cancel=Event())
            job.pop("error", None)
            try:
                worker.start()
            except RuntimeError as exc:
                job.update(state="render_failed", error=str(exc))
                job.pop("cancel")
                return {"error": "Could not start rendering."}, 500
    except ValueError as exc:
        return {"error": str(exc)}, 400
    return {"state": "rendering"}, 202


@app.post("/jobs/<key>/stop")
def stop_render(key):
    with lock:
        job = find_job(key)
        if job["state"] == "rendering":
            job["cancel"].set()
            job["state"] = "stopping"
        return {"state": job["state"]}


@app.get("/jobs/<key>/<file>")
def file_for_job(key, file):
    with lock:
        job = find_job(key)
        if file == "preview.jpg" and job.get("media"):
            return send_from_directory(job["directory"], file, max_age=0)
        if file == "countdown.mp4" and job["state"] == "done":
            return send_from_directory(job["directory"], file, as_attachment=True, max_age=0)
    abort(404)


def bind_server(host, port):
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    try:
        listener = socket.create_server((host, port), family=family)
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
        print(f"Port {port} is already in use. Choosing a free port.", file=sys.stderr)
        listener = socket.create_server((host, 0), family=family)

    # Give Werkzeug the listening socket directly, so the port stays reserved.
    with listener:
        return make_server(host, listener.getsockname()[1], app, threaded=True,
                           fd=listener.fileno())


def main(open_browser=False):
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    server = bind_server(host, port)

    browser_host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(host, host)
    if ":" in browser_host:
        browser_host = f"[{browser_host}]"
    url = f"http://{browser_host}:{server.port}/"
    print(f"HaDiKino Countdown Generator: {url}", flush=True)
    if open_browser:
        Thread(target=webbrowser.open, args=(url,), daemon=True).start()

    with server:
        server.serve_forever()


if __name__ == "__main__":
    main(open_browser="--open-browser" in sys.argv[1:])
