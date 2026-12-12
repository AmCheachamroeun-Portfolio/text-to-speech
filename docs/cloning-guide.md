# Voice cloning guide

## Before you start

* Clone **only your own voice or a voice whose owner gave you permission.** The model card forbids impersonation, fraud
  and disinformation. The app requires a consent tick for every profile and records it with the profile.
* Recordings stay in `storage/voice-profiles/` on this computer. They are never uploaded.

## Create a profile

1. **Voice Cloning** → record in the page (the browser asks for microphone permission) or upload a file
   (WAV, MP3, M4A, AAC, FLAC, OGG, Opus, WebM, MP4, MOV, AIFF; up to 200 MB).
2. Optionally save a transcript for your records. VoxCPM2 uses the recording as a voice reference.
3. Tick consent, name the voice, choose its language, save. You see warnings if the reference is under 5 s or over 60 s.
   The practical range is **5–30 seconds**.

## Use it

In Text to Speech or Batch Studio, choose *Controllable cloning* or *Reference cloning*, pick the profile and generate.

* *Controllable cloning* uses the reference voice and supports style instructions.
* *Reference cloning* uses the reference voice with no style instruction. Existing projects saved as
  High-fidelity cloning open in this mode automatically.

Both modes use the model's isolated `reference_wav_path` input. The reference speech and transcript are excluded
from the continuation prompt. Each call builds its own conditioning, and the app saves the model's returned
waveform after ordinary quiet-edge processing. No fixed lead-in cut is applied.

The previous High-fidelity mode used the same recording for timbre and continuation. With the long mixed
Khmer and English production reference, VoxCPM2 could synthesize the recording's last sentence before the
requested text. The app now logs the conditioning mode. Existing recordings and their readiness fingerprints
are preserved. To replace an affected take, use **Regenerate phrase** or **Regenerate all** after listening to
a new sample. Restart an already running server to pick up this change.

See the [OpenBMB VoxCPM2 API guide](https://openbmb.cn/docs/en/models/voxcpm/voxcpm-2) for the reference and
continuation inputs.

## Managing profiles

Voice Profiles lets you rename a profile, add more recordings ("takes") and choose which one is active, edit a take's
transcript, set a default voice, duplicate, export a profile (zip) and import one.
**Imported profiles lose their consent mark** and must be re-confirmed by you before use, because the app cannot know
the permission situation of a file it did not record. Deleting a profile needs confirmation and removes its audio.

## If it does not sound like the person

Re-record with the tips in [reference-recording.md](reference-recording.md), and consider enabling
"Clean up reference audio" (needs the optional denoiser, Settings → Runtime).
Similarity is a property of the model; the app does not promise a match.
