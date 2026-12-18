"""Download and verify the Linux x86-64 build inputs."""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

FFMPEG_API = "https://api.github.com/repos/FFmpeg-Builds/FFmpeg-Builds"
PYTHON = "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.13.18%2B20261215-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"
DENO = "https://github.com/denoland/deno/releases/download/v2.9.9/deno-x86_64-unknown-linux-gnu.zip"
DENO_LICENSE = "https://raw.githubusercontent.com/denoland/deno/v2.9.9/LICENSE.md"


def fetch(url, destination):
    subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location",
                    "--retry", "3", "--max-time", "180", "--output", str(destination), url],
                   check=True)


def download(url, checksum, destination):
    fetch(url, destination)
    with destination.open("rb") as file:
        actual = hashlib.file_digest(file, "sha256").hexdigest()
    if actual != checksum:
        raise ValueError(f"Checksum mismatch: {destination.name}")


def main():
    directory = Path(sys.argv[1])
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
    (directory / "bundle-sources.md").write_text(
        "# HaDiKino Linux x86-64 runtime sources\n\n"
        f"- [FFmpeg source]({source}), [build recipe and dependency revisions]({recipe}), "
        f"and [original binary]({ffmpeg['browser_download_url']}) (SHA-256 `{checksum}`).\n"
        "- [Python Build Standalone](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215) "
        "and [CPython 3.13.18](https://github.com/python/cpython/tree/v3.13.18).\n"
        "- [Deno 2.9.9](https://github.com/denoland/deno/tree/v2.9.9).\n\n"
        "Run the executable with `--licenses` to print the bundled license files.\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
