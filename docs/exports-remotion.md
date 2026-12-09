# Exports and the Remotion package

Exports go to `exports/<name>/` and are **never overwritten**: if the name exists a numbered copy is created.

## Single generation

WAV (lossless, 48 kHz from the model), MP3, and SRT / VTT / JSON subtitles, each downloadable from the result card.

## Batch project package ("Export")

| File | Content |
| --- | --- |
| `narration.wav` (and `narration.mp3` if chosen) | The full narration |
| `scenes/scene-01.wav` … | One audio file per scene (optional; WAV is 24-bit) |
| `subtitles.srt`, `subtitles.vtt` | Subtitle cues, with their timing accuracy |
| `scene-manifest.json` | For each scene: text, audio file, start/end in seconds **and frames**, `timingAccuracy` |
| `timing.json` | Same timing in a compact form, with `fps`, `sampleRate`, `totalFrames` |
| `metadata.json` | App version, creation time, project name, model, voice profile, generation parameters, runtime, and the AI-generated disclosure text |
| `script.txt` | The original script |
| `README-remotion.md` | A short guide with a copy-paste `<Sequence>` example |
| `…zip` | Everything above in one archive (optional) |

## Using it in Remotion

Copy the folder (or unzip) into your Remotion project's `public/` folder. Then:

```tsx
import {Audio, Sequence, staticFile} from 'remotion';
import manifest from '../public/narration/scene-manifest.json';
// <Audio src={staticFile('narration/narration.wav')} />
// manifest.scenes.map(s => <Sequence key={s.id} from={s.startFrame} durationInFrames={s.durationFrames}>…</Sequence>)
```

Set the composition `fps` to `manifest.fps` and `durationInFrames` to `manifest.totalFrames`. Choose the frame rate in
Settings (default 30) **before** exporting; frames are computed for that rate with exact integer arithmetic.

This app does not modify any Remotion project and has not been tested by rendering a video in Remotion; the manifest
format is plain JSON documented in the generated `README-remotion.md`.

## Timing honesty

`measured-segment` / `measured-scene` come from the real audio length. `estimated` is predicted from text length and is
shown as such. There are no word-level timings. Do not present estimated cues as exact.
