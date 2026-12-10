# Text to Speech guide

First pick a **Speech engine** (see [speech-engines.md](speech-engines.md)). With **Microsoft Edge TTS** you choose a
voice instead of a voice mode, and can set rate, pitch and volume; your text is sent to Microsoft. Steps 2, 3 and the
model settings below apply to **VoxCPM2** only.

1. **Write or paste text.** Khmer, English or mixed. The box shows your text exactly as written. Under it you see the
   number of segments and an *estimated* length.
2. **Pick a voice mode** (right side):
   * *Standard voice* — no reference; the model chooses a voice, different each time.
   * *Voice design* — describe a voice in words. Experimental behaviour of the model; results vary.
   * *Controllable cloning* / *High-fidelity cloning* — need a saved voice profile (see the cloning guide).
3. **Optional style instruction** — e.g. "slower, warm". It is a hint, not a guarantee, and is ignored in high-fidelity cloning.
4. **Generate speech.** A job appears in the tray (bottom right). When done you get a waveform, download buttons for
   WAV/MP3 and SRT/VTT/JSON subtitles, an *Export package* button and a timing badge.

## Advanced settings

| Setting | Meaning |
| --- | --- |
| Guidance (CFG) | Higher follows the text/reference more strictly; too high can sound strained. Default 2.0. |
| Inference steps | More steps may improve quality and always cost time. Default 10. |
| Seed | Best-effort repeatability. The model has no official seed control. |
| Normalize text | Lets the model read numbers/symbols naturally. |
| Pauses | Silence added after sentences, clauses and paragraphs (defaults 250 / 120 / 450 ms). |
| Speed | Applied **after** generation with FFmpeg, so it also changes pitch slightly; labelled as post-processing. |
| Voice lock (experimental) | Without a reference, each sentence can sound like a different person. This reuses the first sentence as a guide for the rest. Not an official model feature. |
| Use pronunciation dictionary | Applies your Settings → Pronunciation replacements before synthesis. |

## Mixed Khmer + English

Type naturally. Segments are split at sentence ends and never inside a Khmer syllable. Quality of mixed-language
sentences and Khmer pronunciation depends on the model; listen to the result and use the pronunciation dictionary for
product names ("Next.js" → "Next J S").

## Long texts

Use **Batch Studio** for scripts with scenes: each scene gets its own audio and exact timing.

## Every result carries a reminder

AI-generated audio should be labelled as such when published. The app shows this reminder on each result.
