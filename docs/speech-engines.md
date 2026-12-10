# Speech engines and install modes

The app can turn text into speech in two ways. You choose with **Speech engine** on Text to Speech and in Batch Studio.

| | **VoxCPM2** | **Microsoft Edge TTS** |
| --- | --- | --- |
| Where the speech is made | On your computer | On Microsoft's servers |
| Internet | Only to download the model once | Needed for every generation |
| Voices | Your cloned voice, or a plain voice | Microsoft's ready-made neural voices |
| Can copy your voice | Yes | **No** |
| What you install | PyTorch + VoxCPM2 + model (several GB) | One small Python library (`edge-tts`) |
| Settings | Voice profile, cloning mode, model parameters | Voice, language, region, gender, rate, pitch, volume |

Everything else is shared: the script editor, pronunciation dictionary, pauses, output format, projects, scenes,
timeline, captions, preview, history, the audio editor and both exports.

## Install modes

| Command | What it does |
| --- | --- |
| `./start.sh --lite` | Edge only. Installs the core packages. Never installs, imports or downloads PyTorch, VoxCPM2, model files or training tools, and never asks to |
| `./start.sh --full` | Both engines. Asks before installing PyTorch + VoxCPM2, and again before downloading the model |
| `./start.sh` | Uses what is installed. Never offers the PyTorch install. If the runtime is installed but the model is not, it asks before downloading it (as before) |

* `--lite` and `--full` also work with `--setup`, `--dev` and `--check`.
* To make a computer always Lite, put `VCS_MODE=lite` in `.env`. A command-line flag wins over `.env`.
* Lite **removes nothing**. If PyTorch and the model are already installed they stay on disk, unused. Run `--full` or plain
  `./start.sh` to use them again.
* If the app is already running, it keeps the mode it was started with. Stop it first to switch.
* Python 3.10–3.12, Node 18+ and FFmpeg are needed in every mode.
* Without `--lite`, setup also installs the test tools; Lite skips them, so `./scripts/test.sh` needs `./start.sh --setup` first.

### Work laptop (Edge only)

```bash
brew install python@3.12 node ffmpeg
./start.sh --lite
./scripts/verify-edge-tts.sh      # real check: is the service reachable from this network?
```

Measured on a clean Linux install (macOS numbers will differ): about 150 MB of Python packages, 230 MB of
`node_modules`, a 1 MB built web interface and about 80–100 MB of server memory. No GPU is used.

### Your own computer (both engines)

```bash
./start.sh --full
```

An existing installation keeps its PyTorch, model, voice profiles, projects and audio. The first start after this update
installs `edge-tts` into the same environment.

## Switching engines

* The app remembers the last engine you chose (in this browser).
* Each engine keeps its own settings. Switching never resets the other engine's settings, deletes anything, regenerates
  anything or downloads anything. (Text to Speech keeps VoxCPM2 settings for the current browser session only, as before.)
* Settings that belong to the other engine are hidden, and are not sent to the server.
* A Batch Studio project stores its own engine and voice. Projects made before this feature are VoxCPM2.
* The app never switches engine by itself, even when the chosen one fails.

## When you change engine or voice in a project

Existing recordings are kept and still play, and are marked **outdated** with a note that they were made with a different
voice. Generating only some of them would put two voices in one narration, so the app asks first (**Generate anyway**).
To keep one voice, generate all outdated phrases, or switch back to the earlier voice and they become current again.

An Edge project has one voice for the whole project; there is no per-phrase Edge voice.

## Edge voices

* The list is fetched from Microsoft and cached for 7 days in `storage/engines/edge-voices.json`. **Check connection**
  refreshes it.
* Until it has been fetched once, a short built-in list is shown, which includes `km-KH-PisethNeural` (male) and
  `km-KH-SreymomNeural` (female). Microsoft can add, rename or remove voices at any time.
* **Preview voice** sends a short sample sentence in that voice's language.
* Rate -50% to +100%, pitch -50 to +50 Hz, volume -50% to +50%.
* An English voice may not read Khmer correctly. The app warns you.

## Audio and timing

Edge returns compressed MP3 (24 kHz, mono). The app keeps that original file, decodes it, measures the real length and
builds the narration from the decoded audio, so timing comes from the samples, not from estimates. WAV is the default
output. Converting to WAV does not add quality that the MP3 did not have. There is no word-level timing.

## Network problems

| Message | Meaning | What to do |
| --- | --- | --- |
| Could not connect | No internet, or the address cannot be reached | Check the connection |
| Refused the connection (HTTP 403 / 407) | A network, proxy or the service refused it | On a work network, this is the network's decision. Do not work around it |
| Secure connection could not be verified | Often a network that inspects HTTPS traffic | Same as above. The app does not turn certificate checks off |
| Limiting requests | Too many requests | Wait a few minutes |
| Did not answer in time / interrupted | Temporary | Try again |
| Returned no audio | The voice cannot read this text | Pick a voice that matches the language |

A temporary failure is tried at most 3 times with a growing pause. In a batch, phrases that succeeded are kept; after a
refusal, or 2 network failures in a row, the remaining phrases are left for later instead of being hammered. **Cancel**
stops quickly. Regenerate the failed phrases when the connection is back.

The app follows the computer's normal HTTPS proxy setting. Automatic proxy scripts (PAC files) are not supported.

## Privacy

* **VoxCPM2 processes your text on your computer.**
* **Microsoft Edge TTS sends the text to be spoken to Microsoft.** Do not use it for confidential text. Check your
  employer's rules before using it with work content.
* Only the text (after your pronunciation dictionary), the voice name and rate, pitch and volume are sent. Never reference
  recordings, voice profiles, model files, project names or file paths.
* Choosing or previewing a voice also contacts Microsoft. The app has no telemetry or analytics of its own.

## This is not an official API

`edge-tts` is a community library that uses the online speech service behind Microsoft Edge's read-aloud feature. Microsoft
does not offer or support it as a production API. It can change, limit or stop working without notice, and the app cannot
guarantee availability. Check Microsoft's terms before using the audio commercially. If you need a supported service, that
is a different (paid) product and is not part of this app.

## Pronunciation of technical words

Terms such as API, REST, JSON, React, Vue, Client, Server, Request, Response, Database, CSR, SSR, JWT, SQL, Docker,
Kubernetes and OAuth are sent as written unless your pronunciation dictionary replaces them. The dictionary changes only
what is spoken; captions keep your original text, and nothing is translated. **How well each voice says them has to be
judged by listening**; `./scripts/verify-edge-tts.sh` makes files for that.
