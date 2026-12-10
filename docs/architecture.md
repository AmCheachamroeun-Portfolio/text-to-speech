# Architecture

```
┌───────────────────────┐     HTTP + SSE      ┌──────────────────────────────┐
│ React web interface   │ ─────────────────▶ │ FastAPI backend (127.0.0.1)   │
│ (Vite build, served   │ ◀───────────────── │  routers → services          │
│ by the backend)       │   job progress      │                              │
└───────────────────────┘                     │  ┌────────────┐ ┌─────────┐ │
                                              │  │ Job system │ │ Engines │─┼─▶ VoxCPM2 (PyTorch, local)
                                              │  └────────────┘ └─────────┘─┼─▶ Microsoft Edge TTS (online)
                                              └──────────────┬───────────────┘
                                                             ▼
                                              JSON files + audio on the local disk
```

* **Frontend** (`frontend/`): React, strict TypeScript, Tailwind, React Router, Zustand (jobs, theme, toasts), TanStack
  Query (server data), WaveSurfer.js (waveforms; peaks are computed by the server so large files stay fast). Fonts
  (Inter, Kantumruy Pro for Khmer) are bundled; no web requests are made for fonts or analytics.
* **Backend** (`backend/app/`): FastAPI + Pydantic. `routers/` hold HTTP only; `services/` hold the logic:
  `text` (normalising, grapheme-safe segmentation), `engine` (the only code that touches VoxCPM2), `tts_engines` (the two
  speech engines), `jobs`, `audio`
  (FFmpeg/FFprobe/SoundFile), `profiles`, `projects`, `timing`, `subtitles`, `exports`, `datasets`, `training`,
  `model_manager`, `hardware`, `pronunciation`.
* **Storage**: JSON files with atomic writes (write to a temporary file, then rename) and file locks. No database.
* **Engine boundary**: `services/engine.py` defines the `Engine` protocol around `voxcpm`; tests swap in a labelled fake.
  The app itself never imports the fake.

## Speech engines

`services/tts_engines/base.py` defines `SpeechEngine`: id and capabilities, availability, settings parsing, voice
selection, a `Speaker` that returns audio clips (with the original compressed bytes when the service sends them), and the
"signature" that decides when audio is outdated. `voxcpm.py` wraps the existing model code; `edge.py` uses
`edge_client.py`, the only module that imports `edge_tts`. Everything after "here is a clip of audio" is shared: trimming,
timeline, captions, history, editor and export. Heavy libraries are imported only when VoxCPM2 is actually used, so a
Lite install runs without them.

## Jobs

Every long operation (generation, batch, model download, test, export) is a job with the statuses
`queued → preparing → loading_model → generating → processing_audio → completed`, or `failed`, `cancelled`,
`interrupted`. There are two lanes: one worker for heavy model work (so the GPU/RAM is never oversubscribed) and one for
lighter I/O. Jobs are saved to disk; if the app is closed mid-job, that job shows as *interrupted* on next start and can
be retried. Cancel is cooperative and takes effect between text segments. Progress reaches the browser over
Server-Sent Events (`/api/jobs/stream`).

## Text and timing

Text is split into segments at sentence ends (including the Khmer `។` and `៕`), protecting things like `Next.js`, `3.14`
and abbreviations, and never cutting inside a Khmer syllable cluster or an emoji/joiner sequence. Each segment is
synthesised separately; the real length of each result gives *measured* timing. Frames for Remotion use exact integer
arithmetic (half-up rounding from samples), so scene boundaries never drift.

Accuracy labels used everywhere: `measured-segment`, `measured-scene`, `estimated`, `manual`. There is no word-level
label because the model does not provide word timings.

## Security model (local single-user)

* Binds to `127.0.0.1`; the Host header must be `localhost` or `127.0.0.1` (blocks DNS-rebinding).
* CORS allows only the app's own localhost origins; state-changing requests from any other web page get `403`.
* IDs match `^[a-z0-9][a-z0-9_-]{5,63}$`; every file path is resolved inside its data folder (`safe_join`).
* Uploads: extension allow-list, 200 MB cap, and FFprobe must confirm real audio (a renamed `.exe` is rejected).
* Destructive actions require an explicit `confirm=true`; exports never overwrite.
* Telemetry environment variables are switched off for all dependencies, and FastAPI's built-in OpenTelemetry hooks are
  disabled (newer FastAPI versions install `opentelemetry-api`; no exporter is installed).
* The only outbound requests are model downloads (when you press the button) and Edge TTS (when you choose that engine).
* No authentication, because only this computer can reach the server. Do not expose the port to a network.
