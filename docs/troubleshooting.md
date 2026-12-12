# Troubleshooting

Every error in the app shows a plain message and, where possible, a hint. Details are in the terminal where
`./start.sh` is running (the log of the last run is `storage/logs/app.log`).

| Symptom | Likely cause and fix |
| --- | --- |
| `./start.sh` says Python is missing | Install Python 3.10–3.12: `brew install python@3.12`. Newer versions are not supported by the runtime. |
| "FFmpeg is not installed" | `brew install ffmpeg`, then restart the app. |
| Models page: "PyTorch / VoxCPM runtime is not installed" | Run `./start.sh --full` and answer `y` to the AI runtime step. Edge TTS works without it. |
| VoxCPM2 says it is turned off | The app was started in Lite mode. Stop it, remove `VCS_MODE=lite` from `.env` if present, and run `./start.sh --full`. |
| Edge TTS: cannot connect, refused, or certificate error | See [network problems](speech-engines.md#network-problems). Do not work around a workplace block. |
| Edge voice list looks short | The built-in fallback is showing. Press **Check connection** once you are online. |
| "Other parts of this project were made with a different voice" | Generate all outdated phrases, switch back to the earlier voice, or confirm **Generate anyway**. |
| `./scripts/test.sh` says the test tools are missing | A Lite setup skips them. Run `./start.sh --setup`. |
| Download stops or fails | Press **Resume download**; it continues from the bytes already on disk. If huggingface.co is blocked, set `HF_ENDPOINT` in `.env`. Check free disk space. |
| "Not enough free disk space" | Free space or lower the limit in Settings → Runtime. |
| Model fails to load / app slows to a crawl | Likely out of memory (see [hardware.md](hardware.md)). Close other apps. Try Device = CPU. |
| Test generation fails on MPS | Switch Settings → Runtime → Device to CPU and test again; report the message shown. MPS is not verified until your test passes. |
| Generation is very slow | Check the device the test reported. CPU can be much slower than real time. |
| Each sentence sounds like a different person | Expected without a reference. Use cloning, or enable *Keep voice consistent* (experimental). |
| Cloned voice is not close | See [reference-recording.md](reference-recording.md) and listen to a short sample with the chosen recording. |
| A take starts with speech from the reference | Restart Studio with the current code and regenerate one affected phrase for review. Recordings made with the older continuation mode may still show Ready. |
| Microphone recording does nothing | Allow microphone access for localhost in the browser; or record with Voice Memos and upload. |
| "Requests from this origin are not allowed" | You opened the app from an address other than `localhost`/`127.0.0.1`. Use http://localhost:8000. |
| Page shows but data does not load | The backend is not running. Start `./start.sh`. |
| "Port 8000 is in use" | `./start.sh` names the program using it and does not stop it. Quit that program, or set `VCS_PORT=8001` in `.env`. |
| `./start.sh: Permission denied` | Run `chmod +x start.sh scripts/*.sh` once. |
| `./start.sh` says the app is already running | It is: it just opens the browser instead of starting a second copy. |
| Jobs show "interrupted" after a restart | The app was closed mid-job. Press Retry. |
| Fine-tuning shows "unavailable" | Needs CUDA; see [finetuning.md](finetuning.md). |
| Export folder has `-2` in its name | The name existed; exports are never overwritten. |

If the launcher says Studio is already running, it has reused the current backend. Refreshing the page can load
new controls while the server still runs the previous Python code. After a backend update, stop the running Studio
server, start it again, and reload the page. A new cloned take's job log should say **isolated voice reference**.

## Reset

* Settings → Maintenance → *Reset settings* restores defaults only.
* To start completely fresh, stop the app and move `storage/` and `exports/` aside.
* `./scripts/clean-temp.sh` removes old scratch files only.
