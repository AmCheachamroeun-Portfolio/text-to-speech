# PROGRESS — Production Narration 001: CSR vs SSR (2026-12-10)

Status: **approved by the user and exported.** Package: `exports/csr-vs-ssr.zip`. Video production not started. Nothing is
committed or pushed.

| Item | Result |
| --- | --- |
| Project | `Client-Side Rendering vs Server-Side Rendering` (`proj-7d3d300a1270`), export id `csr-vs-ssr` |
| Voice | VoxCPM2, personal voice profile, high-fidelity cloning, no pronunciation changes |
| Narration | 217.78 s, 25 blocks, 25 captions, 6 scene ids, 24 pauses, 48 kHz 24-bit mono |
| Level | -16.8 LUFS, true peak -0.9 dBFS (target -16, limiter at -1 dBFS, 6 dB at most) |
| Package | `timing.json`, `captions.srt`, `captions.vtt`, `script.txt`, `narration.wav` (top level, schema 1.0.0) |
| ZIP SHA-256 | `c0c03f6bf37e70b3df040eb3e71d3364752475f6d19402f753e9931fb5158aec` |
| Audio SHA-256 | `1474ee700e9485a9a8e88b017ef945d2356b5d756c6f6447424af9833b3efee6` (same bytes as the approved preview) |

Verified: schema; declared and measured duration; checksum; segment times against sample positions; SRT/VTT against
`timing.json`; script coverage; NFC; no private data or macOS metadata; the 25 approved clips unchanged. Tech Video Studio's
own importer (commit `aeeffa7`, run in a scratch copy on Linux) passed a dry run and a real import and rejected a tampered
copy; its 94 narration tests passed. Tech Video Studio was not modified.

Code added for this production (uncommitted): opt-in `single_take_phrases` and `peak_limiter`; 210 backend tests pass
(12 opt-in skipped), 55 frontend tests, lint and types clean.

- [ ] Import into Tech Video Studio when video production starts. It is a cloned voice, so use the git-ignored folder:
  `npm run narration:import -- <path>/exports/csr-vs-ssr.zip --out public/private`

Known limits: one caption per block (no timing inside a block, no word timing); the reference recording's faint background
noise is audible at the higher level and drops out in the inserted pauses (the user approved the result).

Guidelines: [docs/narration-guidelines.md](docs/narration-guidelines.md).

---

# Earlier: Phase 6.1: two speech engines and a lightweight (Lite) installation

Canonical rules for agents are in [AGENTS.md](AGENTS.md). Last updated 2026-12-10. Nothing is committed or pushed.

## Plan
1. Put an engine interface in front of speech generation (`backend/app/services/tts_engines/`). Jobs, audio, timeline,
   captions, history and export stay shared; only "turn this text into audio" differs per engine.
2. Add Microsoft Edge TTS (online, `edge-tts`) next to VoxCPM2 (local).
3. Screens: engine selector; each engine shows only its own controls (hidden, not disabled).
4. `./start.sh --lite` / `--full` / default.
5. Tests, docs, Lite verification without PyTorch, Tech Video Studio import check.

## Compatibility rules (do not break)
- A project or generation without an `engine` field is VoxCPM2.
- Never add fields to `GenerationParams` and never change the VoxCPM2 fingerprint payload: doing so would mark every
  existing recording "outdated". Edge settings live in `engine_settings`.
- Switching engine or voice never deletes or regenerates audio.

## Status
- [x] Engine interface, VoxCPM2 and Edge engines, `/api/engines` routes, per-engine settings, voice-mixing warning
- [x] Screens: selector on Text to Speech and Batch Studio, only the chosen engine's controls shown
- [x] `./start.sh --lite` / `--full` / default
- [x] Tests: 206 backend pass + 12 opt-in Tech Video Studio tests pass; 55 frontend pass; lint, types, build clean
- [x] Lite install and workflow without PyTorch (Linux, Edge stand-in)
- [x] Real Tech Video Studio import and video-length calculation (stand-in audio; no MP4 rendered)
- [x] Documentation (`docs/speech-engines.md` is the main page), `scripts/verify-edge-tts.sh`
- [ ] Real Edge generation and listening (needs the user's network)
- [ ] Real VoxCPM2 inference and the real `tech-studio-demo-v3` after this change (needs the user's Mac)

## Two older bugs found and fixed along the way
- Subtitle downloads failed with a server error for Khmer titles or project names (HTTP headers are Latin-1).
- A Tech Video Studio ZIP had a wrapping folder. Studio's `--dry-run` accepts that, but a real import fails while writing.
  ZIPs now have the files at the top; the import checks do a real import into a temporary folder. ZIPs exported earlier
  need to be exported again (or unzipped and imported as a folder).

## Unverified
- Real Edge generation: the speech service is blocked from the development sandbox.
- Real VoxCPM2 inference after this change.
- Anything on macOS itself (checks ran on Linux).

## Next steps (user)
1. `./start.sh --full` on the personal computer, or `./start.sh --lite` on the work laptop.
2. `./scripts/verify-edge-tts.sh`, then listen to the files.
3. Open `tech-studio-demo-v3`: everything should still show as ready.
4. Review the changes and commit when happy.

---

# Earlier: Phase 6 — narration production and Tech Video Studio integration

## Done and verified (automated)
- Exact copy of the Tech Video Studio narration schema 1.0.0 with provenance: `contracts/tech-video-studio/` (source commit `5b412f6b`, SHA-256 `87c9aeb4...`).
- Batch Studio upgraded: narration projects with scenes and phrases (add, edit, duplicate, delete, reorder), separate caption text, pauses, language km / en / mixed, script paste and splitting, save and reopen with autosave.
- Stable phrase ids (`p001`, never reused); staleness from an input hash.
- Segmented generation on the existing VoxCPM2 engine and job queue: all / selected / one phrase, cache, failure recovery, cancel, no parallel generation.
- Pronunciation workflow with three text representations (display, spoken, caption); no invented model controls.
- Sample-exact timeline from real audio; no word timing; zero drift at 30/60/120/180 s.
- Assembly: WAV default, MP3 optional, optional loudness normalisation, read-back verification.
- Timeline UI with a real waveform.
- Export for Tech Video Studio (folder and ZIP), `timing.json` plus SRT / VTT from one timeline, validation shown in the UI, failed exports deleted.
- Tests: 166 backend + 36 frontend pass; real Tech Video Studio importer accepts exports (opt-in test and `scripts/verify-tvs-import.sh`).
- Docs: `docs/narration-production.md`, `docs/tech-video-studio-export.md`, `docs/shared-schema.md`, `docs/testing-report.md`, `docs/known-limitations.md`, `docs/api.md`, README.
- Agent files: AGENTS.md, CLAUDE.md, GEMINI.md, this file.

## Follow-up fix (2026-12-10): the legacy export was the only one shown for `tech-studio-demo-v3`
- **Root cause:** the new exporter and its UI were present and connected, and the app on the Mac was running the new build.
  But `tech-studio-demo-v3` had been saved as a *classic scene project* (`kind: "scenes"` in its `project.json`), and the
  phrase-level workspace with "Export for Tech Video Studio" opens only for *narration* projects. Nothing could turn a
  classic project into a narration project, so a project that already had real audio could only reach the Remotion package.
- **Fix:** `POST /api/narration/projects/{id}/convert` builds a NEW narration project from a classic project's existing scene
  audio (one scene = one phrase; copied and read back; no generation; original untouched; failed conversion leaves nothing).
  Batch Studio shows **Export for Tech Video Studio** on every classic project (header and Export tab) with a plain
  explanation, then opens the new project's Export tab. The Remotion exporter is unchanged.
- **Verified:** backend tests (3 new), frontend tests (2 new), opt-in real-importer test (1 new), and an end-to-end run
  of a copy of the real project in a browser with an engine that refuses to synthesize: 5/5 ready, folder + ZIP valid,
  22499 ms (= existing narration), real Tech Video Studio importer accepted both, classic project byte-identical.
- Tip: after updating files, restart `./start.sh` (it rebuilds the web interface automatically) and hard-refresh the browser.

## Partial
- Real-browser check was run with the fake engine only, on one browser.

## Unverified (needs your Mac)
- Real VoxCPM2 speech quality for Khmer and English narration (no model access or GPU in the sandbox).
- Real-voice export acceptance by Tech Video Studio. Checklist: `docs/testing-report.md`.
- Real-model generation speed for long scripts.

## Not done on purpose
- The CSR vs SSR narration was not generated.
- Tech Video Studio was not modified.
- No git commit, push or deployment.

## Next steps
1. Run the manual checklist with your voice profile.
2. Import the exported package into Tech Video Studio with the command in `docs/tech-video-studio-export.md`.
3. Review the changes and commit when you are happy.
