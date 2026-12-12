# Windows support for start.sh (2026-12-12)

`./start.sh` and `scripts/*.sh` now run on Windows 10/11 in Git Bash as well as on macOS. `start.cmd` launches them
from PowerShell, cmd or Explorer. Every Windows branch is guarded by `IS_WINDOWS` in `scripts/_common.sh`; the macOS
paths are unchanged.

- `_common.sh`: venv paths via `$VENV_BIN`/`$PY`/`$RUFF` (`.venv/Scripts/*.exe` on Windows). `find_python` skips the
  Microsoft Store placeholder and falls back to the `py` launcher (3.12 → 3.10). `install_hint` gives winget or brew
  commands. On Windows, `kill_tree` follows Git Bash's parent links and force-ends each Windows process tree (the venv
  `python.exe` is a launcher with the real interpreter as its child). `load_env` strips CR, because a CRLF `.env` had
  turned the port into `8000\r` and broken the readiness and "already running" checks. `PYTHONUTF8=1` on Windows.
- `start.sh`: `port_owner` uses netstat/tasklist, the browser opens via `cmd start`, and missing tools offer winget.
- `install-ai-runtime.sh`: with an NVIDIA driver on Windows it installs the CUDA build of PyTorch first (default
  `whl/cu126`, override with `VCS_TORCH_INDEX`). **Not run yet.** The `--full` install has not been tried on Windows.
- `.gitattributes`: `*.sh` stays LF. `contracts/**` is `-text`, because autocrlf had rewritten the TVS schema to CRLF
  on Windows checkouts and changed its exported SHA-256. The schema was restored from git, not edited.
- Tests: the fake-ffmpeg test uses a `.bat` on Windows, the symlink test skips when symlinks are not allowed, and the
  Lite subprocess test passes `SYSTEMROOT`.
- Verified on Windows 11 with Git Bash, Python 3.12.10 and Node 20.19: `--setup`, `--check`, Lite start, the
  "already running" and busy-port messages, and stop via TERM (port released, no server process left). ruff clean.
  pytest: 228 passed, 20 skipped. tsc, eslint and build pass.
- **Not verified:** vitest cannot start on Node 20. jsdom 31 needs Node ≥ 22, so install Node 22+/24 LTS to run it
  (this is not Windows-specific; the scripts still accept Node 18). Also unverified: a real Ctrl+C in a Git Bash
  window, double-clicking `start.cmd`, `--dev` on Windows, `--full` and VoxCPM2 on CUDA, and macOS after this change.

---

# Episode 04 — Database Indexing narration preparation (2026-12-12)

[Database Indexing Explained](http://localhost:8000/batch/database-indexing) is saved in Batch Studio as
`database-indexing`. The approved Khmer and English script is preserved across 32 pending blocks. Related paragraphs
share a take where appropriate, with 180–370 ms overrides within scenes and the saved 600 ms scene pause.

| Scene ID | Blocks |
| --- | --- |
| `hook` | `p001`–`p002` |
| `the-problem` | `p003`–`p007` |
| `what-is-indexing` | `p008`–`p012` |
| `how-indexing-works` | `p013`–`p020` |
| `indexing-tradeoffs` | `p021`–`p025` |
| `when-to-use` | `p026`–`p029` |
| `key-takeaway` | `p030`–`p032` |

- Matched the saved Redis V2 and SQL vs NoSQL configuration. VoxCPM2 Controllable cloning uses the Am Cheachamroeun
  profile and pinned `Am Cheachamroeun Voice.m4a` take on CPU. CFG is 2.0, inference steps are 10, seed is 16429,
  and playback is 1.00× with the saved conversational cue. One-take generation, −20 LUFS and gentle limiting are
  enabled. Reference denoising, narration enhancement and Voice EQ are off.
- Verified the reference checksum and checked the actual adapter call up to the model boundary. It supplies the
  isolated reference and the style cue without continuation audio or a transcript. The check stopped before inference.
- The existing dictionary covers SQL. Phrase hints cover MySQL, PostgreSQL, B-Tree, ID, EXPLAIN, 1 and 500. The
  pronunciation preview confirms these changes affect spoken input only, with script and caption spelling preserved.
- Verified the live Batch Studio route, saved voice and export settings, and 0 of 32 phrases ready. The existing
  server stayed running. SQL vs NoSQL completed all 33 blocks with zero failures, and the live dashboard showed no
  active jobs at the time of verification.
- Estimated duration is roughly 5:40–6:05 based on the rendered Redis V2 and SQL vs NoSQL speaking rates plus the
  planned pauses. This is above the five-minute goal. The actual duration will be measured from the generated audio.
- The export preflight confirmed valid project and scene IDs. Pending audio is the only export blocker.
  `database-indexing.zip` is configured for 24-bit WAV, with timing JSON, SRT and VTT captions, and script text.
  The project is ready for manual generation. Audio, timestamps and the ZIP have yet to be created.

---

# Episode 03 — SQL vs NoSQL narration preparation (2026-12-12)

The `sql-vs-nosql` project is saved for manual generation in [Batch Studio](http://localhost:8000/batch/sql-vs-nosql).
The complete approved Khmer and English script is assigned to 33 pending one-take blocks. Adjacent paragraphs were
grouped where they share a thought, with shorter pauses within scenes and the Redis V2 600 ms scene pause.

| Scene ID | Blocks |
| --- | --- |
| `hook` | `p001`–`p003` |
| `what-is-database` | `p004`–`p006` |
| `what-is-sql` | `p007`–`p011` |
| `what-is-nosql` | `p012`–`p015` |
| `practical-example` | `p016`–`p020` |
| `comparison` | `p021`–`p025` |
| `when-to-use` | `p026`–`p030` |
| `key-takeaway` | `p031`–`p033` |

- Matched the saved Redis V2 audition and production generation settings. VoxCPM2 Controllable cloning uses the
  Am Cheachamroeun profile and pinned `Am Cheachamroeun Voice.m4a` take on CPU, with CFG 2.0, 10 steps,
  seed 16429, the approved conversational cue and 1.00× playback. The mix targets −20 LUFS with the gentle
  limiter and 24-bit WAV. Reference denoising, narration enhancement and Voice EQ are off.
- SQL and CPU use the existing shared dictionary. NoSQL, MySQL, PostgreSQL, MongoDB, JSON, RAM and ID use
  phrase-specific pronunciation hints. The saved script and caption spelling are preserved.
- Verified the saved project, pronunciation preview, Batch Studio route and export preflight through the Full-mode
  application in process. The Batch Studio generation path passed the reference and style cue through to the
  model boundary using isolated reference conditioning. The check stopped before inference. The 34 Redis
  source checksums passed. All 33 blocks await audio, and the configured export filename is `sql-vs-nosql.zip`.
- Live Full-mode startup reached application startup but the execution sandbox denied binding to `127.0.0.1:8000`.
  To review in the browser, run `./start.sh --full` from the project folder in Terminal and open the Batch Studio link.

---

# Redis V2 full narration (2026-12-12)

Status: **approved and exported to `exports/redis-explained-v2.zip`.** The user authorized the final
export after the listening checkpoint. Batch job `job-355d35c5fdc5` regenerated all 25 phrases in the isolated
`storage/production/redis-explained/v2-work/` project in 19m 54s with one model load and no failures.
The three reviewed audition phrases matched the regenerated WAVs byte for byte.

- The WAV and the recalculated 25-cue SRT and VTT are in `storage/production/redis-explained/v2-preview/`.
  Verified 246.161 s, 11,815,715 samples, 48 kHz 24-bit PCM mono, −21.88 LUFS integrated, −1.47 dBTP and
  no clipped samples. The approved limiter applied at most 1.496 dB of peak reduction.
- The WAV SHA-256 is `8aa52af3d200e889c7677d4fa3727c4c71fd5f26e5618dc6c55352aa9793eac0`.
- Screened all 25 takes for the earlier lead-in pattern. No match was found. Approximate speech recognition
  flagged wording to check by ear, listed with times in `Listening-Guide.md`.
- The canonical ZIP contains five top-level files. Its WAV and captions match the reviewed files byte for
  byte, and the script matches the original Redis project. Tech Video Studio's importer verified the
  checksum and measured 246,161 ms during a scratch import. All 34 original production input checksums passed.
- ZIP SHA-256 is `cf3c63c0d504618f5b31511bf731a73ccb9d9f3262db1b04bf859b4f9d38c90e`.

---

# Redis voice quality audition (2026-12-12)

Status: **Phase 1 approved by the user.** Samples and settings are in
`storage/production/redis-explained/voice-quality-review/`. After the restart, the user's Batch Studio job
`job-712171a8e2ac` recorded isolated reference conditioning and wrote the same p001 WAV as the previous
corrected test. The user confirmed that the repeated reference sentence is gone and noticed a delivery change.

- The user's p001 estimates at 117 Hz median pitch and −30.5 LUFS before mix. The reference and approved
  CSR opening are 124 Hz and 123 Hz respectively. Loudness-matched comparisons are included.
- Generated p001, p010 and p013 in a separate copy with the exact personal reference and a shared
  conversational style cue through Controllable cloning. The run used isolated reference conditioning,
  CFG 2.0, 10 steps, seed 16429, CPU, one take per block and approved audio processing.
- Candidate p001 takes 12.31 s and estimates at 121 Hz median pitch. The three-block mix is 38.38 s at
  −21.61 LUFS and −1.50 dBTP with no clipped samples. No known lead-in signature was detected.
  Check “Time to Live” by ear, since the offline recognizer wrote “Time to Leave”.
- All 34 production inputs passed checksum verification. The user approved these samples for full regeneration.

---

# Redis p001 live restart verification (2026-12-12)

- The user's p001 regeneration ran in the pre-fix server process on port 8000. Job `job-846f4857bfe1` completed
  in 91.33 s and wrote a new modification time. The resulting WAV SHA-256 still exactly matches the earlier
  leaking take. The request to play it used the new generation timestamp, and the server returned HTTP 206.
- That job lacks the corrected adapter's isolated-reference log and voice metadata. The saved `clone_hifi` ID
  is supported by the corrected backend and cannot enable continuation there. The frontend uses the same origin
  for both requests. Reloading the frontend can load rebuilt assets while the existing backend keeps its
  imported Python modules until restart.
- Preserved the earlier p001 and captured the prior request and playback evidence under
  `storage/production/redis-explained/reference-leakage-review/ui-p001/`. The user then restarted the server and
  successfully regenerated p001 in Batch Studio.

---

# VoxCPM2 reference speech leakage (2026-12-12)

Status: corrected inference path verified. Redis listening approval pending. The four trial generations are in
`storage/production/redis-explained/reference-leakage-review/`. The production Redis project, original takes,
voice profile and existing Redis and CSR vs SSR ZIPs were preserved.

- The previous `clone_hifi` path supplied the same reference as both timbre conditioning and an audio continuation
  prompt, with the saved transcript. A legacy p001 replay reproduces the repeated reference sentence in the raw
  model waveform before Studio processing. An aligned voiced window correlates 1.000 with the original Redis
  p001 and 0.974–0.977 with p005 and p010. It correlates at most 0.327 in the source recording. The saved
  transcript contains the repeated sentence. Offline recognition suggests the actual recording ends at the
  preceding Error Handling thought, an apparent transcript mismatch to confirm by listening.
- Both clone modes now use VoxCPM2's isolated timbre reference input. The existing `clone_hifi` ID opens as
  **Reference cloning**. The backend omits continuation inputs, records `isolated_reference` in voice diagnostics
  and preserves saved fingerprint serialization. Existing takes remain playable. Restart an already running
  server before any further generation.
- The isolated CPU test used the normal Batch Studio jobs for p001, p005 and p010 and a separate TTS job. Raw
  model audio and the processed takes are saved. No recurring prefix match was found in the four new waveforms.
  Approximate recognition covered the intended content. The listening guide identifies what to check by ear.
- CSR vs SSR V2's untrimmed takes share the Redis lead-in. Verified all 25 saved 4,400 ms cuts against their
  locations in the approved mix. The ZIP's WAV matches the approved preview byte for byte. The known lead-in
  gives no reason to regenerate the approved V2 package.
- Automated checks passed: 229 backend tests, 19 skipped by the standard run, 57 frontend tests, lint, type
  checking and build. All 13 opt-in tests also passed against Tech Video Studio's actual importer using a
  scratch working directory.

---

# Video 02 — Redis narration preparation

Status: ready for manual generation in [Batch Studio](http://localhost:8000/batch/redis-explained).
**Why Do We Need Redis?** is a mixed Khmer and English narration for The Why Behind Tech. The project and
Tech Video Studio export ID are both `redis-explained`. The flexible estimate is 3–4 minutes.

| Scene | Scene ID | Blocks |
| --- | --- | --- |
| Hook | `hook` | `p001`–`p002` |
| The Problem | `the-problem` | `p003`–`p006` |
| What is Redis? | `what-is-redis` | `p007`–`p008` |
| How Redis Works | `how-redis-works` | `p009`–`p014` |
| Where Do We Use Redis? | `where-we-use-redis` | `p015`–`p018` |
| Can Redis Replace a Database? | `can-redis-replace-a-database` | `p019`–`p022` |
| Key Takeaway | `key-takeaway` | `p023`–`p025` |

- Reused the approved CSR vs SSR v2 inference and audio settings with the pinned personal reference.
  The app-wide Runtime device was set to CPU. VoxCPM2 is available in the running app.
- Preserved the approved wording and caption text. The shared dictionary spells OTP and TTL letter by letter.
  Redis phrase hints send `ram`, មួយពាន់, ប្រាំ and ដប់ to the engine. Pronunciation still needs a listening check.
- Confirmed one take per block, 1.00× playback, −20 LUFS with gentle voice limits, 24-bit WAV, and noise reduction
  and Voice EQ off. Each block starts with zero manual trim. Inspect and measure any repeated lead-in on the
  new takes, then apply the cut to that block in Script and listen for the first word.
- All 25 blocks are pending. The UI shows the enabled Generate button and the pronunciation preview. Once the
  user reviews the complete Timeline preview, Export → ZIP only produces `redis-explained.zip` with the five
  canonical package files. No audio or ZIP was created during preparation.

---

# CSR vs SSR v2 production

Status: the user approved the full preview and the final ZIP is in `exports/csr-vs-ssr-v2.zip`. Tech Video Studio's
actual importer extracted and verified all five files into scratch. The isolated project, raw takes and quality
screens remain in `storage/production/csr-vs-ssr/v2-work/`.

- Preview: `storage/production/csr-vs-ssr/full-narration-v2-preview.wav`. 211.021 seconds, 10,128,988 frames,
  48 kHz, 24-bit mono, −20.53 LUFS integrated, −1.45 dBTP, no clipped samples. Applied 9.48 dB of gain and up to
  1.50 dB of sample-peak limiting. No denoising, EQ or tempo changes.
- The offline acoustic and transcript checks identified a 4.4-second recurring lead-in in all 25 raw takes. Each
  was trimmed at a measured quiet boundary. The loudest 30 ms window at a cut peaked at −62.01 dBFS. The raw takes
  remain intact. The approved export retains all six scene IDs,
  all 25 segment IDs, the approved text and the original pause settings.
- Generation took 39 minutes 2 seconds of measured inference. The runner resumed at block 14 after an interruption,
  for 40 minutes 31 seconds of elapsed generation. No completed block was replaced.
- `v2-listening-notes.md` records the timestamps and screening notes. The user's listening approval covers the
  final voice, pronunciation, background noise and speaking style. Automated speech recognition is approximate
  for mixed Khmer and English.
- The five files in `v2-sync/` passed the shared schema, subtitle, audio-duration, checksum and privacy checks.
  Its WAV is byte-identical to the preview. SHA-256
  `4ba01bf499a2d36a4a7bf48d3ed7183da6ff3324e4a0d35ccbb1467ae414e73c`.
- Verified 94 preserved source and archive checksums and confirmed the script is byte-identical to the approved
  ZIP's script. The app suite passed 227 backend and 56 frontend tests, lint, types and build. The backend suite
  skipped 19 opt-in tests.
- The final ZIP contains the five files at the top level and has SHA-256
  `0795d309c891d13859c0b80663e637901ee1ec3195cd517916997604bdab0181`.
  The importer measured 211,021 ms and verified the same audio checksum. All 94 preserved source and archive
  checksums matched again during export.

The local reuse preset is `storage/production/educational-video-voice-preset.json`. It records the approved reference,
dictionary checksum, high-fidelity settings and the same gain and limiter limits used on the listening sample.
Batch Studio now has an opt-in **Use gentle voice limits** switch in the Export tab. Rendering the 25 approved takes
with this switch reproduced the approved WAV byte for byte. Existing projects keep their saved limiter behavior.
Restart any already-running Studio server before using the new switch. The manual workflow is in
[Narration guidelines](docs/narration-guidelines.md).

---

# New voice and technical pronunciation review

Status: the user approved the comparison and confirmed all five transcript paragraphs for the active recording.
The personal voice is now the app default. The approved narration, archives and all 25 source phrase checksums were
verified.

- Generated six approved CSR vs SSR paragraphs using the saved new reference and transcript in VoxCPM2's
  high-fidelity mode. The app's one-take narration job ran on an isolated project copy on CPU with CFG 2.0, ten
  inference steps, seed 16429, and no denoising, EQ or tempo change.
- Compare `A2-previous-approved-level-matched.wav` and `C-new-personal-voice-gentle-normalization.wav` at about
  −20 LUFS in `storage/production/csr-vs-ssr/new-voice-review/`. A has the original approved mix levels, B has the
  raw new assembly, and D is a separate check for Execution and Response. The new excerpt is 81.42 seconds and the
  old excerpt is 60.60 seconds. C adds 10.42 dB of gain and at most 1.17 dB of peak limiting to B.
- Verified the original wording and the spoken-only initialism transformations against the selected blocks and read
  back all comparison WAVs. The full production now has its own listening approval checkpoint.

- Archived 62 prior comparison and supporting files in `storage/production/archive/before-new-voice/` and added
  checksum-verified copies of the approved narration ZIP and WAV. Removed the isolated importer test checkout and its
  temporary dependencies, which occupied about 963 MiB. Model weights, runtime caches and the optional enhancement
  engines remain installed. No incomplete project model downloads or persistent conditioning files were found.
- The active recording and cloning WAV measure 35.605333 seconds at 48 kHz mono. The cloning WAV measured −29.90 LUFS,
  −9.64 dBTP, and −62.01 dBFS in the tenth percentile of active 50 ms windows, with no clipped samples. The old reference
  measured −53.85 dBFS by the same quiet-window method. These measurements do not establish audible clarity or
  the absence of Voice Isolation artifacts.
- The installed VoxCPM2 builds conditioning in memory from the reference WAV and transcript on each call. The profile
  fingerprint contains the profile ID, active take ID and transcript. The approved project still references the previous
  profile. Use an isolated comparison before updating the production project.
- The default pronunciation dictionary spaces the 15 requested initialisms in spoken text and leaves the seven natural
  terms untouched. A real, 24.89-second VoxCPM2 standard-voice read covers them at
  `storage/production/csr-vs-ssr/new-voice-review/technical-pronunciation-voxcpm2-standard.wav`. Use the newer personal
  clone files for this listening review.
- Verification after the dictionary change: 240 backend tests passed (including the cross-project importer checks),
  six skipped, and 56 frontend tests passed. Lint, types and the production build passed.

---

# Phase 2 audio quality review

Status: **listening approval pending.** Phase 1 filters left audible background noise. RNNoise now runs locally on this
Mac and is selectable in Voice Profiles and Batch Studio. The official DeepFilterNet weights are available locally,
but a compatible executable was not installed in this session.

- Renewed measurements cover actual voiced passages in addition to quiet windows. Loudness gain accounts for nearly all
  the increase in the measured quiet level of the approved CSR vs SSR excerpt. A broadband residual remains under speech.
- The new reference comparisons and the same 14.45-second CSR vs SSR excerpt were rendered locally. The original audio,
  existing project, default voice and complete export are preserved. The Redis activity is limited to the same two
  comparison paragraphs.
- Four real VoxCPM2 comparison takes were generated on CPU. The RNNoise reference's quiet-level improvement shrank
  from about 11 dB on the reference recording to about 1 dB on the loudness-matched clone. User listening is required.
- Verification passed with 244 backend and 56 frontend tests, lint, types and build. The optional DeepFilterNet test skipped.
- See [the audio enhancement guide](docs/audio-enhancement.md) for paths, limitations and measurements. Listen and
  approve a candidate before any full-length processing or profile change.

---

# Audio quality review (2026-12-11)

Status: **Phase 1 rejected at the listening review.** FFmpeg enhancement is available in Voice Profiles and phrase-level Batch Studio.
DeepFilterNet has an optional native CLI adapter. The executable and local weights were unavailable in this workspace.

- The saved voice take and all 25 approved narration clips were analyzed locally. Typical normalization gain was
  +16.47 dB, and quiet sections of the source and raw narration contain elevated 50/100 Hz energy.
- The reference comparisons, three seeded real VoxCPM2 CPU comparisons, and a 14.45-second CSR/SSR comparison are
  ready. FFmpeg comparisons preserve decoded sample count, sample rate and channel count. The approved full narration,
  original recording, source clips, project and ZIP passed checksum checks.
- Tests on the Mac: 238 backend passed (including 13 real Tech Video Studio importer tests using an isolated copy),
  one skipped for the unavailable DeepFilterNet runtime. 56 frontend tests, lint, types and production build passed.
- See [Local audio enhancement](docs/audio-enhancement.md) for file paths, measured levels and alignment, technical
  limits and how to audition the comparisons. Do not process or export the full approved narration, change the default
  voice, or generate the full Redis narration until the user approves a listening sample.

---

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
