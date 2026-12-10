# Testing report

Run everything with `./scripts/test.sh`. Last full run (from a clean copy of the project, after `./start.sh --setup`):

| Check | Result |
| --- | --- |
| Backend lint (`ruff`) | clean |
| Backend tests (`pytest`) | **120 passed** |
| Frontend type check (`tsc`, strict) | clean |
| Frontend lint (`eslint --max-warnings 0`) | clean |
| Frontend tests (`vitest`) | **22 passed** |
| Production build (`vite build`) | succeeds |

## What the tests cover

| Area (backend file) | Tests | Examples |
| --- | --- | --- |
| Text and Khmer segmentation (`test_text`) | 12 | sentence ends `។ ៕`, `Next.js`/`3.14` protection, never splitting a Khmer cluster or ZWJ sequence, symbol-only pieces |
| Core: JSON I/O, safe paths, timing maths (`test_core`) | 18 | atomic writes, locks, traversal rejection, exact half-up frame arithmetic, subtitle formats |
| Jobs (`test_jobs`) | 10 | lanes, progress, cancel at segment boundary, retry, recovery of interrupted jobs |
| TTS API (`test_api_tts`) | 9 | generation, validation, estimate, segment preview, downloads |
| Voice profiles (`test_profiles`) | 11 | consent, references, import resets consent and can be re-confirmed, export |
| Batch projects and exports (`test_projects`) | 10 | scenes, stale-narration detection, timeline, Remotion package contents, no overwrite |
| Editor and audio (`test_editor_audio`) | 11 | originals preserved, trim/join/fade, upload validation |
| Security (`test_security`) | 20 | Host/Origin guards (incl. custom port), CORS, ID/path traversal, fake-audio upload rejected, confirm-to-delete, unknown API path is a JSON 404 |
| System, models, datasets, training (`test_system_training`) | 18 | hardware report, settings, model manager, dataset validation, training gating |
| Smoke (`test_smoke`) | 1 | app starts |
| Frontend (`vitest`) | 22 | formatters, job store notifications, parameter panel, dialogs, tabs, progress |

## Browser check (optional, fake engine)

`tests/ui_harness.py` runs the real app with the labelled fake engine and `tests/ui_smoke.py` drives it in Chromium.
Result: all 10 pages render with no console errors; a mixed Khmer/English generation produced a job, a result card with
waveform, a downloadable 24 kHz WAV and a History entry. This proves wiring only.

Bugs found by this kind of checking during development (and fixed): unknown `/api/...` URLs returned the web page with
status 200 once the frontend was built; a custom `--port` would have blocked every save with 403; the Models page
printed `[object Object] GB`; the job tray covered the Generate button; the temp-cleanup script targeted the wrong folder.

## What the tests do NOT prove

The tests use `FakeEngine` (tests/conftest.py), which outputs sine tones whose length follows the text. It exists only to
test plumbing. **None of the following has been verified by running the real thing:**

* real VoxCPM2 download, loading and speech output
* Khmer and mixed-language speech quality
* cloning similarity
* CUDA or MPS acceleration and real speed (real-time factor)
* memory use of the real model
* fine-tuning end to end
* rendering the exported package in Remotion

## Phase 6: narration production and Tech Video Studio export

Last full run of `./scripts/test.sh`: lint clean, **166 backend tests passed** (6 more are opt-in and skipped by default),
**36 frontend tests passed**, production build OK.

| Area | What was checked | Result |
| --- | --- | --- |
| Timing drift | 30 / 60 / 120 / 180 s timelines at 24 000, 44 100 and 48 000 Hz; every boundary is computed from absolute sample positions | Zero drift; clip lengths sum exactly to the track |
| Staleness and ids | Editing spoken text marks only that phrase outdated; caption, pause and trim edits do not; ids are never reused; `client_key` / `id_map` stops duplicate phrases during autosave | Pass |
| Generation | Failed phrase does not stop the others; cancel keeps finished phrases; one narration job at a time per project | Pass |
| Audio | WAV and MP3 written then read back; loudness gain never exceeds a -1 dBFS peak and does not change duration | Pass |
| Contract | Schema 1.0.0 copy is byte-identical to the Tech Video Studio source (SHA-256 `87c9aeb4...`); bad packages, unsafe ZIPs and privacy markers are rejected; a failed export is deleted | Pass |
| Real TVS importer | `TVS_DIR=/tmp/tvs-verify` (a read-only checkout of Tech Video Studio, not modified): folder with and without segment clips, ZIP, MP3, mixed Khmer and English text | Accepted by `--dry-run`; a tampered package was rejected |
| Browser | Real-browser pass (Playwright, fake engine): create, split, edit, generate, timeline, export, validation panel | Passed, no console errors |
| Performance | 150 phrases (about 7.3 min of fake-engine audio): generate 7.1 s, timeline 0.03 s, waveform 0.35 s, project read 0.02 s, export (folder and ZIP with clips) 6.1 s | Fast; fake audio only, real model speed will be much slower |

**Converting an existing classic project (checked against a copy of a real project, `tech-studio-demo-v3`: 5 real scenes,
22.499 s).** In a real browser the classic page showed the button, the new narration project opened on its Export tab with
5/5 phrases ready, and Folder + ZIP export validated (10 files, 22499 ms). The voice engine was set to refuse any synthesis
and was never called. The classic project and audio were byte-identical afterwards, its Remotion export still worked, and
Tech Video Studio's own importer accepted the folder and the ZIP (`--dry-run`, nothing written there).

**Not proven:** the tests use the labelled fake engine (tones). They show timing, packaging and the contract are correct. They
do not show that VoxCPM2 produces good Khmer or English narration, and exports made from test audio are flagged
`synthetic: true`. The CSR vs SSR narration was deliberately not generated.

### Manual checklist: narration with the real voice (on your Mac)

1. Complete steps 1-5 of the checklist below first (model installed, a voice profile created).
2. Batch Studio → New → **Narration** → paste a short script with 3 scenes → Split.
3. Choose your voice profile → **Generate all**. Listen to each phrase; regenerate any that sound wrong.
4. Edit one phrase's spoken text: only that phrase should turn "outdated".
5. Play the full preview and watch the subtitles; they should stay aligned to the end.
6. **Export for Tech Video Studio** → the validation panel should show no errors and no "synthetic" flag.
7. Run `./scripts/verify-tvs-import.sh` (uses a Tech Video Studio checkout without changing it). It should accept the package.

## `./start.sh` startup script

Tested by running the real script in a Linux sandbox (bash 5.2, **not** macOS, so bash 3.2 and `open`/`lsof` behaviour on
a Mac are written for but not yet run there). The AI runtime was absent, so the "model" steps used the app's own
not-installed paths. Each row was observed, not assumed.

| Scenario | Observed |
| --- | --- |
| First run (no venv, no node_modules) | Runs `scripts/setup.sh`, builds the web interface, asks before the AI runtime; `n` skips it and the app still starts |
| Normal run (everything installed) | No reinstall; starts, waits for `/api/health`, prints URL, audio and export folders, log path |
| `--check` | Prints tools, packages, ports, hardware, model state; starts nothing; exit 1 if something is missing |
| `--setup` | Installs only; does not start |
| `--dev` | Vite on 5173 plus reloading backend; `VCS_PORT` is honoured by the proxy |
| Already running | Detects its own app, opens the browser, starts no second copy |
| Port held by another program | Names the owner, kills nothing, exits 1 |
| Missing FFmpeg / missing venv / stale web build | Reported clearly; install only after confirmation; stale build rebuilt |
| Backend fails to start | Prints the log tail and exits 1 with no leftover process |
| Path containing spaces | Works |
| Ctrl+C, SIGTERM, SIGHUP with the terminal closed, open streaming client | Server and children all gone in about 5 s or less; no orphans |

Bugs found and fixed while testing: `.env` overrode `VCS_PORT` from the environment; an orphaned server could survive a
closed terminal (SIGPIPE); shutdown stalled on open event streams (now `--timeout-graceful-shutdown 3`); `dev.sh`
ignored `VCS_PORT` for its proxy and could orphan children.

## Real inference: not run here

Attempted in the sandbox and blocked: huggingface.co and the PyTorch download host are unreachable, there is 7 GB of RAM
and no GPU. The official `voxcpm==2.0.3` package *was* installed and its signatures
(`from_pretrained`, `generate`, LoRA calls) match `backend/app/services/engine.py`. That checks the adapter's call shape
only; no speech was generated.

## Manual checklist for your Mac (about 20 minutes plus the download)

1. `./start.sh --setup` (answer `y` to the AI runtime), `./start.sh --check`, `./scripts/verify-hardware.sh` — does it report Apple Silicon and MPS?
2. `./start.sh` → Models → **Download model** (try Cancel then Resume once).
3. **Run a test generation.** Note the device, precision and speed it reports. If it fails, copy the message.
   (`./scripts/verify-real-inference.sh` does the same from the terminal and exits non-zero on failure.)
4. Text to Speech → *Mixed sample* → Generate. **Listen:** is the Khmer intelligible, is the English clear?
5. Record 15–20 s of your own voice with an exact transcript, create a profile (consent), generate with *Controllable* and
   *High-fidelity*. Does it sound like you?
6. Batch Studio → three scenes → generate narration → check subtitles line up when you play them → Export → open `timing.json`.
7. Settings → Runtime → Device = CPU → test again; compare speed to MPS.
8. Optional: Chrome and Safari microphone recording.

Please report back anything that fails; the limits in [known-limitations.md](known-limitations.md) should shrink as you confirm each item.
