# Troubleshooting

Every error in the app shows a plain message and, where possible, a hint. Details are in the terminal where
`./start.sh` is running (the log of the last run is `storage/logs/app.log`).

| Symptom | Likely cause and fix |
| --- | --- |
| `./start.sh` says Python is missing | Install Python 3.10–3.12: `brew install python@3.12`. Newer versions are not supported by the runtime. |
| "FFmpeg is not installed" | `brew install ffmpeg`, then restart the app. |
| Models page: "PyTorch / VoxCPM runtime is not installed" | Run `./start.sh --setup` and answer `y` to the AI runtime step, then start again. |
| Download stops or fails | Press **Resume download**; it continues from the bytes already on disk. If huggingface.co is blocked, set `HF_ENDPOINT` in `.env`. Check free disk space. |
| "Not enough free disk space" | Free space or lower the limit in Settings → Runtime. |
| Model fails to load / app slows to a crawl | Likely out of memory (see [hardware.md](hardware.md)). Close other apps. Try Device = CPU. |
| Test generation fails on MPS | Switch Settings → Runtime → Device to CPU and test again; report the message shown. MPS is not verified until your test passes. |
| Generation is very slow | Check the device the test reported. CPU can be much slower than real time. |
| Each sentence sounds like a different person | Expected without a reference. Use cloning, or enable *Keep voice consistent* (experimental). |
| Cloned voice is not close | See [reference-recording.md](reference-recording.md); use exact transcript and high-fidelity mode. |
| Microphone recording does nothing | Allow microphone access for localhost in the browser; or record with Voice Memos and upload. |
| "Requests from this origin are not allowed" | You opened the app from an address other than `localhost`/`127.0.0.1`. Use http://localhost:8000. |
| Page shows but data does not load | The backend is not running. Start `./start.sh`. |
| "Port 8000 is in use" | `./start.sh` names the program using it and does not stop it. Quit that program, or set `VCS_PORT=8001` in `.env`. |
| `./start.sh: Permission denied` | Run `chmod +x start.sh scripts/*.sh` once. |
| `./start.sh` says the app is already running | It is: it just opens the browser instead of starting a second copy. |
| Jobs show "interrupted" after a restart | The app was closed mid-job. Press Retry. |
| Fine-tuning shows "unavailable" | Needs CUDA; see [finetuning.md](finetuning.md). |
| Export folder has `-2` in its name | The name existed; exports are never overwritten. |

## Reset

* Settings → Maintenance → *Reset settings* restores defaults only.
* To start completely fresh, stop the app and move `storage/` and `exports/` aside.
* `./scripts/clean-temp.sh` removes old scratch files only.
