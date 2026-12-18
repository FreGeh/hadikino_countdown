# HaDiKino Countdown Generator

MP4 countdowns from videos, images, or YouTube links.

## Run

- Download `countdown_generator.run` from the [latest release](https://github.com/FreGeh/hadikino_countdown/releases/latest).
- you need Linux x86-64 with `xz`.

```sh
chmod +x countdown_generator.run
./countdown_generator.run
```

- Opens in your browser. `Ctrl+C` to stop the server.

## Use

- Drop a video or image, or paste a YouTube link and click **Import**.
- Videos use their source length by default. Enter a duration for images.
- Optional: heading, logos, fonts, and fades.
- **Render MP4**, then **Download MP4**.

## Run from source

- Python 3.10+ and FFmpeg 8 with `ffprobe`, `drawtext`, and `libx264`.

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python app.py
```

- Open the URL printed in the terminal.
