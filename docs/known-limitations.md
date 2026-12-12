# Known limitations (honest list)

**Not verified where the app was built**
* **Real speech output, Khmer pronunciation quality, and Apple-GPU (MPS) acceleration** were not tested: the build
  environment had no model, no GPU and no Mac. Start the app with `./start.sh` (or run `./scripts/verify-real-inference.sh`) and listen to the results
  yourself ([testing-report.md](testing-report.md)).
* **Fine-tuning** was never run end to end. The command line, config and log parsing follow the official guide, but
  how the official script resolves relative paths could not be confirmed, so absolute paths are written.
* **Remotion**: the exported JSON/README was not rendered in Remotion.
* Safari and Firefox were not tested; the interface was exercised in Chromium only.

**Microsoft Edge TTS (Phase 6.1)**
* **No real Edge generation was run where this was built** (the network there refuses Microsoft's speech host). Tests use a
  stand-in that returns tones. Run `./scripts/verify-edge-tts.sh` and listen, including the Khmer voices and the technical
  terms.
* It is an unofficial use of an online service: it can change, limit or stop working without notice.
* No voice cloning. One voice per project (no per-phrase Edge voice). 24 kHz MP3 from the service; no word timing (the
  service's boundary events are not used).
* Work networks that inspect HTTPS will fail certificate checks; PAC-file proxies are not supported.
* Cancel stops an Edge request quickly, but text already sent has been sent.

**Narration production (Phase 6)**
* The generation pipeline for narration phrases is automatically tested with the fake engine only. **Real VoxCPM2 narration**
  (voice consistency across phrases, Khmer quality, speed) is not verified: follow the checklist in [testing-report.md](testing-report.md).
* Segment boundaries are measured clip boundaries including about 40 ms of natural lead-in/out; they are not word alignment.
  The "speech" estimate is an amplitude threshold. No word timing exists.
* Without a reference voice each phrase can differ in voice; use a cloned voice profile for narration.
* MP3 export is approximate to a few ms relative to the WAV timeline (encoder padding); use WAV for exact timing.
* The validator in this app is a port of Tech Video Studio's rules; TVS's own importer is the final authority
  ([shared-schema.md](shared-schema.md)).
* Converting a classic project (`POST /api/narration/projects/{id}/convert`) makes one segment per classic scene, because the
  stored audio is one clip per scene. Its clips are labelled with the voice engine that is running at conversion time.
* Legacy scene endpoints (`/projects/{id}/generate`, `/merge`, `/export`) refuse narration projects with a clear message;
  use `/api/narration/...`.

**By design / model limits**
* No native speed or seed control: speed is FFmpeg post-processing, seed is best-effort.
* No word-level timing. Subtitles are per segment (measured) or estimated; both are labelled.
* Without a reference voice each segment can have a different voice; "voice lock" is an experimental workaround, not an
  official feature.
* Reference cloning uses the recording with no style instruction. Voice similarity and spoken content require listening review.
* The model is large: on 8 GB Macs it may not fit; MPS runs in float32 and needs more memory.

**Not implemented**
* The interface is English only. `app_language` exists in settings but there is no Khmer translation of the interface
  (Khmer *content* is fully supported).
* No multi-user access, authentication or remote access (deliberately; the app is local-only).
* Training from scratch (deliberately not offered).
* Multi-GPU training, TensorBoard integration.

**Rough edges to expect**
* Memory estimates (6/8/10 GB) are built-in planning numbers, not measurements.
* VoxCPM2 cancel takes effect between text segments, not in the middle of one.
