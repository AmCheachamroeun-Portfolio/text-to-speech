# Export for Tech Video Studio

Batch Studio → a narration project → **Export** tab → **Export for Tech Video Studio**.

Tech Video Studio (TVS) is a separate project that turns a narration into a video. This app produces the package TVS's
importer expects (the "narration contract", schema 1.0.0). The contract is owned by TVS: this repository keeps a
byte-identical copy of the schema and never edits it (see [shared-schema.md](shared-schema.md)).

## What is exported

```
csr-vs-ssr/
  timing.json        required: the canonical timeline
  narration.wav      required (or narration.mp3)
  captions.srt       from the same timeline
  captions.vtt       from the same timeline
  script.txt         the script, one scene per paragraph
  segments/p001.wav  optional, one clip per phrase ("Include one audio file per phrase")
```

`timing.json` holds the project id (your export id), title, language (`km`, `en` or `mixed`), the audio file and its exact
duration, one segment per phrase (`id`, `startMs`, `endMs`, `text`, optional `sceneId`, `captionText`, `audioFile`,
`pronunciation`), the pauses between phrases, and a `generator` / `extensions.voiceCloningStudio` note describing how timing
was measured. It never contains `words`. If the audio came from a test engine, `audio.metadata.synthetic` is `true`.

**Privacy:** the package never contains voice profile ids or names, reference recordings, transcripts of references, or
local file paths. This is checked before success is reported.

## I already generated scenes in a classic project

Classic scene projects (the ones with a **Remotion package** export) can still be exported for Tech Video Studio, with no
regeneration and no change to the original project:

1. Open the project in Batch Studio. Press **Export for Tech Video Studio** (top right, and at the top of its Export tab).
2. Read the explanation and press **Create narration project**. A *new* project named "<name> - narration" is created from the
   scenes' existing audio. Your classic project, its scene audio and its Remotion export are left exactly as they were.
3. The app opens the new project's **Export** tab. Press **Export for Tech Video Studio** there.

Each classic scene becomes one segment (one scene = one phrase), so the exported audio is exactly the audio you already
approved and the total length matches your existing merged narration. Scenes edited after generating are carried over as
*outdated* and scenes with no audio as *pending*; those must be generated before export, so a package never claims audio that
no longer matches its text. To get sentence-level segments instead, create a narration project from the script (this does
require generating again).

## Both speech engines

VoxCPM2 and Edge TTS projects produce the same package (contract 1.0.0). `audio.metadata.generator` records the engine.
No voice recording or profile information is included either way.

## Options

* **Output:** folder, ZIP only, or both. A ZIP has the package files at its top level (macOS makes a
  folder for you when you open it). A ZIP-only export keeps only the verified archive.
  **ZIPs exported before this change have a wrapping folder, which Studio's importer cannot unpack:** export again, or
  unzip and import the folder.
* **Audio file:** WAV (recommended) or MP3.
* Export id, language, pauses, lead/trail silence, loudness target and segment files are on the same tab.

## Validation: nothing is reported as exported unless it passed

Before success is shown the package is checked, and the results are listed in the UI:

1. `timing.json` against the shared JSON Schema;
2. the contract's cross-field rules (ordered, non-overlapping segments, times inside the audio, scenes contiguous, pauses in
   gaps, safe relative file paths), a port of TVS's `validate.ts` using the same issue codes;
3. the audio file decodes and its length equals `durationMs` (WAV: to the millisecond);
4. segment clips exist and have the length of their segment;
5. `captions.srt` and `.vtt` match `timing.json` cue by cue, to the millisecond;
6. no unexpected files, local paths or private identifiers;
7. for a ZIP: the importer's limits (entry count, sizes, safe paths, no symlinks/encryption, no wrapping folder) and the
   archive is extracted to a temporary folder and the package inside is validated again.

If any check fails the folder and ZIP are deleted and the errors are shown. **Check without exporting** runs the checks that
need no files.

These checks validate the package and its measured timing. Listen to each suspect take and the complete Timeline
preview to verify that the actual speech follows the script and captions before exporting.

## Importing into Tech Video Studio

After a successful export the app shows the exact command. From the Tech Video Studio folder:

```bash
npm run narration:import -- "/path/to/exports/csr-vs-ssr" --dry-run     # check only
npm run narration:import -- "/path/to/exports/csr-vs-ssr"               # import
```

(The path shown in the app is relative to this project's folder; give TVS the full path.) TVS's importer is the final
authority. To run it from this repository:

```bash
./scripts/verify-tvs-import.sh /path/to/tech-video-studio            # newest export
./scripts/verify-tvs-import.sh /path/to/tech-video-studio exports/csr-vs-ssr.zip
```

## Tested against the real importer

`backend/tests/test_tvs_importer.py` exports packages (folder with and without segment clips, ZIP, MP3, mixed Khmer/English
text, both speech engines) and runs TVS's own `narration:import` on each, importing into a temporary folder (a dry run
does not exercise unpacking or writing); a deliberately broken package must be rejected. It is skipped
unless `TVS_DIR` points at a Tech Video Studio checkout. See [testing-report.md](testing-report.md).
