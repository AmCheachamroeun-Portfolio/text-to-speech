# Datasets and fine-tuning (optional)

Read [concepts.md](concepts.md) first. Cloning from a reference needs none of this.

## Requirements

* An NVIDIA GPU with CUDA. The official fine-tuning guide's rough estimate for **VoxCPM2 LoRA is about 20 GB of VRAM**
  (about 40 GB for full fine-tuning), at batch size 16; a smaller batch size lowers it. This is much more than the ~8 GB
  needed just to *run* the model. Other machines can prepare datasets but cannot train. An "allow unsupported
  training" switch exists for experiments.
* The official guide recommends Python 3.10–3.11 for training.
* The official training script: `./scripts/fetch-training-scripts.sh` clones OpenBMB/VoxCPM at tag `2.0.3` into `vendor/`.
* Inference and training are mutually exclusive: the app unloads the speech model when training starts.

## Build a dataset

Fine-tuning page → Datasets → new dataset (tick that every recording is yours or permitted) → add clips → type the exact
transcript of each → **Validate**. Validation **fails** if there are no clips, a clip's audio is missing, or a clip has no transcript. It **warns** about
clips under 1 second or over 30 seconds, transcripts that look too short or too long for their clip (a sign of
misalignment), identical transcripts, and a total under 5 minutes. Aim for clean, single-speaker clips of roughly 3–15
seconds. The official guide suggests 5–50 clips for cloning a single speaker with LoRA, and notes that 5–10 minutes of
audio can be enough; your own listening tests decide whether the result is good.

## Train

Training tab → choose the dataset → set steps, learning rate, batch, LoRA rank → **Start training**. Progress, loss and the
log are shown; **Stop** ends the run. Checkpoints appear under `models/checkpoints/<run>/step_N`. In Text to Speech's
advanced settings pick a checkpoint to use the fine-tuned add-on.

## Further reading

* Official guide: https://voxcpm.readthedocs.io/en/latest/finetuning/finetune.html
* A recent paper is titled "Closing the Quality Gap in Low-Resource Text-to-Speech: LoRA Fine-Tuning of VoxCPM2 for Khmer
  and Korean" (arXiv 2606.26618). The author of this app has not read it beyond the title, so no claim is made about its results.

## Be aware

* The app launches the **official** script as a separate process and parses its output; it does not reimplement training.
* Manifests are written with absolute audio paths. How the official script resolves relative paths could not be verified
  during development, so absolute paths are used on purpose.
* **This path has not been run end to end by the author.** Treat your first run as a trial on a small dataset.
