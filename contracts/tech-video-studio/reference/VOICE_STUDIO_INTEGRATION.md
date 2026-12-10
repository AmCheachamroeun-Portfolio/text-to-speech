# Voice Studio → Tech Video Studio: export handoff

This file is self-contained. It tells whoever builds the exporter in the **Voice Cloning Studio** (a separate project, which this repository never modifies) exactly what to write so that Tech Video Studio can make a video from it. No network, API or database is involved: the exporter writes a folder or a ZIP, and the video studio reads it locally.

Full specification: `docs/NARRATION_FORMAT.md`. Machine-readable rules: `schemas/narration.schema.json`. Everything below is also covered by automated tests (`npm run test:narration`).

## 1. What to export

One folder (or a ZIP of it) per video:

```
csr-vs-ssr/
  narration.wav        REQUIRED   the whole narration as ONE audio file
  timing.json          REQUIRED   canonical timing (section 3)
  captions.srt         recommended
  captions.vtt         recommended
  script.txt           optional   plain text script
  segments/001-hook.wav   optional   one clip per segment, only if timing.json lists it in "audioFile"
```

- Required: audio + `timing.json`. If you can only write subtitles, `captions.srt` or `captions.vtt` instead of `timing.json` is accepted: you get phrase timing and **no** scene sync or word highlight.
- A ZIP may contain the files at its root or inside **one** top folder. Forward slashes, UTF-8 names, no `..`, no absolute paths, no symlinks, no encryption, no ZIP64. At most 500 entries, 1 GiB per file, 2 GiB in total.
- The folder name does not matter; `projectId` inside `timing.json` does.

## 2. Audio

- **WAV** (PCM, any sample rate, 16-bit or 24-bit recommended, mono is fine) or **MP3**. One file, named in `audio.file`.
- It must be the **final** audio: the studio never trims, stretches or speeds it up. Silence at the start or end is kept.
- `audio.durationMs` must equal the real length of the file. Up to 40 ms of difference is tolerated silently-with-a-warning (MP3 encoder padding); **above 250 ms the import fails**. Measure it from the file you wrote, do not compute it from text.
- Per-segment clips are optional and informational; the video plays only `narration.wav`.

## 3. `timing.json`

Time unit everywhere: **integer milliseconds from the start of `narration.wav`**. Not seconds, not decimals, not "00:00:01". The largest allowed value is 86 400 000 (24 h); a bigger number is rejected as a probable unit mistake.

### Required fields

| Field | Type | Notes |
| --- | --- | --- |
| `schemaVersion` | string | write `"1.0.0"`. |
| `projectId` | string | lowercase slug: letters, digits, single hyphens, ≤ 64 chars. Becomes the folder `public/videos/<projectId>/`. |
| `title` | string | 1–200 chars. |
| `language` | `"km"`, `"en"` or `"mixed"` | Khmer with English technical terms = `"mixed"`. |
| `audio` | `{ "file": string, "durationMs": integer }` | `file` is `narration.wav` or `narration.mp3`. |
| `segments` | array, ≥ 1 | section 3.1. |

### 3.1 Segments

One segment = one spoken phrase or sentence, the unit that becomes one caption.

| Field | Type | Req. | Notes |
| --- | --- | --- | --- |
| `id` | string | yes | unique; letters, digits, `_`, `-`; ≤ 64; start with a letter/digit. Use stable ids (`"001"`, `"002"` …): visuals refer to them, so do not renumber after editing. |
| `startMs`, `endMs` | integer | yes | `endMs > startMs`. Where the voice **actually** starts and stops in the audio. |
| `text` | string | yes | the spoken text, Unicode **NFC**. |
| `sceneId` | string | no | which video scene this belongs to (`"hook"`, `"request"` …). Same charset as `id`. |
| `captionText` | string | no | shown instead of `text` when the caption should be shorter or cleaner. |
| `words` | array | no | **measured** per-word timing, section 3.2. |
| `audioFile` | string | no | per-segment clip, relative path. |
| `pronunciation` | array | no | `[{ "term": "SQL", "spoken": "sequel" }]`, informational. |

Rules the importer enforces (violations fail the import unless marked *warning*):

1. Segments are **sorted by `startMs`** and **must not overlap**. Leave a gap, even 1 ms.
2. Every `endMs` ≤ `audio.durationMs`.
3. Segments of the same `sceneId` are **consecutive** (`hook, hook, request, request` is valid; `hook, request, hook` is not).
4. Ids are unique.
5. Segments of a scene may not be interleaved with other scenes; if only some segments carry `sceneId`, the others stay in the previous scene (*warning*).
6. A segment under 80 ms is a *warning*. Non-NFC text is a *warning*.

### 3.2 Words (optional, only if truly measured)

`"words": [{ "text": "Client", "startMs": 4500, "endMs": 5200 }, …]` inside the segment: in order, not overlapping, all inside the segment's range, `endMs ≥ startMs`. The studio highlights the spoken word in the caption and can start animations on a word.

**Omit `words` unless they come from real alignment.** Do not spread words evenly across the segment: the studio cannot tell, and a wrong highlight looks worse than none. If the alignment fails for one segment, leave `words` out of that segment only. Word `text` should be the words as they appear in `text` (spaces and punctuation are recovered from `text`, so `"Client"` not `"Client "`).

### 3.3 Pauses (optional)

`"pauses": [{ "startMs": 11800, "endMs": 13500, "afterSegmentId": "003", "reason": "let the diagram settle" }]`

A pause is **silence that is already in the audio** between two segments. It does not retime anything; it lets the visuals use the quiet moment and makes sure a trailing silence is counted in the video length. Pauses are sorted, do not overlap each other or any segment, and end within the audio. `afterSegmentId`, if present, must be an existing segment id.

### 3.4 Other optional fields

`audio.metadata` (`format` `"wav"`/`"mp3"` matching the extension, `sampleRateHz`, `channels`, `bitDepth`, `bitrateKbps`, `sha256`, `synthetic`, `generator`), top-level `generator: { "name", "version" }` and `extensions: { … }` (free space, ignored). Unknown fields are ignored, so you may add your own.

## 4. How the video length is computed

```
narrationEnd = intro + max(audio.durationMs, last segment end, last pause end)
total        = max(narrationEnd + tail, last narration-bound animation) + outro      (rounded up to frames)
```

`intro`, `tail` (default 0.6 s) and `outro` are set per video in Tech Video Studio, not in the export. There is no minimum or maximum length: a 20 s clip and a 3 h recording use the same path. The audio is never altered. Frames are computed from the absolute millisecond values (round half up), so there is no drift however long the narration is.

## 5. Working example

`timing.json`

```json
{
  "schemaVersion": "1.0.0",
  "projectId": "api-basics-example",
  "title": "How an API works (documentation example)",
  "language": "mixed",
  "audio": {
    "file": "narration.wav",
    "durationMs": 21000,
    "metadata": { "format": "wav", "sampleRateHz": 24000, "channels": 1, "bitDepth": 16 }
  },
  "segments": [
    {
      "id": "001",
      "sceneId": "hook",
      "startMs": 400,
      "endMs": 3800,
      "text": "តើកម្មវិធីទទួលបានទិន្នន័យពី Server យ៉ាងដូចម្តេច?"
    },
    {
      "id": "002",
      "sceneId": "request",
      "startMs": 4500,
      "endMs": 7900,
      "text": "Client ផ្ញើ request ទៅ Server",
      "words": [
        { "text": "Client", "startMs": 4500, "endMs": 5200 },
        { "text": "ផ្ញើ", "startMs": 5300, "endMs": 5900 },
        { "text": "request", "startMs": 6000, "endMs": 6900 },
        { "text": "ទៅ", "startMs": 7000, "endMs": 7300 },
        { "text": "Server", "startMs": 7350, "endMs": 7900 }
      ]
    },
    {
      "id": "003",
      "sceneId": "request",
      "startMs": 8200,
      "endMs": 11800,
      "text": "GET /users មានន័យថា សុំបញ្ជីអ្នកប្រើ",
      "captionText": "GET /users = សុំបញ្ជីអ្នកប្រើ",
      "pronunciation": [{ "term": "GET", "spoken": "get" }]
    },
    {
      "id": "004",
      "sceneId": "response",
      "startMs": 13500,
      "endMs": 17000,
      "text": "Server ឆ្លើយតបជាមួយ 200 OK"
    },
    {
      "id": "005",
      "sceneId": "response",
      "startMs": 17400,
      "endMs": 20600,
      "text": "One request, one response."
    }
  ],
  "pauses": [{ "startMs": 11800, "endMs": 13500, "afterSegmentId": "003", "reason": "let the request diagram settle" }],
  "generator": { "name": "example", "version": "1.0.0" }
}
```

`captions.srt` (same segments; `captionText` is used where present)

```srt
1
00:00:00,400 --> 00:00:03,800
តើកម្មវិធីទទួលបានទិន្នន័យពី Server យ៉ាងដូចម្តេច?

2
00:00:04,500 --> 00:00:07,900
Client ផ្ញើ request ទៅ Server

3
00:00:08,200 --> 00:00:11,800
GET /users = សុំបញ្ជីអ្នកប្រើ

4
00:00:13,500 --> 00:00:17,000
Server ឆ្លើយតបជាមួយ 200 OK

5
00:00:17,400 --> 00:00:20,600
One request, one response.
```

`captions.vtt`

```vtt
WEBVTT

00:00:00.400 --> 00:00:03.800
តើកម្មវិធីទទួលបានទិន្នន័យពី Server យ៉ាងដូចម្តេច?

00:00:04.500 --> 00:00:07.900
Client ផ្ញើ request ទៅ Server

00:00:08.200 --> 00:00:11.800
GET /users = សុំបញ្ជីអ្នកប្រើ

00:00:13.500 --> 00:00:17.000
Server ឆ្លើយតបជាមួយ 200 OK

00:00:17.400 --> 00:00:20.600
One request, one response.
```

These three files are in `examples/narration/` and are imported by an automated test together with a 21 s WAV: **0 errors, 0 warnings**.

If SRT/VTT disagree with `timing.json` (start/end by more than 100 ms, different text, different number of cues) the import still succeeds and reports warnings; `timing.json` wins. When the number of cues differs (for example you split long segments into caption lines), every cue must at least lie inside a segment.

## 6. Checking your export

Run in the Tech Video Studio repository (Node 20.19+, as `package.json` requires):

```
npm run narration:import -- path/to/csr-vs-ssr --dry-run
```

`--dry-run` validates and prints what would be copied, writing nothing. Exit code 0 means the package is accepted; 1 lists every problem with a stable code and a path (`segments[3].startMs [segment-overlap] …`). Without `--dry-run` the package is copied to `public/videos/<projectId>/` (add `--force` to replace). The ready-made synthetic test package: `npm run narration:fixture` (clearly labelled test tones, not speech).

### Compatibility checklist for the exporter

- [ ] `schemaVersion` is `"1.0.0"` and `projectId` is a lowercase slug.
- [ ] All times are integers in milliseconds, measured on the final audio.
- [ ] `audio.durationMs` was measured from the written file.
- [ ] Segments sorted, non-overlapping, ids unique and stable, every `endMs` ≤ audio length.
- [ ] Same-scene segments are consecutive.
- [ ] `words` only where alignment is real; otherwise omitted.
- [ ] Text is NFC; Khmer is not split by spaces that were not spoken.
- [ ] SRT/VTT, if written, follow the same segments.
- [ ] ZIP: no `..`, absolute or backslash paths, no symlinks, one optional top folder.
- [ ] `npm run narration:import -- <package> --dry-run` prints no errors.

## 7. Versioning policy

`schemaVersion` = `major.minor.patch`. Patch: documentation only. Minor: new optional fields; Tech Video Studio reads any 1.x (a newer minor gives a warning and unknown fields are ignored), so an exporter can adopt new optional fields at its own pace. Major: breaking; this version of the studio refuses it (`unsupported-schema-version`) rather than guessing. Exporters should write the version they were built against and never write a major the studio does not list.

## 8. Khmer and English: limitations to know

- Khmer is written without spaces between words. Do not insert spaces for timing purposes; word timing for Khmer needs a Khmer-aware aligner. If you do not have one, export phrase timing only.
- Mixed text such as `Client ផ្ញើ request ទៅ Server` is fine: keep the technical English terms exactly as they should appear on screen (caption keyword highlighting matches them by spelling and case).
- Use NFC. Decomposed or reordered Khmer sequences render and match incorrectly.
- Khmer wording of the sample captions has not been reviewed by a native speaker.
- The studio does not synthesise or correct speech and never invents timestamps: whatever the export lacks (scene ids, words) is simply absent in the video behaviour.

## 9. What this project does not do

It does not call the voice studio, run a server, store anything in the cloud, or modify the voice project. The exporter lives in the voice project; this repository only reads what it writes.
