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

## Options

* **Output:** folder, ZIP only, or both. A ZIP has one top-level folder named after the export id. A ZIP-only export keeps
  only the verified archive.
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
7. for a ZIP: the importer's limits (entry count, sizes, safe paths, no symlinks/encryption, one top folder) and the
   archive is extracted to a temporary folder and the package inside is validated again.

If any check fails the folder and ZIP are deleted and the errors are shown. **Check without exporting** runs the checks that
need no files.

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
text) and runs TVS's own `narration:import --dry-run` on each; a deliberately broken package must be rejected. It is skipped
unless `TVS_DIR` points at a Tech Video Studio checkout. See [testing-report.md](testing-report.md).
