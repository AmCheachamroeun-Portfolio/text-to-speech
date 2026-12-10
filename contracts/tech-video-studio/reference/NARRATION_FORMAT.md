# Narration format (schema 1.0.0)

The narration contract is how a voice tool tells Tech Video Studio **what was said and when**. It is one JSON file (`timing.json`) next to the audio. Everything else (captions, scene timing, presenter reactions, video length) is derived from it here, so the voice tool never needs to know anything about video.

- Machine-readable rules: `schemas/narration.schema.json` (JSON Schema 2020-12, structural rules only).
- A valid example: `examples/narration/example-narration.json`. A test fixture with real audio: `npm run narration:fixture`.
- The authoritative checker: `src/lib/narration/validate.ts` (all rules below, including the ones JSON Schema cannot express).
- The handoff for the exporter side: `docs/VOICE_STUDIO_INTEGRATION.md`.

## 1. Package

```
<package>/                  a folder, or a .zip of it (one shared top folder is allowed)
  narration.wav | .mp3      REQUIRED  the complete narration, one file
  timing.json               REQUIRED* canonical timing (this document)
  captions.srt              optional  phrase captions, checked against timing.json
  captions.vtt              optional  same, WebVTT
  script.txt                optional  plain script, informational
  segments/001-intro.wav    optional  per-segment clips, only if timing.json names them
```

\* Without `timing.json`, `captions.srt` or `captions.vtt` alone is accepted (phrase timing only: no scene ids, no word timing, nothing invented). The old `scenes.json` manifest and legacy caption JSON are also accepted and converted.

Rules: paths are relative with forward slashes; no `..`, no absolute paths, no drive letters, no URLs; text files are UTF-8; audio is WAV (PCM) or MP3. `timing.json` is the source of truth: if SRT/VTT disagree with it, the importer warns and keeps the JSON.

## 2. `timing.json`

All times are **integer milliseconds from the start of the audio file**, `0 … 86 400 000`. Not seconds, not fractions.

```json
{
  "schemaVersion": "1.0.0",
  "projectId": "api-basics-example",
  "title": "How an API works",
  "language": "mixed",
  "audio": { "file": "narration.wav", "durationMs": 21000, "metadata": { "format": "wav", "sampleRateHz": 24000, "channels": 1, "bitDepth": 16 } },
  "segments": [
    { "id": "001", "sceneId": "hook", "startMs": 400, "endMs": 3800, "text": "…" }
  ],
  "pauses": [ { "startMs": 11800, "endMs": 13500, "afterSegmentId": "003" } ]
}
```

### Top level

| Field | Type | Required | Rule |
| --- | --- | --- | --- |
| `schemaVersion` | string | yes | `"1.x.y"`. See §6. |
| `projectId` | string | yes | lowercase slug, ≤ 64 chars (`csr-vs-ssr`). Names the folder `public/videos/<projectId>/`. |
| `title` | string | yes | 1–200 chars. |
| `language` | `"km"` \| `"en"` \| `"mixed"` | yes | main language. Khmer with English terms is `"mixed"`. |
| `audio` | object | yes | see below. |
| `segments` | array | yes | at least one. |
| `pauses` | array | no | silences inside the audio. |
| `generator` | `{ name, version? }` | no | informational only. |
| `extensions` | object | no | free space for the exporter; ignored. |

Unknown fields anywhere are ignored (forward compatibility).

### `audio`

| Field | Type | Required | Rule |
| --- | --- | --- | --- |
| `file` | string | yes | package-relative `.wav` or `.mp3`. |
| `durationMs` | integer > 0 | yes | length of the file. Checked against the real file: warning above 40 ms difference, **error above 250 ms**. |
| `metadata.format` | `"wav"` \| `"mp3"` | no | must match the extension. |
| `metadata.sampleRateHz`, `channels` (1–8), `bitDepth` (8/16/24/32), `bitrateKbps`, `sha256` (64 hex) | | no | informational. |
| `metadata.synthetic` | boolean | no | `true` for test tones; the studio then warns "SYNTHETIC". |

### `segments[]` (one spoken phrase or sentence)

| Field | Type | Required | Rule |
| --- | --- | --- | --- |
| `id` | string | yes | unique, `[A-Za-z0-9][A-Za-z0-9_-]{0,63}`. Stable ids matter: visuals refer to them. |
| `sceneId` | string | no | same id charset. Matches a scene id of the video. |
| `startMs`, `endMs` | integer | yes | `endMs > startMs`. |
| `text` | string | yes | what is spoken, Unicode **NFC** (warning otherwise). |
| `captionText` | string | no | shown instead of `text` (e.g. shortened). Disables word highlight for that caption. |
| `audioFile` | string | no | per-segment clip inside the package. |
| `words` | array | no | **measured** word timing: `{ text, startMs, endMs }`. Never estimate it; omit instead. |
| `pronunciation` | array | no | `{ term, spoken, note? }`, informational. |

Ordering and consistency (errors unless noted):

1. Sorted by `startMs`; no overlap (`overlapToleranceMs` defaults to 0).
2. Every `endMs` ≤ `audio.durationMs`.
3. Segments of one scene are **consecutive**. If only some segments have `sceneId`, the rest stay in the scene before them (warning).
4. Words are in order, non-overlapping, inside their segment.
5. A segment shorter than 80 ms is a warning.

### `pauses[]`

`{ startMs, endMs, reason?, afterSegmentId? }`. A pause is silence **inside** the audio between segments. It does not retime anything: the audio is never edited. Pauses are sorted, do not overlap each other or a segment, and end within the audio. `afterSegmentId` must exist. They exist so visuals can use the quiet moments and so the video length accounts for a trailing silence.

## 3. Validation codes

Errors stop the import; warnings are reported and do not.

| Code | Severity | Meaning |
| --- | --- | --- |
| `invalid-version`, `unsupported-schema-version` | error | not `major.minor.patch`, or a major other than 1. |
| `newer-schema-version` | warning | a newer 1.x minor: unknown fields ignored. |
| `missing-field`, `wrong-type`, `invalid-value` | error | structure. |
| `invalid-id`, `duplicate-segment-id` | error | ids. |
| `invalid-timestamp` | error | negative, fractional, too large, or `audio.durationMs` ≤ 0. |
| `invalid-range` | error | `endMs ≤ startMs`. |
| `segment-out-of-order`, `segment-overlap` | error | ordering. |
| `segment-exceeds-audio` | error | a segment ends after the audio. |
| `scene-not-contiguous` | error | a scene appears again after another. |
| `partial-scene-ids` | warning | only some segments have `sceneId`. |
| `empty-text` | error | blank `text` or `captionText`. |
| `text-not-nfc` | warning | normalise Khmer text. |
| `invalid-file-reference` | error | unsafe or malformed path. |
| `unsupported-audio-format` | error | not WAV or MP3. |
| `invalid-words`, `words-not-used-for-captions` | error / warning | word timing problems. |
| `pause-invalid`, `pause-overlaps-segment` | error | pause problems. |
| `segment-very-short` | warning | < 80 ms. |
| `audio-duration-drift` / `audio-duration-mismatch` | warning / error | declared vs measured audio length. |
| `invalid-json`, `invalid-encoding`, `unknown-timing-format` | error | file level. |
| `missing-audio-file`, `missing-required-file`, `audio-unreadable` | error | package level. |
| `subtitle-timing-mismatch`, `subtitle-text-mismatch`, `subtitle-count-mismatch`, `subtitle-outside-segment` | warning | SRT/VTT vs JSON. |
| `legacy-format`, `captions-only`, `legacy-words-dropped` | warning | converted input; what was missing. |
| `unexpected-file`, `unreferenced-segment-audio` | warning | extra files, not imported. |
| `file-too-large` | error | over the size limit. |

ZIP-level failures (`malformed-zip`, `unsafe-path`, `symlink-entry`, `encrypted-entry`, `too-many-entries`, `archive-too-large`, `crc-mismatch`, `zip64-unsupported`, `unsupported-compression`, `duplicate-entry`) abort the read before anything is written.

## 4. How the studio uses it

### Import

```
npm run narration:import -- <folder-or-zip> [--id <projectId>] [--out public/videos] [--force] [--dry-run]
```

Validates everything first and writes **nothing** on error (exit code 1). Non-contract inputs (SRT/VTT only, `scenes.json`, legacy caption JSON) are converted to a contract `timing.json`; what was missing is reported. It refuses an existing destination without `--force`, copies only package files, and prints the config line to use. Core logic: `src/lib/narration/package.ts` (pure, in-memory) with the file/ZIP reading in `scripts/lib/`.

### Config

```ts
narration: { package: "videos/csr-vs-ssr", introSec: 0, tailSec: 0.6, outroSec: 0, events: { showClient: { segment: "002", word: "Client" } } },
captions: { language: "mixed", keywords: [...], bottom: undefined, maxWidth: undefined },
```

`package` replaces `file` and `manifestFile`. At render time `calculateMetadata` loads `<package>/timing.json`, measures the real audio, validates both, and sets scenes, captions and duration. A package that is missing gives the usual "awaiting audio" silent preview; one that exists but is invalid **throws** with the issue list (a wrong sync is worse than a visible error). An explicit `captions.file`/`cues` wins over the package captions (with a warning).

### Time to frames (`src/lib/frames.ts`, the only place)

1. Canonical time is integer ms. Frames are derived, never accumulated.
2. A boundary frame is `floor((ms × fps + 500) / 1000)` computed from the **absolute** timestamp (round half up). Summing rounded durations would drift; absolute boundaries stay within half a frame for any length (tested over 3 hours).
3. A total duration rounds **up** (`ceil`), so the last audio sample is never cut.
4. Ranges are `[from, to)`, at least one frame. `framesToMs` round-trips at every fps below 1000. Any fps works; the default is 30.

### Duration

```
narrationEnd = intro + max(audio.durationMs, last segment end, last pause end)
contentEnd   = max(narrationEnd + tail, end of the latest narration-bound animation)
total        = contentEnd + outro                   → ceil to frames
```

No minimum or maximum: 15 s, 180 s, 3 hours are the same code path. Narration is never sped up, trimmed or stretched. A forced `durationInFrames` can only make the video longer; a shorter value is ignored with a warning. Scenes with no narration (a scene longer than its segments) can extend the video, also with a warning.

### Synchronisation

- **Scenes:** the first segment of each `sceneId` starts the scene; a scene lasts until the next scene starts (pauses before it stay in the previous scene). The first scene starts at frame 0, the last ends at the total. Scene ids that the video does not define are reported.
- **Captions:** one cue per segment (`captionText` or `text`), phrase level. Word highlight runs only when the segment has real `words` and no different `captionText`. Gaps between segments show no caption. Position and width: `captions.bottom`, `captions.maxWidth`.
- **Animation:** scene components read `useNarrationEvent("name")` / `useNarrationSegment(id)` (`src/components/narration/NarrationContext.tsx`). They return `found / active / started / ended / progress / localFrom / localTo`. Scenes sit inside a TransitionSeries, so `SceneFrameProvider` supplies the scene's start frame and `useGlobalFrame()` is correct inside a scene. Bindings anchor to a segment start or end, an optional word (real word timing only; otherwise the segment edge is used and `basis: "segment-fallback"` says so), an offset and a duration. An unknown id is `found: false`, never guessed. Choreography stays in the video; the narration only says when.
- **Presenter:** `buildPresenterPlan(timeline, rules)` (`src/components/presenter/narrationPlan.ts`) turns "at segment X show pose Y / point at Z" rules into keyframes. Repeats and changes closer than `minHoldMs` (1500) are skipped **and reported**, so the presenter does not react to every sentence. Poses, mirroring, fades and the fallback presenter are the existing ones.

## 5. Limitations

- Word-level timing is only as good as the exporter's alignment. Khmer has no spaces between words, so word boundaries need a Khmer-aware aligner; if there is none, send phrase timing only.
- Scene changes start at the first segment of the scene, and a transition takes 0.6 s, so a scene is fully visible about 0.6 s into its first sentence. Use a pause or a short lead segment before a scene when it must be settled earlier.
- Audio is decoded only to read its length; WAV is read from its header, MP3 through `mediabunny`. A very large package is limited to 1 GiB per file / 2 GiB per ZIP / 500 entries.
- ZIP64, encrypted and symlinked archives are refused.
- The `MP4` render of the fixture could not be produced on the development machine (see `PROGRESS.md`); preview in the Studio was verified.

## 6. Versioning

`schemaVersion` is `major.minor.patch`. Patch: wording only. Minor: new **optional** fields; readers of the same major keep working and warn on a newer minor. Major: a breaking change; this reader refuses it with `unsupported-schema-version`. An exporter should write the highest version it was written against (`1.0.0` today).
