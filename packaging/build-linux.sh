#!/bin/sh
# Build the standalone Linux x86-64 release from the upstream archives.
set -eu

if [ "$#" -ne 4 ]; then
    echo "Usage: $0 PYTHON.tar.gz FFMPEG.tar.xz DENO.zip DENO-LICENSE.md" >&2
    exit 2
fi

project=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
stage="$work/stage"
mkdir -p "$stage/bin" "$stage/app" "$stage/licenses" "$work/ffmpeg"

tar -xf "$1" -C "$stage"
tar -xf "$2" -C "$work/ffmpeg" --strip-components=1
cp "$work/ffmpeg/bin/ffmpeg" "$work/ffmpeg/bin/ffprobe" "$stage/bin/"
cp "$work/ffmpeg/LICENSE.txt" "$stage/licenses/FFmpeg-LICENSE.txt"
unzip -p "$3" deno > "$stage/bin/deno"
chmod +x "$stage/bin/deno"
cp "$4" "$stage/licenses/Deno-LICENSE.md"

"$stage/python/bin/python3" -m pip install --no-compile -r "$project/requirements.txt"
tar -C "$project" --exclude='upload-*' -cf "$work/app.tar" \
    app.py cli.py configuration.py rendering.py sources.py defaults.json assets static templates
tar -xf "$work/app.tar" -C "$stage/app"
tar -C "$stage" -cf "$work/payload.tar" app bin licenses python
xz -T2 -4 "$work/payload.tar"

mkdir -p "$project/dist"
output="$project/dist/HaDiKino-linux-x86_64.run"
cat "$project/packaging/run-linux.sh" "$work/payload.tar.xz" > "$output.tmp"
chmod +x "$output.tmp"
mv "$output.tmp" "$output"
printf 'Created %s\n' "$output"
