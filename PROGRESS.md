# PROGRESS — Phase 6: narration production and Tech Video Studio integration

Canonical rules for agents are in [AGENTS.md](AGENTS.md). Last updated 2026-12-10 (follow-up fix below). Nothing is committed or pushed.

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
