# Model setup

| | |
| --- | --- |
| Model | VoxCPM2 (`openbmb/VoxCPM2`), about 2B parameters |
| Licence | Apache-2.0 (see the model card for the usage terms) |
| Languages | 30, including **Khmer** and English |
| Output | 48 kHz audio; reference audio is read at 16 kHz |
| Runtime package | `voxcpm==2.0.3`, verified against the official repository |
| Sources | github.com/OpenBMB/VoxCPM · huggingface.co/openbmb/VoxCPM2 · voxcpm.readthedocs.io |

## Download

Models page → **Download model**. The app runs the official Hugging Face download in a separate process, reports real
progress from the bytes on disk, can be cancelled, and **resumes** where it stopped. A `.vcs-manifest.json` records
what was downloaded. If huggingface.co is slow or blocked, set `HF_ENDPOINT` in `.env`.

## Load, test, verify

* **Load into memory** reads the model onto the chosen device. It can take a minute or more the first time.
* **Run a test generation** synthesises one short sentence and measures it. Only a successful run writes
  `.vcs-verification.json`, which is what makes the page say *Tested* and report device, precision, speed.
* **Health check** looks at the runtime, FFmpeg, model files and free disk space.
* **Delete files** removes the model only (confirmation required). Voices and history are untouched.

The app unloads the model after a configurable idle time and while training so memory is freed.
