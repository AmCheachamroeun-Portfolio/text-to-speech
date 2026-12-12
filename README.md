# Voice Cloning Studio

A private app that turns text (Khmer, English or both) into speech. It has two speech engines:

* **VoxCPM2** runs on your computer and can clone **your own voice** (or a voice you have permission to use).
* **Microsoft Edge TTS** is an online service with ready-made voices. No model or PyTorch to install. It cannot clone voices.

There is no account, database, paid API or telemetry. Your projects, recordings and audio stay inside this folder.
**The one exception to "everything is local": when you choose Edge TTS, the text to be spoken is sent to Microsoft.**

```
Browser  →  one local server (FastAPI, 127.0.0.1 only)  ┬→  VoxCPM2 model on this computer  ┬→  files in this folder
                                                        └→  Microsoft Edge TTS (internet)   ┘
```

There is **one** program to run. The same server shows the web interface and runs the speech engines, so there is no
separate AI server or database to start.

| You want | Run |
| --- | --- |
| Edge voices only, small install (for example a work laptop) | `./start.sh --lite` |
| Both engines, including voice cloning | `./start.sh --full` |
| Whatever is already installed | `./start.sh` |

Details: [Speech engines and install modes](docs/speech-engines.md).

## Quick start (macOS)

Open Terminal in this folder (the one containing `start.sh`) and run:

```bash
./start.sh --full      # both engines
./start.sh --lite      # or: Microsoft Edge TTS only
```

After the first time, plain `./start.sh` is enough (use `--lite` again, or `VCS_MODE=lite` in `.env`, to stay in Lite).

* **First run:** it checks your tools, creates the Python environment, installs the packages and builds the web
  interface. With `--full` it then **asks before** anything large: PyTorch + VoxCPM (several GB). It also asks before
  installing missing tools with Homebrew. Nothing large is downloaded without your yes. Plain `./start.sh` and `--lite`
  never install PyTorch.
* **Later runs:** it sees everything is installed, does not reinstall anything, starts the server, waits until it
  answers, prints the address and opens your browser at **http://localhost:8000**.
* **Stop:** press **Ctrl+C** in the Terminal window. It shuts the server down completely.

If the app is already running, `./start.sh` does not start a second copy; it just opens the browser. If port 8000 is
used by something else, it tells you what and stops, and never kills another program.

| Command | What it does |
| --- | --- |
| `./start.sh` | Set up if needed, start the app, open the browser |
| `./start.sh --lite` | The same, Edge TTS only: PyTorch and VoxCPM2 are never installed, loaded or downloaded |
| `./start.sh --full` | The same, with both engines (asks before the large installs) |
| `./start.sh --setup` | Install or refresh dependencies only, then exit |
| `./start.sh --check` | Report tools, packages, hardware and model status. Starts nothing |
| `./start.sh --dev` | Developer mode: Vite on http://localhost:5173 with an auto-reloading backend |
| `./start.sh --help` | Usage |
| `--yes`, `--no-open` | Add to any of the above: answer "yes" to install prompts / do not open the browser |

### What you need

* macOS (Apple Silicon or Intel) with **Python 3.10, 3.11 or 3.12**, **Node 18+** and **FFmpeg**.
  If any are missing, `./start.sh` offers to install them with Homebrew (`brew install python@3.12 node ffmpeg`).
* Lite needs only a few hundred MB. For VoxCPM2: free disk space for PyTorch and the model (several GB each; the Models page shows the model size before you
  download). The app refuses to download or generate when free space is below the limit in Settings (default 10 GB).
* Memory: see [Hardware requirements](#hardware-requirements).

## Quick start (Windows)

The same `start.sh` runs on Windows 10/11 inside **Git Bash** (comes with [Git for Windows](https://git-scm.com/download/win)).
Every option above works the same way.

* From **Git Bash**: `./start.sh --full` (or `--lite`, `--check`, ...).
* From **PowerShell** or **Command Prompt**: `.\start.cmd --full`. Double-clicking `start.cmd` in Explorer works too.
  `start.cmd` only finds Git Bash and runs `start.sh` with your options.

What you need: **Python 3.10, 3.11 or 3.12** (it can sit next to a newer Python; the script finds it through the `py`
launcher), **Node 18+** and **FFmpeg**. If any are missing, the script prints the `winget` commands and offers to run them:

```powershell
winget install -e --id Python.Python.3.12
winget install -e --id OpenJS.NodeJS.LTS
winget install -e --id Gyan.FFmpeg
```

Open a new Git Bash window after installing, so it sees the new programs. Windows specifics:

* With an NVIDIA GPU, `--full` installs the CUDA build of PyTorch (the normal Windows build is CPU-only). Set
  `VCS_TORCH_INDEX` to pick another build, for example `https://download.pytorch.org/whl/cu128` for the newest GPUs.
* **Ctrl+C** stops the server completely, but Windows cannot ask a console program to close politely, so the server is
  stopped at once rather than after its 3-second graceful shutdown. A generation still running is lost, but finished
  clips are kept: each clip is written and verified before it replaces older audio.
* WSL (Ubuntu on Windows) works as well, as a Linux machine.

## Download the model

*Only for VoxCPM2. Edge TTS needs no model.* The speech model is **not** downloaded by `./start.sh --setup`. After the app opens:

1. Go to **Models** and press **Download model**. It can be cancelled and resumed; it continues from the bytes already
   on disk.
2. Press **Run a test generation**. Only after this real test succeeds does the app label the model *Tested* and show
   the device and speed it actually used.

When the app is started with the model missing, the terminal says so and offers to start the download for you (it asks
first). If huggingface.co is slow or blocked for you, set `HF_ENDPOINT` in `.env`.

Where it goes: `models/voxcpm2/` inside this folder. Model files are never re-downloaded once complete.

## Generate speech

1. Open **Text to Speech** and pick a **Speech engine**.
2. Type or paste your script: Khmer, English or a mix. The *Mixed sample* button fills in an example.
3. VoxCPM2: choose a voice mode (plain voice, or one of the cloning modes once you have a voice profile).
   Edge TTS: choose a voice (for Khmer, Piseth or Sreymom) and press **Preview voice** if you like.
4. Press **Generate speech**, then play the preview in the page.
5. Download as **WAV** (48 kHz from VoxCPM2; 24 kHz from Edge) or **MP3** (made with FFmpeg), and optionally subtitles.

## Clone your own voice

1. Record 10–30 seconds of clear speech in a quiet room ([tips](docs/reference-recording.md)).
2. Open **Voice Cloning**, record in the page or upload the file, and type **exactly** what you said as the transcript.
3. Tick the consent box (it is your voice, or you have permission), name it and save.
4. In **Text to Speech**, choose *Controllable cloning* (or *High-fidelity cloning* for the closest match), pick your
   profile and generate.

Only clone voices you own or have clear permission to use. Voice recordings are never uploaded anywhere (Edge TTS receives
text only).

## Clean a reference or narration

Open **Voice Profiles → Recordings → Enhance recording** to compare a reference and save an enhanced copy as a separate profile. In a narration project, open **Export → Audio Enhancement** to preview cleanup before applying it. These two stages are independent. See [Local audio enhancement](docs/audio-enhancement.md) for presets, requirements and timing behavior.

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

**Not verified yet, because the build environment had no model, no GPU, no Mac and no route to Microsoft:**

* **Real Edge TTS speech.** The code was tested with a stand-in that returns tones. Run `./scripts/verify-edge-tts.sh`
  and listen.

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
| Python, Node or FFmpeg missing | Let `./start.sh` install them with Homebrew, or run `brew install python@3.12 node ffmpeg` (Windows: the `winget` commands in [Quick start (Windows)](#quick-start-windows)) |
| Windows: "Python 3.10-3.12 not found" although Python is installed | Your Python is newer (3.13+). Install 3.12 next to it: `winget install -e --id Python.Python.3.12`, then open a new Git Bash |
| Windows: `start.cmd` says Git Bash was not found | Install Git for Windows: `winget install -e --id Git.Git` |
| "Port 8000 is in use" | The script shows which program holds it and does not touch it. Quit that program, or set `VCS_PORT=8001` in `.env` |
| The page opens but shows "Cannot reach the backend" | The server stopped. Run `./start.sh` again and read `storage/logs/app.log` |
| Models page says the runtime is not installed | Run `./start.sh --full` and answer `y` to the AI runtime step |
| Edge TTS says it cannot connect or was refused | See [network problems](docs/speech-engines.md#network-problems). Do not work around a workplace block |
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

[Speech engines and install modes](docs/speech-engines.md) · [Concepts](docs/concepts.md) · [Architecture](docs/architecture.md) · [Install (macOS)](docs/install-macos.md) ·
[Hardware](docs/hardware.md) · [Model setup](docs/model-setup.md) · [Text to Speech guide](docs/tts-guide.md) ·
[Cloning guide](docs/cloning-guide.md) · [Reference recording tips](docs/reference-recording.md) ·
[Fine-tuning](docs/finetuning.md) · [Exports and Remotion](docs/exports-remotion.md) ·
[Narration production](docs/narration-production.md) · [Export for Tech Video Studio](docs/tech-video-studio-export.md) ·
[Shared schema](docs/shared-schema.md) · [API](docs/api.md) ·
[Troubleshooting](docs/troubleshooting.md) · [Known limitations](docs/known-limitations.md) ·
[Testing report](docs/testing-report.md) · [Licenses and responsible use](docs/licenses.md)

Real checks you run yourself: `./scripts/verify-edge-tts.sh` (Edge) and `./scripts/verify-real-inference.sh` (VoxCPM2).

For developers: `./scripts/test.sh` runs lint, type checks, all tests and the production build. The scripts in
`scripts/` are the building blocks `./start.sh` reuses; you normally never call them directly.

## Responsible use

Only clone voices you own or have clear permission to use. The VoxCPM2 model card forbids impersonation, fraud and
disinformation and asks that AI-generated audio be labelled as such. The app records your consent per voice profile
and reminds you on every result.
