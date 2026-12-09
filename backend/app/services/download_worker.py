"""Subprocess entry point that downloads a Hugging Face snapshot.

Running the download in its own process makes cancellation safe and reliable (terminate the
process; partial files stay on disk and the next attempt resumes), independent of whatever
transfer backend ``huggingface_hub`` picks.

Usage: python -m app.services.download_worker <repo_id> <local_dir> [revision]
"""

from __future__ import annotations

import os
import sys

IGNORE = ["*.png", "*.jpg", "*.jpeg", "*.gif", "*.mp4", "*.wav", "*.md"]


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print("usage: download_worker <repo_id> <local_dir> [revision]", file=sys.stderr)
        return 2
    repo_id, local_dir = argv[1], argv[2]
    revision = argv[3] if len(argv) > 3 else None
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    # The Xet backend buffers large files in memory and writes them only near the end, so the on-disk byte
    # count used for progress stays at 0 and a cancelled download cannot resume. Plain HTTP streams into
    # .incomplete files, which gives live progress and byte-level resume.
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    from huggingface_hub import snapshot_download

    snapshot_download(repo_id=repo_id, local_dir=local_dir, revision=revision, ignore_patterns=IGNORE,
                      max_workers=4)
    print("DOWNLOAD_OK", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
