# Narration production (Batch Studio → "Narration for video")

A *narration project* turns a script into one narration file plus exact timing for every sentence. Use it when the audio
goes into a video (for example with Tech Video Studio). Classic scene projects keep working exactly as before; the two
kinds live side by side in Batch Studio and you choose when you create the project.

## The idea in plain words

1. You paste a script. The app splits it into **scenes** (by headings such as `# Hook` or `Scene 2: Request`) and
   **phrases** (one per sentence; Khmer `។ ៕` and Latin `. ! ?` both end a sentence).
2. Each phrase is turned into speech **on its own** by the same VoxCPM2 engine and job queue as the rest of the app.
3. The app measures every generated clip, puts them in order with the pauses you chose, and builds **one timeline**.
   The narration audio, `timing.json`, `captions.srt` and `captions.vtt` all come from that one timeline.

## Blocks of several sentences

A phrase may hold several related sentences. By default the engine still generates each sentence separately. Turn on
**Speak each phrase in one take** (Export tab, setting `single_take_phrases`) to generate the block as one take, so
intonation carries across it. Blocks longer than 400 characters are split by sentence anyway. The block is still one
caption and one exported segment: there is no timing inside it. See [narration-guidelines.md](narration-guidelines.md).

## Working with phrases

* **Ids** are stable (`p001`, `p002`, …). Editing, moving, duplicating or deleting a phrase never changes another
  phrase's id, and an id is never reused, so a video that refers to `p014` keeps pointing at the same sentence.
* **Scene id** (optional) is the name Tech Video Studio uses to group phrases (`hook`, `request`). Headings suggest one;
  you can type your own (letters, digits, `-`, `_`). Two scenes cannot share an id.
* **Caption** is optional text shown in the video instead of the script text (for example a shorter line).
* **Pause after** overrides the default pause for one phrase. Defaults: phrase pause (Export tab, 350 ms) and scene
  pause (600 ms) after the last phrase of a scene.
* **Trim** removes milliseconds from the start or end of a generated clip *without touching the stored audio*. A 5 ms
  fade is applied at a trimmed edge so there is no click. A clip can never be trimmed below 50 ms.
* Editing is **autosaved** (about one second after you stop typing). The badge next to the tabs says Saved, Unsaved or
  Saving.

## Generating

* **Generate N phrases** does only what is needed. **Regenerate all** redoes everything. **Generate selected** and the
  per-phrase button redo exactly what you picked. One phrase at a time goes to the model (no uncontrolled parallelism).
* A phrase is **Ready** only when its audio was made from exactly its current inputs: the spoken text, the voice
  and its settings, the reference take and the engine. Change any of those and it becomes **Needs update**. Changing
  only a caption, a pause or a trim does *not* make audio stale, because they do not change the audio.
* If one phrase fails, the others still finish and keep their audio; the failed phrase shows the reason and any older
  audio it had stays usable. **Stop** cancels between phrases (and between sentences inside a phrase). Phrases that
  finished before you pressed Stop are kept.
* Closing the app mid-run is safe: a clip only replaces the previous one after it was written and read back.

## Pronunciation: three versions of every phrase

| Version | What it is | Changes sound? |
| --- | --- | --- |
| Script text | what you wrote; exported as the segment `text` | no |
| Caption | what the video shows (defaults to the script) | no |
| Spoken text | what the voice engine receives | yes |

The spoken text is the script with the global dictionary (Settings → Pronunciation) and the phrase's own hints applied.
A phrase hint beats the dictionary for the same term. "Replace the spoken text entirely" sends your text to the engine
verbatim. The app **never invents** pronunciations: technical terms such as `API`, `JWT` or `GraphQL` that have no entry
are only listed as suggestions. VoxCPM2 has no phoneme or SSML control, so none is offered.

## Timing: what is measured and what is not

* Phrase start and end are **exact sample positions** of each clip in the assembled file, converted to milliseconds
  once from the absolute position (round half up). Nothing is accumulated in milliseconds, so there is **no drift**: a
  180-second narration is still within half a millisecond at every boundary (tested at 30, 60, 120 and 180 s and at
  24, 44.1 and 48 kHz).
* A clip includes the short natural lead-in and lead-out of the generated audio (about 40 ms), so the "phrase" is the clip,
  not a forced alignment of the words.
* "Speech (est.)" in the timeline is where the signal rises above −45 dBFS. It is an **estimate** and is shown only as
  information; it is not exported.
* **There is no word-level timing.** VoxCPM2 does not provide it and no aligner is bundled, so `words` is never written.

## Audio

* WAV (default, 24- or 16-bit PCM) keeps timing exact. MP3 is optional; encoders add a little padding, so MP3 timing is
  within a few milliseconds of the WAV timeline.
* Optional **loudness normalisation**: FFmpeg measures the integrated loudness, one gain is applied to the whole narration
  to reach your target (for example −16 LUFS), limited so no sample peak passes −1 dBFS. Length never changes.
* Speech often cannot reach the target with gain alone because a few peaks are much louder than the rest. **Gently limit
  peaks to reach the target** (`peak_limiter`) turns down only those peaks, by at most 6 dB, with a look-ahead envelope:
  same length, no delay, nothing above −1 dBFS, generated clips untouched. The export records how much was reduced.
* Every file is written, read back and compared with what was meant to be written before it is accepted.

## Timeline tab

Shows the **real waveform** of the assembled narration (nothing is drawn before audio exists), phrase blocks coloured by
state, scene markers, a playhead, click-to-seek, zoom, and a caption preview of the phrase under the playhead. A table lists
exact start, end, length and pause for every phrase.

## Where files are

`storage/projects/<project>/phrases/<id>.wav` (generated clips), `preview/` (cached assembled preview, safe to delete),
`project.json`. Exports go to `exports/` and are never overwritten (`name`, `name-2`, …).

## Limits

See [known-limitations.md](known-limitations.md). Most important: real VoxCPM2 speech has **not** been verified by the
automated tests, which use a labelled test engine; and without a reference voice each phrase may sound a little different, so
use a voice profile (cloning) for narration.
