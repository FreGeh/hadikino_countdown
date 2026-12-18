# HaDiKino Countdown Generator

Erstellt einen Countdown als MP4 aus einem Video, einem Bild oder einem YouTube-Link.

## Fertiges Programm starten

Die Datei `HaDiKino-linux-x86_64.run` enthält die Anwendung, Python, FFmpeg und Deno. Die Datei ist für Linux auf x86-64 mit glibc ab 2.28 und `xz` gebaut. Du brauchst keine installierte Python-Umgebung oder FFmpeg-Version.

```sh
chmod +x HaDiKino-linux-x86_64.run
./HaDiKino-linux-x86_64.run
```

Der Server öffnet die Seite im Standardbrowser. Ist Port 8000 belegt, wählt das System einen freien Port. Mit `PORT=0` kannst du immer automatisch einen freien Port wählen lassen. Mit Strg+C im Terminal beendest du ihn. Hochgeladene Logos und Schriften bleiben unter `~/.local/share/hadikino/assets/` gespeichert, sofern `XDG_DATA_HOME` nicht gesetzt ist.

## Aus dem Quellcode starten

Du brauchst Python 3.10 oder neuer und FFmpeg 8 mit `ffprobe`, `drawtext` und `libx264`.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Öffne die Adresse, die im Terminal steht. Lade einen Hintergrund hoch oder importiere einen YouTube-Link. Bei Videos wird die Länge übernommen. Bei Bildern gibst du die Dauer in Sekunden ein. Bei Bedarf kannst du Text, Logos und Schriften ändern. **Render MP4** erstellt das Video, **Stop rendering** bricht den Export ab.

```sh
python cli.py --input video.mp4 --output countdown.mp4
./HaDiKino-linux-x86_64.run cli --input bild.png --duration 15 --output countdown.mp4
```

## Dateiaufbau

- `defaults.json` enthält die Standardwerte. Logos und Schriften liegen in `assets/`.
- `sources.py` lädt und prüft die Medien. `rendering.py` erstellt und prüft das MP4.
- `app.py` startet die Webanwendung. Die Oberfläche liegt in `templates/` und `static/`.
- `cli.py` startet den Export über die Kommandozeile.
- `packaging/build-linux.sh` baut die ausführbare Datei in `dist/`. Das Skript erwartet die Linux-x86-64-Archive von [Python Build Standalone](https://github.com/astral-sh/python-build-standalone/releases), [FFmpeg 8 (GPL)](https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases) und [Deno](https://github.com/denoland/deno/releases) sowie die Deno-Lizenzdatei. Ohne Argumente zeigt es die Reihenfolge an.

## GitHub-Release erstellen

Sobald der Code auf GitHub liegt, starte den Workflow **Linux executable** unter **Actions**, um einen Test-Build herunterzuladen. Ein Tag mit dem Präfix `v` startet denselben Build und veröffentlicht nach dem Test das Programm samt Prüfsumme unter **Releases**.

```sh
git tag v0.1.0
git push origin v0.1.0
```
