# Local audio enhancement

The Phase 1 and Phase 2 listening files and measurements are now in
`storage/production/archive/before-new-voice/`, under `voice-quality-review/` and
`csr-vs-ssr-audio-quality-review/`. Paths in the historical review below describe their original locations.
The approved narration ZIP and WAV have checksum-verified copies in the archive's `approved-narration/` folder.

## Where to use it

- **Voice Profiles → Recordings → Enhance recording.** Choose a preset, create the audio comparison and listen to both versions. **Save as separate profile** copies the untouched source recording and transcript into the new profile and saves the enhanced cloning input. The original profile and default selection stay in place.
- **Batch Studio → narration project → Export → Audio Enhancement.** Create a comparison of the first 15 seconds from the first available phrase. The comparison uses the selected loudness and limiter controls and leaves the project settings untouched. Save settings to apply enhancement when rendering the timeline or exporting. Reset enhancement, then save, to return to the original processing. The setting applies to phrase-level narration. Classic projects can use their existing conversion action if they need this workflow.

Reference enhancement and narration enhancement are independent. Both default to Off. Preview and export assemble from the original phrase clips, apply the selected denoiser and optional 65 Hz high-pass, then measure and apply the existing gain and limiter. WAV is the sample-exact export format. The narration contract, phrase hashes and caption timing are unchanged. Export checksums are computed from the rendered bytes.

## Engines and presets

| Engine | Off | Gentle | Balanced | Strong |
| --- | --- | --- | --- | --- |
| FFmpeg | Bypass denoiser | `afftdn`, 4 dB maximum reduction | `afftdn`, 8 dB | `afftdn`, 12 dB |
| DeepFilterNet | Bypass denoiser | 35% enhanced signal | 65% enhanced signal | 100% enhanced signal |
| RNNoise | Bypass denoiser | 45% enhanced signal | 75% enhanced signal | 100% enhanced signal |

FFmpeg uses a 50 ms-window quiet-level estimate plus 2 dB for its noise floor, bounded to −80 through −30 dBFS, and gain smoothing of 6 bins. The quiet-level estimate is the tenth percentile of active windows and may include breaths or speech tails. Strong can alter consonants and voice tone. Start listening with Gentle.

FFmpeg works in both Full and Lite and needs no model. The service measures the FFT filter delay with an impulse at each sample rate, includes tail padding before filtering and trims the delayed output to the original frame count. It rejects rate, channel, length and finite-sample mismatches. The narration mixer keeps inserted pauses at digital zero and slices optional segment audio from the same rendered signal.

The optional DeepFilterNet adapter calls the native, CPU `deep-filter` executable from the [official project](https://github.com/Rikorose/DeepFilterNet). Set `VCS_DEEP_FILTER_BIN` if it is outside the app's PATH and `VCS_DEEP_FILTER_MODEL` to the local model `.tar.gz`. The app launches it on demand with delay compensation and explicit local weights. The adapter accepts 48 kHz mono and checks the output format, valid tail length and waveform alignment before using its output. No Python package is added to the app environment. The first review had no local executable or weights. See the Phase 2 section for the installation result. Native execution, CPU and memory use, and timing behavior with real DeepFilterNet remain unverified.

## CSR vs SSR measurements

One reference take was saved in Voice Profiles, recorded December 9 at 22:15 Cambodia time. The captured WebM decoded to the same 1,615,680 mono samples at 48 kHz as the cloning WAV. Any additional recordings outside Voice Profiles were outside the comparison. The raw narration stage was reconstructed from the existing 25 stored clips and project pauses. The approved 217.78017-second WAV matched the audio inside the approved ZIP byte-for-byte.

| Stage | Integrated LUFS | True peak dBFS | Quiet active windows dBFS |
| --- | ---: | ---: | ---: |
| Captured recording / cloning input | −34.29 | −14.11 | −53.85 |
| Original clips assembled before loudness gain | −32.55 | −11.47 | −46.73 |
| Approved mix | −16.82 | −0.92 | −30.49 |

Spectra averaged over quiet 200 ms windows showed peaks around 50 and 100 Hz in the captured and raw assembled audio. The captured 50 and 100 Hz bins were 10.6 and 8.3 dB above their respective local medians. The same offsets in the raw assembly were 14.8 and 8.6 dB. About 34% of the reference's quiet-window energy was below 150 Hz. The spectrum supports a low-frequency hum component. Its physical source, microphone self-noise and room reflections cannot be isolated from these recordings. Broad high-frequency hiss was a smaller part of the measured quiet spectrum. VoxCPM2 may alter the noise spectrum, and the source-to-render comparison cannot isolate a specific model artifact.

The median gain on active samples was +16.47 dB. Quiet-window level rose by 16.24 dB. The limiter reached about 6 dB of peak reduction, with roughly 25% of active samples differing by more than 1% from a constant-gain render. This measures limiter activity and does not establish audible distortion. All 31 production source checksums matched before and after the analysis.

## Listening files and performance

All paths below are relative to the Voice Cloning Studio project. `storage/production/voice-quality-review/measurements.json` contains the decoded measurements and performance data.

| Folder | Files to compare |
| --- | --- |
| `storage/production/voice-quality-review/references/` | `A-original-listen.wav`, `B-ffmpeg-gentle-listen.wav`, `C-ffmpeg-balanced-listen.wav` at about −25 LUFS. A separate Gentle + narrow 50/100 Hz notch test is included. |
| `storage/production/voice-quality-review/generated/` | `A-original-reference-level-matched.wav`, `B-ffmpeg-gentle-reference-level-matched.wav`, `C-ffmpeg-balanced-reference-level-matched.wav` at about −25 LUFS. The same raw speech, unadjusted, is in the corresponding files without `-level-matched`. Compare `A-original-reference-gentle-post-level-matched.wav` to hear the optional post-filter on the same performance. |
| `storage/production/csr-vs-ssr/audio-quality-review/` | `A-original.wav`, `B-ffmpeg-gentle-level-matched.wav`, `C-ffmpeg-balanced-level-matched.wav` at about −17.05 LUFS. `ffmpeg-gentle-plus-50-100Hz-notch-level-matched.wav` is about −17.21 LUFS. |

FFmpeg Gentle and Balanced lowered the reference quiet-window estimate by 1.65 and 2.32 dB before gain matching. On the CSR/SSR excerpt the reductions were 0.50 and 0.61 dB before gain matching. The separate notch experiment, using zero-phase 50/100 Hz notches at Q=20 after FFmpeg, lowered those excerpt bins by 5.76 and 3.82 dB in the same quiet windows. It is an audition file, separate from the standard application presets. The 14.44996-second excerpt preserved its 693,598 decoded samples, rate and mono layout. Cross-correlation of 18 representative speech windows in the main CSR/SSR FFmpeg comparisons found zero offset at a four-sample resolution. The reference comparisons matched in 43 windows.

On this Mac, FFmpeg 9.0.2 processed the 33.66-second reference in a median 0.092 seconds (five warmed runs). Median child CPU time was 0.103 seconds and the standalone FFmpeg process reported a peak resident size of about 17.6 MiB. The existing FFmpeg build uses no additional model for these presets.

The real VoxCPM2 2.0.3 CPU comparison used high-fidelity cloning, the same seed, ten inference steps, CFG 2.0 and identical paragraph breaks. The three variants produced about 19–20 seconds each and took roughly 11 minutes in total including model load. Raw quiet-window levels for A/B/C were −46.33 / −45.92 / −46.82 dBFS, while matched levels were −39.72 / −39.37 / −38.43 dBFS. Gentle post-filtering of A gave −40.84 dBFS at the same loudness. The numbers do not establish a voice-quality winner. Listen for noise, pronunciation, breathing and how closely the voice matches yours. Approve a sample before changing the default profile, processing the full CSR/SSR narration, creating `csr-vs-ssr-enhanced.zip` or generating the full Redis narration.


## Verification and handoff

The full suite passed on Apple Silicon: 238 backend tests, 56 frontend tests, backend and frontend lint, TypeScript and production build. The backend totals include 13 tests invoking the actual Tech Video Studio importer from an isolated copy, including an enhanced ZIP with per-segment WAVs. The real DeepFilterNet test was skipped.

| Area | Files |
| --- | --- |
| Filtering, assembly and contracts | `backend/app/services/audio_enhancement.py`, `narration.py`, `narration_audio.py`, `narration_timeline.py`, `backend/app/schemas.py` |
| Local APIs | `backend/app/routers/voice.py`, `backend/app/routers/narration.py` |
| UI | `frontend/src/components/AudioEnhancement.tsx`, `frontend/src/pages/Voices.tsx`, `frontend/src/pages/NarrationWorkspace.tsx`, `frontend/src/api/types.ts` |
| Tests | `backend/tests/test_audio_enhancement.py`, `test_engines.py`, `test_tvs_importer.py`, `frontend/src/test/narration-workspace.test.tsx` |
| Agent handoff | `README.md`, `PROGRESS.md`, `AGENTS.md`, this guide |

## Phase 2: RNNoise and the remaining noise

The first listening review was rejected. Phase 2 uses the same saved voice and the same first 693,598 frames of CSR vs SSR. No full-narration render was made for this review.

### Optional CPU runtime

**RNNoise** appears alongside FFmpeg and DeepFilterNet in both enhancement panels. Off bypasses it. Gentle, Balanced and Strong mix in 45%, 75% and 100% of the processed signal. Each channel is processed separately at 48 kHz. The app measures native latency before first use, pads enough complete frames to flush it and slices back to the original frame count. The reference/narration switches remain independent. Other sample rates can continue to use FFmpeg.

For this Mac (macOS 26.5, arm64), the native library came from the macOS PyRnNoise 0.4.6 wheel. Only its `librnnoise.dylib` was installed, under `models/audio-enhancement/rnnoise/`. The wheel matched the [published SHA-256](https://pypi.org/project/pyrnnoise/0.4.6/#pyrnnoise-0.4.6-py3-none-macosx_26_0_universal2.whl). The app uses the native Xiph API and the library's bundled weights and does not import PyRnNoise, PyTorch or additional Python packages for this engine. Set `VCS_RNNOISE_LIB` for a different local library, or place the platform library in the same folder. The library was 14.3 MiB, including its built-in weights. On the native CPU, the cold app adapter processed the 33.66-second reference in 1.68 seconds of wall and CPU time, with a 76 MiB peak for the whole Python measurement process. The library's measured delay was 960 samples (20 ms).

**DeepFilterNet** remains optional. The official v0.5.6 ONNX weights are stored locally at `models/audio-enhancement/deepfilternet/DeepFilterNet3_onnx.tar.gz` (7,983,136 bytes, SHA-256 `c94d91f70911001c946e0fabb4aa9adc37045f45a03b56008cb0c8244cb63616`). The terminal could not resolve the package hosts. The browser could fetch the weights, but the official ARM64 executable download did not complete. The official macOS Python binding has wheels up to Python 3.11 and the application uses Python 3.12. No compatible DeepFilterNet runtime was installed or tested, the app environment was not changed, and there are no DeepFilterNet samples. The adapter uses this local model automatically if a compatible `deep-filter` executable is available in PATH or explicitly configured. CPU is the only verified compute path in this review.

### Measuring under speech

The waveform analysis selected 316 voiced windows in the reference and 141 in the CSR vs SSR excerpt using short-window pitch periodicity. On corresponding windows it measured energy outside the estimated speech harmonics relative to total band energy. This is a proxy for residual inharmonic energy. Breaths, consonants, pitch estimation error and natural variation also contribute, so it is not an isolated measurement of noise. It is most informative for the same performance before and after processing.

- In the CSR vs SSR excerpt, quiet active windows measured −45.52 dBFS in the raw clip assembly, −29.05 dBFS after reconstructing the +16.47 dB gain and −29.07 dBFS in the original leveled and limited excerpt. The normalization gain is the dominant measured increase. The voiced-band ratio changes only slightly through the limiter.
- The previous hum notch lowered quiet noise, but estimated off-harmonic energy between 4 and 9 kHz under voiced speech changed by only 0.08 dB. The raw cloned audio already contains inharmonic energy. This data cannot uniquely separate room and microphone noise, speech content, model artifacts or capture processing.
- RNNoise Balanced on the raw excerpt lowered quiet active windows by about 3.5 dB before matching playback gain, and the 0.5–4 kHz voiced proxy by about 1.1 dB. The high band did not show a consistent reduction. Gentle moved corresponding CSR speech windows by at most one sample in the analysis and Balanced did the same. Silence boundaries, clip durations and caption timings were untouched.
- An experimental FFmpeg spectrum learned from quiet regions reduced the 33.66-second reference quiet estimate by about 6.4 dB before gain matching with the Gentle setting, and the 14.45-second raw excerpt by about 2.4 dB with Balanced. These are extra audition samples. The tested non-local-means filter made little difference, and there is no new default FFmpeg setting.

### Generation controls and verification

The comparison uses installed VoxCPM2 2.0.3 on CPU, high-fidelity cloning with the same reference and continuation take,
CFG 2.0, ten inference steps, seed 16429 per paragraph, one 450 ms gap, no text normalization or built-in reference
denoising, and the existing bad-case retry enabled. CFG and diffusion steps are supported inference controls and were
held fixed. The installed adapter seeds PyTorch through the existing wrapper, and the original and FFmpeg repeat takes
were byte-identical to Phase 1. The built-in denoise flag requires a separately installed VoxCPM denoiser and remains
off for this experiment.

Backend suite on this Mac: 244 passed, including real native RNNoise tests and 13 tests using a scratch copy of the
Tech Video Studio importer. One optional DeepFilterNet test was skipped. All 56 frontend tests, both linters, TypeScript
and production build passed. RNNoise reference comparisons were exercised via the app API in both Full and Lite modes.

### Real VoxCPM2 comparison results

| Conditioning reference | Raw LUFS | Raw quiet dBFS | Quiet dBFS at matched −25 LUFS |
| --- | ---: | ---: | ---: |
| Original | −31.61 | −46.33 | −39.72 |
| Existing FFmpeg Gentle | −33.02 | −45.92 | −39.37 |
| RNNoise Balanced | −34.44 | −49.79 | −40.66 |
| FFmpeg learned profile Gentle | −33.01 | −49.46 | −41.94 |

RNNoise Balanced reduced the quiet level of its *reference* by about 11 dB at matched loudness. The clone made from
that reference retained about 1 dB of improvement and had higher high-band off-harmonic energy than the original
reference clone. This shows that reference cleanup alone does not predict the cloned noise level. It cannot distinguish
the model's own noise from how it reproduces the recording, or separate noise from every consonant and breath.
RNNoise Gentle applied after generation on the original-reference take lowered the matched quiet estimate to
−41.89 dBFS with one denoising pass. The learned FFmpeg reference and the single-pass RNNoise output are both worth
auditioning at the same volume before choosing a workflow. The four takes used about 14.5 minutes of active generation
time on CPU, excluding model loads.

### Review files

The exact relative paths and recommended order are in `storage/production/voice-quality-review/phase-2/Listening-Guide.md`. The measured dataset is in the same directory as `measurements.json`. CSR vs SSR audition copies are matched around −24 LUFS with gain only, so cleaner versions do not appear quieter merely because they lack limiting. No full narration or video synchronization files were written.
