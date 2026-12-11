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

* Start with the text as written. Add a dictionary entry or phrase hint only for a term that **sounds wrong when you
  listen**. VoxCPM2 has no phoneme or SSML control.
* Pronunciation changes affect only the spoken text. Captions keep the original spelling.

## Loudness

Normalise to −16 LUFS with **gently limit peaks** on. No other processing (no EQ, compression or noise removal) that
would change how the voice sounds.

## Voice first, then timing, then video

1. Generate a short **representative sample** (hook plus the first explanation) and listen before generating the rest.
2. Generate the rest; regenerate only the blocks that sound wrong. Keep the good ones.
3. **Approval is a human step.** A successful generation is not an approved narration; nobody has verified it until it
   has been listened to from start to end.
4. Export only after approval. All timing comes from the real audio. There is no word-level or in-block sentence timing,
   so never invent it.
5. Make the video after the narration is approved. **Content quality matters more than a target duration**: do not
   stretch or compress speech to fit a length.
