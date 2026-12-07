# Riron

A DAW whose only knowledge is music theory.

Riron contains no learned data from existing music. Its knowledge is explicit music theory — scales, chords, harmony, counterpoint, rhythm, form — stored as readable rules and data. Every suggestion the theory engine makes comes with its reason. All bundled sounds are synthesized; no recorded sample library is included.

Status: Stage 1 (foundation). The product specification lives in [docs/SPEC.md](docs/SPEC.md) (Japanese). Technology selection and current limits are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Run

```sh
python3 -m venv .venv
. .venv/bin/activate  # Windowsでは .venv\Scripts\activate
python -m pip install -r requirements.txt
python -m riron.app
```

Linux audio output also requires the operating system's PortAudio library. Without it, editing and WAV export still work, but realtime playback cannot start.

Useful verification commands:

```sh
python3 -m unittest discover -s tests -v
python3 -m riron.cli scenario --outdir out/scenario
python3 -m riron.cli measure out/scenario/success-scenario.riron.json
python3 -m riron.app --smoke   # requires a display; xvfb-run can be used on headless Linux
```

License: MIT.
