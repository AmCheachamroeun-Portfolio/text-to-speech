# Narration guidelines (reusable)

How educational narration is produced here, for every video. The mechanics are in
[narration-production.md](narration-production.md); this page is about the choices.

## The voice

* **Natural conversational Khmer.** It should sound like a Cambodian developer explaining something to another
  developer, not like a document being read.
* **Familiar English technical terms** stay in English (Browser, Server, Request, Hydration). Do not translate them.
* **One consistent voice.** Use the personal cloned voice profile for the whole narration. Never mix engines or voices,
  and never fall back to another voice without being asked.
* **The approved script is final.** No rewriting, summarising, translating or removing without approval. Headings and
  numbering are metadata and are never spoken or captioned.

## Blocks, not sentences

* Group sentences by **complete thought**: a question with the answer it leads into, a step with the next step, a claim
  with its "but". Do not break at every `។`.
* Turn on **Speak each phrase in one take** (Export tab) so a grouped block is really generated as one take. Without it
  the app generates each sentence on its own.
* Keep blocks around 70–200 characters. Longer takes risk dropped or repeated words, and every block is also **one
  caption**, so longer blocks mean longer captions. Over 400 characters the app splits by sentence again.
* A section boundary does not have to be a block boundary, but keeping them aligned gives clean scene ids.

## Pauses

Set **Pause after** per block by meaning. Each clip already keeps about 40 ms of quiet at both ends (about 80 ms per
join), plus whatever the model leaves, so set slightly less than the pause you want to hear.

| Between | Heard pause (starting point) |
| --- | --- |
| closely connected sentences | 100–250 ms |
| completed explanation | 250–450 ms |
| important question | 350–500 ms |
| concept transition | 400–600 ms |
| major section | 500–750 ms |

These are starting points. Adjust by ear.

## Pronunciation

* Write initialisms normally in the script. The default dictionary spells uppercase CSR, SSR, HTML, CSS, API, HTTP,
  HTTPS, URL, UI, UX, CPU, GPU, SQL, OTP and TTL letter by letter in the spoken input. The settings dictionary can
  replace or disable these defaults. A saved dictionary keeps its existing entries when the app is upgraded.
* Keep Redis, Kafka, Docker, JSON, Execute, Execution and Hydration as natural words. Add a phrase hint if a term
  sounds wrong during the listening check. VoxCPM2 has no phoneme or SSML control.
* Review the spoken text in Batch Studio's pronunciation panel. The original script, captions and subtitles retain
  their spelling. Generate and listen to a short sample before rendering all narration. A dictionary change updates the
  audio input hash only for phrases whose effective spoken text changes.

## Loudness

Normalise to −16 LUFS with **gently limit peaks** on. No other processing (no EQ, compression or noise removal) that
would change how the voice sounds.

For the approved personal educational voice, use the local production preset at
`storage/production/educational-video-voice-preset.json`. It pins the reference and pronunciation dictionary by
checksum and records the VoxCPM2 settings. Keep the capture transcript exactly as recorded. Apply pronunciation
changes only to the narration input.

The personal preset targets −20 LUFS. Measure the raw narration after assembly. Use the smallest of the gain to target,
12 dB, and the gain that would leave at most 1.5 dB for the limiter to remove at the loudest sample. Run the existing
limiter at a −1.5 dBFS sample-peak ceiling with an 80 ms release, then measure the delivered loudness and true peak.
Quiet or high-crest-factor takes can finish below the target. The review preview and the eventual package should use
the same PCM bytes. Keep the preset, reference and raw production takes in the local workspace.

CSR vs SSR v2 had a recurring lead-in in its continuation-based raw takes. The approved edit used a measured
quiet boundary on those specific takes. Current generation uses an isolated voice reference. If a new take
contains extra speech, listen and regenerate the affected block. Keep the original takes and verify the first
word whenever using manual trim for an edit.

### Reproduce the approved settings in Batch Studio

1. In **Voice Profiles**, select the approved personal profile and its recorded take. In **Settings → Runtime**,
   choose CPU and leave the optional denoiser off. Review the dictionary in **Settings → Pronunciation**.
2. In the narration project's **Voice** tab, select **VoxCPM2**, **Reference cloning**, and the approved profile
   and reference. Set CFG to 2.0, inference steps to 10, seed to 16429 and playback speed to 1.00×. Enable the
   pronunciation dictionary and failed-sentence retry, and leave text normalization and reference denoising off.
   Save the voice settings. The **Pronunciation** tab shows the original script, caption and actual engine input.
3. In **Export**, enable **Speak each phrase in one take** before generating. Set **Normalise loudness** to
   −20 LUFS, enable **Gently limit peaks to reach the target**, then enable **Use gentle voice limits**. Leave
   **Audio Enhancement** at Off with Voice EQ off. Select 24-bit WAV, leave individual phrase files off and save.
   The gentle limits use a 12 dB gain cap, a −1.5 dBFS sample ceiling, up to 1.5 dB of limiting and 80 ms release.
4. Review the generated takes and adjust trims in the **Script** tab against the current recording. Listen to the
   full **Timeline** preview, then choose **ZIP** under **Export for Tech Video Studio**. The package timing and
   captions come from the measured clip boundaries. The video importer is the final integration check.

## Voice first, then timing, then video

1. Generate a short **representative sample** (hook plus the first explanation) and listen before generating the rest.
2. Generate the rest; regenerate only the blocks that sound wrong. Keep the good ones.
3. **Approval is a human step.** A successful generation is not an approved narration; nobody has verified it until it
   has been listened to from start to end.
4. Export only after approval. All timing comes from the real audio. There is no word-level or in-block sentence timing,
   so never invent it.
5. Make the video after the narration is approved. **Content quality matters more than a target duration**: do not
   stretch or compress speech to fit a length.
