# Voice cloning guide

## Before you start

* Clone **only your own voice or a voice whose owner gave you permission.** The model card forbids impersonation, fraud
  and disinformation. The app requires a consent tick for every profile and records it with the profile.
* Recordings stay in `storage/voice-profiles/` on this computer. They are never uploaded.

## Create a profile

1. **Voice Cloning** → record in the page (the browser asks for microphone permission) or upload a file
   (WAV, MP3, M4A, AAC, FLAC, OGG, Opus, WebM, MP4, MOV, AIFF; up to 200 MB).
2. Type the **exact transcript** of what is said. Needed for high-fidelity cloning, strongly recommended always.
3. Tick consent, name the voice, choose its language, save. You see warnings if the reference is under 5 s or over 60 s.
   The practical range is **5–30 seconds**.

## Use it

Text to Speech → choose *Controllable cloning* or *High-fidelity cloning* → pick the profile → generate.

* *Controllable cloning*: matches the sound of the voice; style instructions still work.
* *High-fidelity cloning*: continues from your reference and its transcript; usually the closest match; style is ignored.

## Managing profiles

Voice Profiles lets you rename a profile, add more recordings ("takes") and choose which one is active, edit a take's
transcript, set a default voice, duplicate, export a profile (zip) and import one.
**Imported profiles lose their consent mark** and must be re-confirmed by you before use, because the app cannot know
the permission situation of a file it did not record. Deleting a profile needs confirmation and removes its audio.

## If it does not sound like the person

Re-record with the tips in [reference-recording.md](reference-recording.md), make sure the transcript is exact, try
high-fidelity mode, and consider enabling "Clean up reference audio" (needs the optional denoiser, Settings → Runtime).
Similarity is a property of the model; the app does not promise a match.
