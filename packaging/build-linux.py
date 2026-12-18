"""Build the standalone Linux x86-64 executable and release files."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

PROJECT = Path(__file__).resolve().parent.parent
EXECUTABLE = "HaDiKino-linux-x86_64.run"
FFMPEG_API = "https://api.github.com/repos/FFmpeg-Builds/FFmpeg-Builds"
PYTHON = "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.13.18%2B20261215-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"
DENO = "https://github.com/denoland/deno/releases/download/v2.9.9/deno-x86_64-unknown-linux-gnu.zip"
DENO_LICENSE = "https://raw.githubusercontent.com/denoland/deno/v2.9.9/LICENSE.md"


def fetch(url, destination):
    subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location",
                    "--retry", "3", "--max-time", "180", "--output", str(destination), url],
                   check=True)


def sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def download(url, checksum, destination):
    if destination.is_file() and sha256(destination) == checksum:
        return
    fetch(url, destination)
    if sha256(destination) != checksum:
        raise ValueError(f"Checksum mismatch: {destination.name}")


def fetch_runtimes(directory):
    directory.mkdir(parents=True, exist_ok=True)
    metadata = directory / "ffmpeg-release.json"
    fetch(f"{FFMPEG_API}/releases/tags/latest", metadata)
    latest = json.loads(metadata.read_text(encoding="utf-8"))
    stamp = re.search(r"\((\d{4}-\d{2}-\d{2}) (\d{2}):(\d{2})\)", latest["name"])
    if stamp is None:
        raise ValueError(f"Unrecognized FFmpeg release title: {latest['name']}")
    build_tag = "autobuild-" + "-".join(stamp.groups())
    fetch(f"{FFMPEG_API}/releases/tags/{build_tag}", metadata)
    release = json.loads(metadata.read_text(encoding="utf-8"))
    ffmpeg = next(asset for asset in release["assets"]
                  if asset["name"].endswith("-linux64-gpl-8.1.tar.xz"))
    revision = re.search(r"-g([a-f0-9]+)-linux64", ffmpeg["name"])[1]
    checksum = ffmpeg["digest"].removeprefix("sha256:")
    download(ffmpeg["browser_download_url"], checksum, directory / "ffmpeg.tar.xz")
    download(PYTHON, "ff74eb4cbfedf13968cb04545b4626bbcd1c05bf976f7dbaa625cb5143ef44b7",
             directory / "python.tar.gz")
    download(DENO, "96d071a7efe3104f3aab665ea4cfd7be8268a9b0e1ecdb4648b0108da91dd909",
             directory / "deno.zip")
    download(DENO_LICENSE, "f62497fffecc0852960c8d3e6934b9db86d16396e9b604072e923892cae3a588",
             directory / "deno-LICENSE.md")

    fetch(f"{FFMPEG_API}/git/ref/tags/{build_tag}", metadata)
    build_commit = json.loads(metadata.read_text(encoding="utf-8"))["object"]["sha"]
    recipe = f"https://github.com/FFmpeg-Builds/FFmpeg-Builds/tree/{build_commit}"
    source = f"https://github.com/FFmpeg/FFmpeg/tree/{revision}"
    return (
        "# HaDiKino Linux x86-64 runtime sources\n\n"
        f"- [FFmpeg source]({source}), [build recipe and dependency revisions]({recipe}), "
        f"and [original binary]({ffmpeg['browser_download_url']}) (SHA-256 `{checksum}`).\n"
        "- [Python Build Standalone](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215) "
        "and [CPython 3.13.18](https://github.com/python/cpython/tree/v3.13.18).\n"
        "- [Deno 2.9.9](https://github.com/denoland/deno/tree/v2.9.9).\n\n"
        "Run the executable with `--licenses` to print the bundled license files.\n"
    )


def stage_bundle(runtimes, stage):
    (stage / "bin").mkdir(parents=True)
    (stage / "licenses").mkdir()
    (stage / "app").mkdir()
    subprocess.run(["tar", "-xf", runtimes / "python.tar.gz", "-C", stage], check=True)

    ffmpeg = stage.parent / "ffmpeg"
    ffmpeg.mkdir()
    subprocess.run(["tar", "-xf", runtimes / "ffmpeg.tar.xz", "-C", ffmpeg,
                    "--strip-components=1"], check=True)
    for name in ("ffmpeg", "ffprobe"):
        shutil.copy2(ffmpeg / "bin" / name, stage / "bin" / name)
    shutil.copyfile(ffmpeg / "LICENSE.txt", stage / "licenses" / "FFmpeg-LICENSE.txt")
    shutil.copyfile(runtimes / "deno-LICENSE.md", stage / "licenses" / "Deno-LICENSE.md")
    deno = stage / "bin" / "deno"
    with ZipFile(runtimes / "deno.zip") as archive, archive.open("deno") as binary, deno.open("wb") as file:
        shutil.copyfileobj(binary, file)
    deno.chmod(0o755)

    python = stage / "python" / "bin" / "python3"
    requirements = PROJECT / "requirements.txt"
    wheels = runtimes / "wheels"
    subprocess.run([python, "-m", "pip", "download", "--only-binary=:all:",
                    "--platform", "manylinux_2_28_x86_64", "--platform", "manylinux2014_x86_64",
                    "--dest", wheels, "-r", requirements], check=True)
    subprocess.run([python, "-m", "pip", "install", "--no-compile", "--no-index",
                    "--find-links", wheels, "-r", requirements], check=True)

    for name in ("app.py", "cli.py", "configuration.py", "rendering.py", "sources.py", "defaults.json"):
        shutil.copyfile(PROJECT / name, stage / "app" / name)
    for name in ("assets", "static", "templates"):
        shutil.copytree(PROJECT / name, stage / "app" / name, ignore=shutil.ignore_patterns("upload-*"))


def write_release(stage, sources):
    dist = PROJECT / "dist"
    dist.mkdir(exist_ok=True)
    payload = stage.parent / "payload.tar"
    subprocess.run(["tar", "-cf", payload, "-C", stage, "."], check=True)
    subprocess.run(["xz", "-T2", "-4", payload], check=True)
    with TemporaryDirectory(dir=dist) as temp:
        output = Path(temp) / EXECUTABLE
        with output.open("wb") as file:
            file.write((PROJECT / "packaging" / "run-linux.sh").read_bytes())
            with payload.with_suffix(".tar.xz").open("rb") as archive:
                shutil.copyfileobj(archive, file)
        output.chmod(0o755)
        output.replace(dist / EXECUTABLE)
    (dist / f"{EXECUTABLE}.sha256").write_text(
        f"{sha256(dist / EXECUTABLE)}  {EXECUTABLE}\n", encoding="utf-8")
    (dist / "bundle-sources.md").write_text(sources, encoding="utf-8")
    print(f"Created {dist / EXECUTABLE}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, help="Reuse downloaded runtimes and Python wheels")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="hadikino-build-") as temp:
        work = Path(temp)
        runtimes = args.cache or work / "runtimes"
        sources = fetch_runtimes(runtimes)
        stage = work / "stage"
        stage_bundle(runtimes, stage)
        write_release(stage, sources)


if __name__ == "__main__":
    main()
