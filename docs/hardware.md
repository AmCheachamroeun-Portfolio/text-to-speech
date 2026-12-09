# Hardware: what to expect

The app detects your hardware but **does not trust the detection**. A device is shown as *verified* only after a real
test generation finished on it (Models → Run a test generation). Until then you see "detected, not verified".

| Hardware | Status in this app |
| --- | --- |
| NVIDIA GPU with CUDA 12+ (≈ 8 GB VRAM) | The official path. Fastest. Only option for fine-tuning. |
| Apple Silicon (M-series), MPS | Supported by the runtime in float32. Works but slower and needs more memory; **unverified until your own test passes**. |
| CPU only | Works but can be much slower than real time. Measure it with the test generation. |

## Memory

The app shows a rough built-in estimate for the model (about 6 GB CPU, 8 GB CUDA, 10 GB MPS). These are planning
figures, not measurements; the Models page shows live memory use once the model is loaded. On a Mac with 8 GB of memory the model may not fit; 16 GB or more is a safer starting point. If the model
fails to load, the app shows the reason and keeps running; close other apps and try again.

## Choosing a device

Settings → Runtime → Device. *Auto* picks CUDA, then MPS, then CPU. If MPS misbehaves, switch to CPU and run the test
again. `torch.compile` optimisation is CUDA-only and is ignored elsewhere.

## Fine-tuning

Requires CUDA. On other machines you can still prepare and validate datasets, then train elsewhere. There is an
"allow unsupported training" switch for experiments; it is off by default and not covered by the official guide.

## Checking what the app sees

```bash
./scripts/verify-hardware.sh
```
