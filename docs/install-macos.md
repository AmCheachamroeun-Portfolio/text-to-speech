# Installing on macOS

## 1. Prerequisites

```bash
brew install python@3.12 node ffmpeg
```

* Python **3.10, 3.11 or 3.12** (the official VoxCPM runtime does not support newer versions).
* Node **18 or newer**.
* FFmpeg and FFprobe on the PATH.
* Plenty of free disk space: the model and PyTorch are multi-gigabyte downloads (the Models page shows the exact model size
  before you start), plus room for audio. The app refuses to download or generate when free space falls below the
  limit in Settings → Runtime (default 10 GB).

## 2. Choose what to install

* **Lite** (`./start.sh --lite`): Microsoft Edge TTS only. No PyTorch, no model, a few hundred MB.
* **Full** (`./start.sh --full`): also VoxCPM2 with voice cloning. Several GB.

See [speech-engines.md](speech-engines.md). The steps below describe a full install; in Lite, skip the runtime and model.

## 3. Set up

Open Terminal in the project folder (the one containing `start.sh`; works with spaces in the path) and run:

```bash
./start.sh --full
```

On the first run it calls the existing scripts for you, asking before anything large:

* `scripts/setup.sh` creates `backend/.venv`, installs the backend and frontend packages, builds the web interface and
  creates a `.env` from `.env.example`. It does **not** download the speech model.
* `scripts/install-ai-runtime.sh` installs PyTorch and the pinned `voxcpm` package, then prints which accelerators
  PyTorch can see. "Can see" is not "works": see [hardware.md](hardware.md).

Use `./start.sh --setup` to install without starting, and `./start.sh --check` to see what is installed. Later runs do
not reinstall anything (a package list that changed is detected and refreshed).

## 4. First run

Open http://localhost:8000 → **Models** → **Download model** → **Run a test generation**.

## Where your data lives

Everything is plain files inside the project folder (change it in Settings → Folders or with `VCS_STORAGE`):

```
storage/voice-profiles/   one folder per voice: reference audio, transcript, consent
storage/generated/        single generations
storage/projects/         batch projects and their narration
storage/datasets/         fine-tuning datasets
storage/editor/           Audio Editor items (originals are never changed)
storage/temporary/        scratch files (old ones are removed automatically)
exports/                  export packages (never overwritten; a numbered copy is made instead)
models/voxcpm2/           the downloaded model; models/checkpoints/ for fine-tuned add-ons
```

Back up by copying `storage/` and `exports/`. Delete the project folder to remove everything.

## Starting and stopping

`./start.sh` runs in the foreground; **Ctrl+C** stops it and everything it started. The server listens on `127.0.0.1` only, so other
computers on your network cannot reach it. To use another port, set `VCS_PORT` in `.env`.

## Uninstall

Delete the project folder. Nothing is installed outside it except what Homebrew put there.
