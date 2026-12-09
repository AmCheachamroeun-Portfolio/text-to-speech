# Voice Cloning Studio

A private, local app for turning text (Khmer, English or both) into natural speech and for cloning **your own voice**
(or a voice you have permission to use) with the open **VoxCPM2** speech model.

Everything runs on this computer. There is no account, no cloud, no database, no paid service and no telemetry.
Your recordings and generated audio never leave the folder.

```
React web interface  →  FastAPI backend (localhost only)  →  VoxCPM2  →  files on your disk
```

## What you can do

| Page | What it is for |
| --- | --- |
| Dashboard | Is the model ready, what hardware is used, recent work |
| Text to Speech | Type a script, choose a voice mode, generate, download WAV/MP3 and subtitles |
| Voice Cloning | Record or upload a short reference and save it as a voice profile (consent required) |
| Voice Profiles | Manage references, transcripts, consent, import/export |
| Batch Studio | Many scenes, one narration, timeline, subtitles, Remotion package |
| Audio Editor | Trim, join, fade, normalise a recording without touching the original |
| History | Search everything you generated, re-download, regenerate |
| Models | Download VoxCPM2, load it, **prove it works with a real test**, hardware honesty |
| Fine-tuning | Optional LoRA training from a dataset (NVIDIA CUDA only) |
| Settings | Defaults, folders, pronunciation dictionary, maintenance |

## Quick start (macOS)

```bash
cd "/Users/amcheachamroeun/Documents/Programming Language/claude-project/Text to Speech/voice-cloning-studio"

./scripts/setup.sh               # Python environment, packages, web interface (a few minutes)
./scripts/install-ai-runtime.sh  # PyTorch + VoxCPM runtime (large download)
./scripts/start.sh               # then open http://localhost:8000
```

Then, in the browser:

1. Open **Models** → **Download model** (several GB; it can resume if interrupted).
2. Press **Run a test generation**. Only after this succeeds does the app say the model is "Tested" and show the device and speed it really used.
3. Open **Text to Speech**, press the *Mixed sample*, then **Generate speech**.

You need: macOS with Python 3.10–3.12, Node 18+, FFmpeg (`brew install python@3.12 node ffmpeg`).
Read [docs/install-macos.md](docs/install-macos.md) for details and [docs/hardware.md](docs/hardware.md) for what to expect from your Mac.

## Your first cloned voice

1. Record 10–30 seconds of clear speech in a quiet room (see [docs/reference-recording.md](docs/reference-recording.md)).
2. Open **Voice Cloning**, record in the page or upload the file, and type **exactly** what you said as the transcript.
3. Tick the consent box (it is your voice, or you have permission), give it a name and save.
4. Open **Text to Speech**, choose *Controllable cloning* (or *High-fidelity cloning* for the closest match), pick your profile and generate.

## Honest status

* The backend, web interface, job system, timing maths, exports and security are covered by automated tests
  (see [docs/testing-report.md](docs/testing-report.md)). Those tests use a **clearly labelled fake engine** that makes
  tones, not speech.
* **Real speech quality, Khmer pronunciation quality and Apple-GPU (MPS) acceleration were not verified in the
  environment where this app was built**, because it has no model and no GPU. Nothing in the app claims otherwise: a
  device only counts as working after the app's own real test generation succeeds on your computer.
  Run `./scripts/verify-real-inference.sh` and follow the checklist in the testing report.
* Fine-tuning has never been run end to end here. See [docs/known-limitations.md](docs/known-limitations.md).

## Commands

| Command | Purpose |
| --- | --- |
| `./scripts/setup.sh` | One-time setup |
| `./scripts/install-ai-runtime.sh` | Install PyTorch + VoxCPM |
| `./scripts/start.sh` | Run the app on http://localhost:8000 |
| `./scripts/dev.sh` | Development mode with auto-reload (http://localhost:5173) |
| `./scripts/test.sh` | Lint, types, all tests, production build |
| `./scripts/verify-hardware.sh` | Print what the app detects |
| `./scripts/verify-real-inference.sh` | Real model test (needs the model) |
| `./scripts/fetch-training-scripts.sh` | Optional: official training script for fine-tuning |
| `./scripts/clean-temp.sh` | Delete temporary files older than 1 hour |

## Documentation

[Concepts: TTS vs cloning vs fine-tuning](docs/concepts.md) · [Architecture](docs/architecture.md) ·
[Install (macOS)](docs/install-macos.md) · [Hardware](docs/hardware.md) · [Model setup](docs/model-setup.md) ·
[Text to Speech guide](docs/tts-guide.md) · [Cloning guide](docs/cloning-guide.md) ·
[Reference recording tips](docs/reference-recording.md) · [Datasets and fine-tuning](docs/finetuning.md) ·
[Exports and Remotion](docs/exports-remotion.md) · [API](docs/api.md) · [Troubleshooting](docs/troubleshooting.md) ·
[Known limitations](docs/known-limitations.md) · [Testing report](docs/testing-report.md) · [Licenses and responsible use](docs/licenses.md)

## Responsible use

Only clone voices you own or have clear permission to use. The VoxCPM2 model card forbids impersonation, fraud and
disinformation and asks that AI-generated audio be labelled as such. The app records your consent per voice profile
and reminds you on every result.
