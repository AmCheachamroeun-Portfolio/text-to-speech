# AGENTS.md: guide for AI coding agents

This is the canonical guide. `CLAUDE.md` and `GEMINI.md` point here. Read it, then `PROGRESS.md` (what is done, what is
not, what to do next) before changing anything.

## What this project is

Voice Cloning Studio: a local app for text-to-speech and voice cloning. React + Vite + strict TypeScript + Tailwind
frontend, FastAPI backend, JSON files and local audio files for storage. One server process serves the UI and runs the
engines. Two **speech engines** behind one interface: `voxcpm2` (local, cloning) and `edge-tts` (Microsoft's online
voices, no model). Batch Studio has two project kinds: classic **scenes**, and **narration** (phrase-level production that
exports packages for Tech Video Studio). See [docs/speech-engines.md](docs/speech-engines.md).

## Hard rules

* No authentication, database, cloud storage, paid API or telemetry. Bind to 127.0.0.1 only. Do not add dependencies
  without a clear need. The only online speech service is Edge TTS, which the user chooses explicitly; send it nothing
  but the text to speak, the voice and rate/pitch/volume.
* Never switch engines automatically, never try to get around proxies, certificate checks or service limits.
* No automatic model or PyTorch downloads. Lite mode (`VCS_MODE=lite`) must never import torch, voxcpm or transformers.
* **Never modify Tech Video Studio** from here. `contracts/tech-video-studio/narration.schema.json` is a byte-identical
  copy: never edit it; replace it only by copying a new TVS version and updating `SOURCE.json`
  ([docs/shared-schema.md](docs/shared-schema.md)).
* **No automatic git commit, push or deployment.** The user does that.
* No destructive cleanup of the user's data (`storage/`, `exports/`, `models/`). Deleting needs explicit confirmation.
* Never fake audio in the app. `FakeEngine` and `FakeEdgeClient` (tests, `tests/ui_harness.py`) are test-only and their
  output is labelled synthetic (`audio.metadata.synthetic = true`). Do not claim real-voice quality from them.
* Honesty: say what was verified and what was not. Real speech is verified only by the user's manual checks
  (`scripts/verify-edge-tts.sh`, `scripts/verify-real-inference.sh`, and listening).
* Narration scripts and audio are the user's content: generate them only when asked, never rewrite an approved script,
  never commit them (`storage/`, `exports/` stay untracked), and never call them approved until the user has listened.
  Follow [docs/narration-guidelines.md](docs/narration-guidelines.md).
* Never put private data (voice profile ids/names, reference recordings, local paths) into exported packages.

## Compatibility rules (do not break)

* Never add fields to `GenerationParams`, and keep VoxCPM2's fingerprint payload byte-identical. Otherwise every existing
  recording turns "outdated". Engine-specific settings live in `engine_settings[engine_id]`.
* Data without an `engine` field is VoxCPM2.
* A Tech Video Studio ZIP has its files at the top level (only `segments/` is a folder). Studio's importer validates a
  wrapping folder but then fails to write the files. The older Remotion export keeps its folder.

## Layout

```
backend/app/
  schemas.py            all pydantic models (Project, Scene, Phrase, NarrationSettings, requests)
  routers/              HTTP: voice.py, projects.py (classic), narration.py (phrase level), training.py, system.py
  services/
    narration.py          NarrationService: structure, hashing/state, generation job, preview, export orchestration
    narration_timeline.py exact integer-sample timeline; ms/SRT/VTT/JSON pieces. THE source of timing truth
    narration_audio.py    clip loading, trim/fade, assembly, loudness gain, write-and-read-back
    audio_enhancement.py  optional local denoising for references and assembled narration
    rnnoise.py           optional native CPU adapter with measured latency compensation
    narration_export.py   writes the package folder from a timeline
    narration_contract.py schema + cross-field rules + package/ZIP/privacy validation (port of TVS validate.ts)
    narration_text.py     script → scenes/phrases, export-id slugs
    generation.py         engine-neutral pipeline (synthesize_script), reused for phrases
    tts_engines/          base.py (interface + registry), voxcpm.py, edge.py, edge_client.py (only edge_tts import),
                          edge_voices.py (cached voice list)
    projects.py jobs.py engine.py ...
routers/engines.py      /api/engines: availability, voices, preview
frontend/src/pages/NarrationWorkspace.tsx, components/NarrationTimeline.tsx, lib/narration.ts
frontend/src/lib/engines.ts, store/engine.ts, components/{EngineSelector,EngineGate,EdgeVoicePanel,VoiceNotes}.tsx
contracts/tech-video-studio/   schema copy + provenance
scripts/                       test.sh, verify-edge-tts.sh, verify-tvs-import.sh, verify-real-inference.sh, ...
```

## Timing invariants (do not break)

1. All timeline arithmetic is on integer **sample counts**. A millisecond value is derived from an *absolute* sample position
   with `ms_at()` (round half up) and never accumulated. Exported audio, `timing.json`, SRT and VTT are built from one
   `Timeline`.
2. Segment times are clip boundaries (measured). Speech start/end is an amplitude estimate and is not exported. Word timing
   does not exist and must never be invented.
3. A phrase is "ready" only if `input_hash` equals the hash of its current inputs (spoken text, **engine name**, and what
   that engine says affects its audio: VoxCPM2 params and reference take; Edge voice, rate, pitch, volume and pauses). Caption, pause and trim are not inputs.
4. Phrase ids are `pNNN`, assigned from `next_phrase_number`, never reused.
5. Clips are written, read back and verified before replacing earlier audio. Audio enhancement preserves the decoded
   sample count and source format. It never overwrites a reference or the generated phrase clips. See
   [docs/audio-enhancement.md](docs/audio-enhancement.md).

## Commands

```bash
./scripts/test.sh                 # ruff, pytest, tsc, eslint, vitest, build
cd backend && .venv/bin/python -m pytest -q
cd backend && .venv/bin/ruff check app tests
cd frontend && npx tsc --noEmit && npm run lint && npm test
TVS_DIR=/path/to/tech-video-studio backend/.venv/bin/python -m pytest backend/tests/test_tvs_importer.py   # real importer
backend/.venv/bin/python backend/tests/ui_harness.py /tmp/data 8011   # app with FAKE engines for browser checks
./scripts/verify-edge-tts.sh      # REAL Edge generation (needs internet)
```

macOS is the primary platform; Windows runs the same scripts in Git Bash (`start.cmd` launches it). There the
environment is `backend/.venv/Scripts/python.exe`: in scripts use `$PY`, `$RUFF` and `$VENV_BIN` from `_common.sh`,
never a hard-coded `.venv/bin`. Windows-only branches are guarded by `IS_WINDOWS`. Keep `*.sh` LF and `contracts/**`
byte-exact (`.gitattributes`). Tests must not assume POSIX shells, symlinks or a minimal child environment.

## Conventions

* Python: type hints everywhere, ruff clean (line length 140), errors are `AppError` subclasses with an actionable `hint`.
* TypeScript: strict, no `any`, ESLint `--max-warnings 0`. Interface style: Apple-inspired, calm, existing components in
  `components/ui.tsx`; Khmer text uses the `khmer` class (Kantumruy Pro).
* Every new behaviour gets a test. Update `PROGRESS.md` and the docs in the same change.
* A new engine implements `SpeechEngine` and is registered; do not duplicate jobs, audio, history, timeline or export code.
* New narration API surface goes in `routers/narration.py` under `/api/narration`; do not change classic endpoints'
  behaviour (they refuse narration projects with a clear message).
