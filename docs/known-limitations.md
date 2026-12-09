# Known limitations (honest list)

**Not verified where the app was built**
* **Real speech output, Khmer pronunciation quality, and Apple-GPU (MPS) acceleration** were not tested: the build
  environment had no model, no GPU and no Mac. Start the app with `./start.sh` (or run `./scripts/verify-real-inference.sh`) and listen to the results
  yourself ([testing-report.md](testing-report.md)).
* **Fine-tuning** was never run end to end. The command line, config and log parsing follow the official guide, but
  how the official script resolves relative paths could not be confirmed, so absolute paths are written.
* **Remotion**: the exported JSON/README was not rendered in Remotion.
* Safari and Firefox were not tested; the interface was exercised in Chromium only.

**By design / model limits**
* No native speed or seed control: speed is FFmpeg post-processing, seed is best-effort.
* No word-level timing. Subtitles are per segment (measured) or estimated; both are labelled.
* Without a reference voice each segment can have a different voice; "voice lock" is an experimental workaround, not an
  official feature.
* High-fidelity cloning ignores style instructions (model behaviour).
* The model is large: on 8 GB Macs it may not fit; MPS runs in float32 and needs more memory.

**Not implemented**
* The interface is English only. `app_language` exists in settings but there is no Khmer translation of the interface
  (Khmer *content* is fully supported).
* No multi-user access, authentication or remote access (deliberately; the app is local-only).
* Training from scratch (deliberately not offered).
* Multi-GPU training, TensorBoard integration.

**Rough edges to expect**
* Memory estimates (6/8/10 GB) are built-in planning numbers, not measurements.
* Cancel takes effect between text segments, not in the middle of one.
