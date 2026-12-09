# TTS, cloning, fine-tuning and training from scratch

Four different things that are often confused. In plain words first, then the technical name.

**1. Text to speech (TTS)** — you type text, the computer reads it aloud. With VoxCPM2 and no reference voice, the model
picks a voice by itself, and it can pick a *different* voice each time. Good for quick narration when you do not care
whose voice it is. You can nudge it with a **voice description** ("warm middle-aged woman, calm") or a **style
instruction** ("slower, slightly smiling"). These are hints to the model, not guarantees.

**2. Voice cloning (zero-shot cloning)** — you give the model a short recording of a voice, and it speaks new text in
something close to that voice. Nothing is trained or changed: the model just "listens" to your recording each time.
It works on any computer that can run the model and needs only seconds of audio. VoxCPM2 offers two flavours:

* *Controllable cloning* — copies the sound of the voice; style instructions still work.
* *High-fidelity cloning* — also needs the exact words spoken in the recording and continues from it, which usually
  matches best. Style instructions are ignored in this mode (that is how the model works, not a bug).

**3. Fine-tuning (LoRA)** — you actually teach the model a little more, using many recordings with exact transcripts.
LoRA means only a small add-on is trained, not the whole model. It can capture a speaker or style more deeply, but it
needs a prepared dataset and, with the official script, an NVIDIA CUDA GPU, and takes hours. The result is a small
"checkpoint" file you can switch on when generating. Most people do not need it.

**4. Training from scratch** — building a speech model from nothing. Needs enormous data and compute. **Not offered.**

| | TTS | Cloning | Fine-tuning | From scratch |
| --- | --- | --- | --- | --- |
| Needs your recordings | no | 5–30 s | many, with transcripts | thousands of hours |
| Needs training | no | no | yes (hours, CUDA) | yes (weeks) |
| Same voice every time | no (unless you cloned/locked) | close | closest | — |
| In this app | yes | yes | optional, gated | no |

## Things this app cannot control (and says so)

* **Speed** is not a model setting. The app changes it afterwards with FFmpeg (`atempo`) and labels it "post-processing".
* **Seed** is not a model setting. The app seeds PyTorch on a best-effort basis; identical output is not guaranteed.
* **Word-by-word timing** is not provided by the model. Subtitles are timed per sentence segment from the real audio
  length ("measured per segment"), or estimated from text length ("estimated"). Nothing is invented at word level.
