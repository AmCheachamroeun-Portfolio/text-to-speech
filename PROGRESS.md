# PROGRESS — Phase 6: narration production and Tech Video Studio integration

Canonical rules for agents are in [AGENTS.md](AGENTS.md). Last updated 2026-12-10. Nothing is committed or pushed.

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
- Tests: 163 backend + 34 frontend pass; real Tech Video Studio importer accepts exports (opt-in test and `scripts/verify-tvs-import.sh`).
- Docs: `docs/narration-production.md`, `docs/tech-video-studio-export.md`, `docs/shared-schema.md`, `docs/testing-report.md`, `docs/known-limitations.md`, `docs/api.md`, README.
- Agent files: AGENTS.md, CLAUDE.md, GEMINI.md, this file.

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
