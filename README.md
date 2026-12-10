# Voice Cloning Studio

A private, local app that turns text (Khmer, English or both) into speech and can clone **your own voice** (or a voice
you have permission to use) with the open **VoxCPM2** speech model.

Everything runs on your computer. There is no account, cloud service, database, paid API or telemetry. Your recordings
and generated audio stay inside this folder.

```
Browser  →  one local server (FastAPI, 127.0.0.1 only)  →  VoxCPM2 model  →  files in this folder
```

There is **one** program to run. The same server shows the web interface and runs the speech model, so there is no
separate AI server or database to start.

## Quick start (macOS)

Open Terminal in this folder (the one containing `start.sh`) and run:

```bash
./start.sh
```

That is the same command for the first run and every day after.

* **First run:** it checks your tools, creates the Python environment, installs the packages, builds the web
  interface, and then **asks before** anything large: installing PyTorch + VoxCPM (several GB) or installing missing
  tools with Homebrew. Say `n` to skip a step; nothing large is downloaded without your yes.
* **Later runs:** it sees everything is installed, does not reinstall anything, starts the server, waits until it
  answers, prints the address and opens your browser at **http://localhost:8000**.
* **Stop:** press **Ctrl+C** in the Terminal window. It shuts the server down completely.

If the app is already running, `./start.sh` does not start a second copy; it just opens the browser. If port 8000 is
used by something else, it tells you what and stops, and never kills another program.

| Command | What it does |
| --- | --- |
| `./start.sh` | Set up if needed, start the app, open the browser |
| `./start.sh --setup` | Install or refresh dependencies only, then exit |
| `./start.sh --check` | Report tools, packages, hardware and model status. Starts nothing |
| `./start.sh --dev` | Developer mode: Vite on http://localhost:5173 with an auto-reloading backend |
| `./start.sh --help` | Usage |
| `--yes`, `--no-open` | Add to any of the above: answer "yes" to install prompts / do not open the browser |

### What you need

* macOS (Apple Silicon or Intel) with **Python 3.10, 3.11 or 3.12**, **Node 18+** and **FFmpeg**.
  If any are missing, `./start.sh` offers to install them with Homebrew (`brew install python@3.12 node ffmpeg`).
* Free disk space for PyTorch and the model (several GB each; the Models page shows the model size before you
  download). The app refuses to download or generate when free space is below the limit in Settings (default 10 GB).
* Memory: see [Hardware requirements](#hardware-requirements).

## Download the model

The speech model is **not** downloaded by `./start.sh --setup`. After the app opens:

1. Go to **Models** and press **Download model**. It can be cancelled and resumed; it continues from the bytes already
   on disk.
2. Press **Run a test generation**. Only after this real test succeeds does the app label the model *Tested* and show
   the device and speed it actually used.

When the app is started with the model missing, the terminal says so and offers to start the download for you (it asks
first). If huggingface.co is slow or blocked for you, set `HF_ENDPOINT` in `.env`.

Where it goes: `models/voxcpm2/` inside this folder. Model files are never re-downloaded once complete.

## Generate speech

1. Open **Text to Speech**.
2. Type or paste your script: Khmer, English or a mix. The *Mixed sample* button fills in an example.
3. Choose a voice mode (plain voice, or one of the cloning modes once you have a voice profile).
4. Press **Generate speech**, then play the preview in the page.
5. Download as **WAV** (full quality, 48 kHz from VoxCPM2) or **MP3** (made with FFmpeg), and optionally subtitles.

## Clone your own voice

1. Record 10–30 seconds of clear speech in a quiet room ([tips](docs/reference-recording.md)).
2. Open **Voice Cloning**, record in the page or upload the file, and type **exactly** what you said as the transcript.
3. Tick the consent box (it is your voice, or you have permission), name it and save.
4. In **Text to Speech**, choose *Controllable cloning* (or *High-fidelity cloning* for the closest match), pick your
   profile and generate.

Only clone voices you own or have clear permission to use. Voice recordings are never uploaded anywhere.

## Where your files are

Everything is plain files in this folder (move it with `VCS_STORAGE` in `.env`):

| Folder | Contents |
| --- | --- |
| `storage/generated/` | Every generated audio file (WAV, plus MP3 when you export one) |
| `storage/voice-profiles/` | One folder per voice: reference audio, transcript, consent |
| `exports/` | Export packages from Batch Studio (never overwritten; a numbered copy is made) |
| `storage/logs/` | `app.log` from the last run (`app.log.prev` = the run before) |
| `models/voxcpm2/` | The downloaded model |

Back up by copying `storage/` and `exports/`. Delete the folder to remove everything. The exact folders in use are
printed when the app starts and shown in Settings.

## Stopping

Press **Ctrl+C** in the Terminal running `./start.sh`. It stops the server (and, in `--dev`, the Vite server too) and
reports when everything is down. Closing the Terminal window also stops it. To confirm nothing is left:
`lsof -nP -iTCP:8000 -sTCP:LISTEN` should print nothing.

## Hardware requirements

| Hardware | Status |
| --- | --- |
| NVIDIA GPU (CUDA 12+, about 8 GB VRAM for generation) | The official, fastest path. The only option for fine-tuning |
| Apple Silicon (M-series, MPS) | Supported by the runtime; slower and uses more memory. **Unverified until your own test generation passes** |
| CPU only | Works but can be much slower than real time |

Rough planning numbers for the model's memory use are about 6 GB on CPU, 8 GB on CUDA and 10 GB on MPS. These are
estimates, not measurements; an 8 GB Mac may not fit the model, 16 GB or more is a safer start. Details:
[docs/hardware.md](docs/hardware.md). `./start.sh --check` prints what the app detects, but detection is not proof;
only the test generation on the Models page is.

## Verified and not verified

Honesty matters more than a long feature list.

**Verified by automated tests** (see the exact counts in [docs/testing-report.md](docs/testing-report.md); backend and frontend tests, lint, type checks and production build all
pass; see [docs/testing-report.md](docs/testing-report.md)): the web interface, API, job system, exports, security
checks, and the `./start.sh` behaviours listed in the testing report (first run, normal run, `--check`, `--dev`, port
conflicts, already running, missing tools, backend crash, paths with spaces, Ctrl+C and signal shutdown with no
orphan processes). These automated tests use a clearly labelled **fake engine** that produces tones, not speech.

**Not verified yet, because the build environment had no model, no GPU and no Mac:**

* Real VoxCPM2 speech output, **Khmer pronunciation quality**, voice-cloning quality, and **Apple-GPU (MPS)
  acceleration**. The adapter was checked against the real `voxcpm` 2.0.3 package signatures, but no real audio has
  been generated by this project yet. Do the check on your machine: `./start.sh`, **Models → Download → Run a test
  generation**, then generate English, Khmer and mixed text, and listen. `./scripts/verify-real-inference.sh` does a
  command-line version.
* Fine-tuning (LoRA) end to end, Remotion rendering of exported packages, Safari and Firefox.

More in [docs/known-limitations.md](docs/known-limitations.md).

## Troubleshooting

| Problem | What to do |
| --- | --- |
| `./start.sh: Permission denied` | Run `chmod +x start.sh scripts/*.sh` once |
| Python, Node or FFmpeg missing | Let `./start.sh` install them with Homebrew, or run `brew install python@3.12 node ffmpeg` |
| "Port 8000 is in use" | The script shows which program holds it and does not touch it. Quit that program, or set `VCS_PORT=8001` in `.env` |
| The page opens but shows "Cannot reach the backend" | The server stopped. Run `./start.sh` again and read `storage/logs/app.log` |
| Models page says the runtime is not installed | Run `./start.sh --setup` and answer `y` to the AI runtime step |
| Download fails or stops | Press **Resume**; check free disk space; try `HF_ENDPOINT` |
| Model fails to load / very slow | Probably out of memory. Close other apps, or set Settings → Runtime → Device to CPU |

Full list: [docs/troubleshooting.md](docs/troubleshooting.md).

## Narration for video (Tech Video Studio)

Batch Studio → **New project** → *Narration for video*. Paste a script, it becomes scenes and phrases; generate, fix or
retry single phrases, check the timeline, then **Export for Tech Video Studio**. The export is a folder or ZIP with
`timing.json`, the narration audio and matching captions, validated against Tech Video Studio's contract before success is
shown. Timing is exact (no drift); there is no word-level timing. Details: [docs/narration-production.md](docs/narration-production.md)
and [docs/tech-video-studio-export.md](docs/tech-video-studio-export.md). To run Tech Video Studio's own importer on an export:
`./scripts/verify-tvs-import.sh /path/to/tech-video-studio`.
Already generated a classic scene project? Open it and press **Export for Tech Video Studio**: it makes a new narration
project from the audio you already have (nothing is regenerated, the original is untouched). See
[docs/tech-video-studio-export.md](docs/tech-video-studio-export.md).

## Other pages

Dashboard, Voice Profiles, Batch Studio (classic scenes with a Remotion package, or **phrase-level narration for Tech Video Studio**), Audio Editor, History, Fine-tuning
(optional, NVIDIA CUDA only) and Settings are described in the docs below. They are secondary to the core
text-to-speech and cloning flow above.

## Documentation

[Concepts](docs/concepts.md) · [Architecture](docs/architecture.md) · [Install (macOS)](docs/install-macos.md) ·
[Hardware](docs/hardware.md) · [Model setup](docs/model-setup.md) · [Text to Speech guide](docs/tts-guide.md) ·
[Cloning guide](docs/cloning-guide.md) · [Reference recording tips](docs/reference-recording.md) ·
[Fine-tuning](docs/finetuning.md) · [Exports and Remotion](docs/exports-remotion.md) ·
[Narration production](docs/narration-production.md) · [Export for Tech Video Studio](docs/tech-video-studio-export.md) ·
[Shared schema](docs/shared-schema.md) · [API](docs/api.md) ·
[Troubleshooting](docs/troubleshooting.md) · [Known limitations](docs/known-limitations.md) ·
[Testing report](docs/testing-report.md) · [Licenses and responsible use](docs/licenses.md)

For developers: `./scripts/test.sh` runs lint, type checks, all tests and the production build. The scripts in
`scripts/` are the building blocks `./start.sh` reuses; you normally never call them directly.

## Responsible use

Only clone voices you own or have clear permission to use. The VoxCPM2 model card forbids impersonation, fraud and
disinformation and asks that AI-generated audio be labelled as such. The app records your consent per voice profile
and reminds you on every result.
