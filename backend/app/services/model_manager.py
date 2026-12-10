"""VoxCPM2 model lifecycle: info, download, health check, load/unload, test inference."""

from __future__ import annotations

import fnmatch
import importlib.util
import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from ..core import jsonio
from ..core.errors import AppError, Cancelled, Conflict, ModelNotReady, RuntimeUnavailable, ValidationFailed
from ..core.safe import utcnow_iso
from ..core.settings import AppSettings, Paths, app_mode
from . import audio, hardware
from .download_worker import IGNORE
from .engine import Engine, LoadOptions, SynthRequest
from .jobs import JobContext, JobManager

MODEL_ID = "openbmb/VoxCPM2"

# Facts below were verified against the official model card / repository / package (voxcpm 2.0.3).
MODEL_FACTS: dict[str, Any] = {
    "id": MODEL_ID,
    "name": "VoxCPM2",
    "parameters": "2B",
    "license": "Apache-2.0",
    "license_url": "https://huggingface.co/openbmb/VoxCPM2",
    "usage_restrictions": "The model card forbids use for impersonation, fraud or disinformation and asks that "
                          "AI-generated audio be clearly labelled. Only clone voices you own or have permission to use.",
    "sample_rate_out": 48000,
    "sample_rate_reference_in": 16000,
    "languages": ["Arabic", "Burmese", "Chinese", "Danish", "Dutch", "English", "Finnish", "French", "German", "Greek",
                  "Hebrew", "Hindi", "Indonesian", "Italian", "Japanese", "Khmer", "Korean", "Lao", "Malay",
                  "Norwegian", "Polish", "Portuguese", "Russian", "Spanish", "Swahili", "Swedish", "Tagalog",
                  "Thai", "Turkish", "Vietnamese"],
    "capabilities": {
        "zero_shot_cloning": True,
        "reference_conditioned": True,
        "hifi_cloning_with_transcript": True,
        "voice_design_prefix": True,
        "style_control_prefix": True,
        "lora_finetuning": True,
        "full_finetuning": True,
        "native_speed_parameter": False,
        "native_seed_parameter": False,
    },
    "official_requirements": "Python 3.10–3.12, PyTorch ≥ 2.5, CUDA ≥ 12 for the official GPU path (about 8 GB VRAM). "
                             "Apple Silicon uses MPS in float32; CPU also works but is slow.",
    "package": "voxcpm==2.0.3",
    "sources": {"repository": "https://github.com/OpenBMB/VoxCPM", "model": "https://huggingface.co/openbmb/VoxCPM2",
                "docs": "https://voxcpm.readthedocs.io"},
}

TEST_SENTENCE = "Hello, this is a short test of Voice Cloning Studio."


def _ignored(name: str) -> bool:
    return any(fnmatch.fnmatch(name, pat) for pat in IGNORE)


class ModelManager:
    def __init__(self, paths: Paths, get_settings: Any, engine: Engine, jobs: JobManager) -> None:
        self.paths = paths
        self.get_settings = get_settings
        self.engine = engine
        self.jobs = jobs
        self._state = "unloaded"           # unloaded | loading | loaded | error
        self._load_error: dict[str, str] | None = None
        self._loaded_at: float | None = None
        self.last_used: float | None = None
        self._load_lock = threading.RLock()
        self._active_lora: str | None = None
        self._remote_cache: tuple[float, dict[str, Any]] | None = None
        self._download_proc: subprocess.Popen[str] | None = None
        self._stop_idle = threading.Event()
        self.training_active: Any = lambda: False   # wired by the app: inference must not run during training
        jobs.register("model_download", self._run_download, lane="io")
        jobs.register("model_test", self._run_test, lane="heavy")

    # ------------------------------------------------------------------ info
    @property
    def model_dir(self) -> Path:
        return self.paths.model_dir

    def remote_info(self, force: bool = False) -> dict[str, Any]:
        if self._remote_cache and not force and time.time() - self._remote_cache[0] < 3600:
            return self._remote_cache[1]
        info: dict[str, Any]
        try:
            from huggingface_hub import HfApi

            m = HfApi().model_info(MODEL_ID, files_metadata=True, timeout=8)
            files = [{"name": s.rfilename, "size": int(s.size or 0)} for s in (m.siblings or [])
                     if not _ignored(s.rfilename)]
            info = {"reachable": True, "revision": m.sha, "files": files,
                    "total_bytes": sum(f["size"] for f in files)}
        except Exception as exc:  # offline, rate limited, etc.
            info = {"reachable": False, "error": str(exc)[:200], "files": [], "total_bytes": None, "revision": None}
        self._remote_cache = (time.time(), info)
        return info

    def _manifest(self) -> dict[str, Any] | None:
        try:
            return jsonio.read_json(self.model_dir / ".vcs-manifest.json")
        except (FileNotFoundError, jsonio.CorruptMetadata):
            return None

    def _dir_bytes(self) -> int:
        total = 0
        if self.model_dir.exists():
            for p in self.model_dir.rglob("*"):
                try:
                    if p.is_file():
                        total += p.stat().st_size
                except OSError:
                    pass
        return total

    def installed(self) -> bool:
        man = self._manifest()
        return bool(man and man.get("complete") and (self.model_dir / "config.json").exists())

    def _files_complete(self) -> bool:
        man = self._manifest()
        return bool(man) and all((self.model_dir / f["name"]).exists() for f in man.get("files", []))  # type: ignore[union-attr]

    def verification(self) -> dict[str, Any] | None:
        try:
            return jsonio.read_json(self.model_dir / ".vcs-verification.json")
        except (FileNotFoundError, jsonio.CorruptMetadata):
            return None

    def info(self, *, include_remote: bool = False) -> dict[str, Any]:
        man = self._manifest()
        cfg: dict[str, Any] = {}
        try:
            cfg = json.loads((self.model_dir / "config.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
        download_job = next((j for j in self.jobs.list(active_only=True) if j.kind == "model_download"), None)
        return {
            "available": MODEL_FACTS,
            "installed": {
                "installed": self.installed(),
                "path": str(self.model_dir),
                "size_bytes": self._dir_bytes() if self.model_dir.exists() else 0,
                "revision": (man or {}).get("revision"),
                "downloaded_at": (man or {}).get("downloaded_at"),
                "size_verified": bool((man or {}).get("size_verified")),
                "architecture": cfg.get("architecture"),
                "voxcpm_package_version": hardware.voxcpm_version(),
            },
            "remote": self.remote_info() if include_remote else None,
            "download": None if download_job is None else {"job_id": download_job.id, "status": download_job.status,
                                                          "progress": download_job.progress},
            "runtime": self.status(),
            "verification": self.verification(),
        }

    def status(self) -> dict[str, Any]:
        info = self.engine.runtime_info()
        return {
            "state": self._state,
            "loaded": self.engine.is_loaded(),
            "device": info.get("device"),
            "dtype": info.get("dtype"),
            "load_seconds": info.get("load_seconds"),
            "lora": self._active_lora,
            "denoiser": info.get("denoiser"),
            "torch_compile": info.get("torch_compile"),
            "loaded_at": self._loaded_at,
            "last_used": self.last_used,
            "error": self._load_error,
        }

    # ------------------------------------------------------------------ health
    def health_check(self) -> dict[str, Any]:
        checks: list[dict[str, Any]] = []

        def add(name: str, ok: bool, detail: str, severity: str = "error") -> None:
            checks.append({"name": name, "ok": ok, "detail": detail, "severity": "ok" if ok else severity})

        torch_info = hardware.probe_torch()
        add("PyTorch", bool(torch_info["installed"]),
            f"PyTorch {torch_info['version']}" if torch_info["installed"] else (torch_info["error"] or "not installed"))
        has_pkg = importlib.util.find_spec("voxcpm") is not None
        add("voxcpm package", has_pkg, f"voxcpm {hardware.voxcpm_version()}" if has_pkg
            else "not installed — run ./start.sh --setup")
        tools = audio.tool_versions()
        add("FFmpeg", bool(tools.get("ffmpeg")), f"ffmpeg {tools.get('ffmpeg')}" if tools.get("ffmpeg")
            else "missing — install FFmpeg")
        add("FFprobe", bool(tools.get("ffprobe")), f"ffprobe {tools.get('ffprobe')}" if tools.get("ffprobe")
            else "missing — install FFmpeg")
        cfg_path = self.model_dir / "config.json"
        if not cfg_path.exists():
            add("Model files", False, "VoxCPM2 is not downloaded.")
        else:
            try:
                arch = json.loads(cfg_path.read_text(encoding="utf-8")).get("architecture", "")
                add("Model architecture", str(arch).lower() == "voxcpm2", f"architecture = {arch!r}")
            except (OSError, json.JSONDecodeError) as exc:
                add("Model config", False, f"config.json unreadable: {exc}")
            man = self._manifest()
            if not man:
                add("Download manifest", False, "No completed-download record. Re-run the download to verify the files.", "warning")
            else:
                missing = [f["name"] for f in man.get("files", []) if not (self.model_dir / f["name"]).exists()]
                wrong = [f["name"] for f in man.get("files", []) if (self.model_dir / f["name"]).exists()
                         and f.get("size") and (self.model_dir / f["name"]).stat().st_size != f["size"]]
                add("Files present", not missing, "all files present" if not missing else f"missing: {', '.join(missing[:5])}")
                add("File sizes", not wrong, "sizes match the published files" if not wrong
                    else f"size mismatch: {', '.join(wrong[:5])}")
        du = hardware.disk_usage(self.paths.models)
        free_gb = du["free_bytes"] / 1024 ** 3
        min_free = self.get_settings().runtime.min_free_disk_gb
        add("Disk space", free_gb >= min_free, f"{free_gb:.1f} GB free", "warning")
        ok = all(c["ok"] for c in checks if c["severity"] != "warning")
        return {"healthy": ok, "checks": checks, "checked_at": utcnow_iso()}

    # ------------------------------------------------------------------ download
    def _refuse_in_lite_mode(self) -> None:
        if app_mode() == "lite":
            raise RuntimeUnavailable("The app was started in Lite mode, which never downloads or loads local models.",
                                     hint="Restart with ./start.sh --full.")

    def start_download(self) -> dict[str, Any]:
        self._refuse_in_lite_mode()
        if self.jobs.has_active("model_download"):
            raise Conflict("A model download is already running.", hint="Wait for it to finish or cancel it first.")
        if self.installed() and self._files_complete():
            raise Conflict("VoxCPM2 is already downloaded.",
                           hint="Use the health check, or delete the model folder first to download it again.")
        remote = self.remote_info(force=True)
        need = remote.get("total_bytes") or 5 * 1024 ** 3
        du = hardware.disk_usage(self.paths.models)
        have = du["free_bytes"] + self._dir_bytes()
        margin = self.get_settings().runtime.min_free_disk_gb * 1024 ** 3
        if have < need + margin * 0.25:
            raise AppError(
                f"Not enough disk space: the download needs about {need / 1024 ** 3:.1f} GB, "
                f"{du['free_bytes'] / 1024 ** 3:.1f} GB is free.",
                hint="Free some space or change the model folder in Settings → Directories.", code="insufficient_disk",
                status_code=507)
        job = self.jobs.submit("model_download", "Download VoxCPM2", {"repo_id": MODEL_ID})
        return job.model_dump(mode="json")

    def _run_download(self, ctx: JobContext, request: dict[str, Any]) -> None:
        ctx.stage("preparing", "Checking the model repository")
        remote = self.remote_info(force=True)
        total = remote.get("total_bytes")
        if remote.get("reachable"):
            ctx.log(f"Remote revision {str(remote.get('revision'))[:10]}, {len(remote['files'])} files, "
                    f"{(total or 0) / 1024 ** 3:.2f} GB")
        else:
            ctx.log(f"Could not reach Hugging Face for metadata ({remote.get('error')}); progress will be indeterminate.")
        self.model_dir.mkdir(parents=True, exist_ok=True)
        cmd = [sys.executable, "-E", "-s", "-m", "app.services.download_worker", MODEL_ID, str(self.model_dir)]
        if remote.get("revision"):
            cmd.append(str(remote["revision"]))
        env = _clean_env()
        ctx.stage("preparing", "Downloading VoxCPM2", None)
        ctx.log("Starting download from huggingface.co/openbmb/VoxCPM2 (Apache-2.0)")
        # -E/-s ignore PYTHON* env vars and user site-packages but, unlike -I, keep the working directory on
        # sys.path, so running from the backend directory lets -m find the app package.
        proc = subprocess.Popen(cmd, cwd=str(Path(__file__).resolve().parents[2]), env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self._download_proc = proc
        tail: list[str] = []
        reader = threading.Thread(target=_drain, args=(proc, tail), daemon=True)
        reader.start()
        try:
            while proc.poll() is None:
                if ctx.cancel_requested():
                    proc.terminate()
                    try:
                        proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    ctx.log("Download cancelled; partial files were kept so it can resume.")
                    raise Cancelled()
                done = self._dir_bytes()
                if total:
                    ctx.progress(min(0.99, done / total),
                                 f"Downloading {done / 1024 ** 3:.2f} / {total / 1024 ** 3:.2f} GB")
                else:
                    ctx.progress(None, f"Downloading… {done / 1024 ** 3:.2f} GB so far")
                time.sleep(1.0)
        finally:
            self._download_proc = None
            reader.join(timeout=2)
        if proc.returncode != 0:
            detail = " ".join(tail[-3:])[:300]
            raise AppError("The model download failed.",
                           hint=f"Check your internet connection and free disk space, then retry (the download resumes). {detail}")
        ctx.stage("processing_audio", "Verifying downloaded files")
        files = []
        for f in remote.get("files", []):
            p = self.model_dir / f["name"]
            files.append({"name": f["name"], "size": f["size"] or (p.stat().st_size if p.exists() else 0)})
        if not remote.get("reachable"):
            files = [{"name": str(p.relative_to(self.model_dir)), "size": p.stat().st_size}
                     for p in self.model_dir.rglob("*") if p.is_file() and ".cache" not in p.parts]
        missing = [f["name"] for f in files if not (self.model_dir / f["name"]).exists()]
        wrong = [f["name"] for f in files if (self.model_dir / f["name"]).exists() and f["size"]
                 and (self.model_dir / f["name"]).stat().st_size != f["size"]]
        if missing or wrong:
            raise AppError("The downloaded files failed verification.",
                           hint=f"Missing: {missing[:3]} Wrong size: {wrong[:3]}. Retry the download.")
        if not (self.model_dir / "config.json").exists():
            raise AppError("The download finished but config.json is missing.", hint="Retry the download.")
        jsonio.write_json_atomic(self.model_dir / ".vcs-manifest.json", {
            "complete": True, "repo_id": MODEL_ID, "revision": remote.get("revision"), "files": files,
            "downloaded_at": utcnow_iso(), "size_verified": bool(remote.get("reachable")),
        })
        ctx.log("Download verified.")
        ctx.set_result(installed=True)

    # ------------------------------------------------------------------ load / unload
    def _require_installed(self) -> None:
        if not self.installed():
            raise ModelNotReady("VoxCPM2 is not downloaded.", hint="Open Models and press Download.")

    def ensure_loaded(self, log: Any = None, lora_checkpoint: str | None = None) -> dict[str, Any]:
        """Load the model once and reuse it. Re-loads only when the requested LoRA changes."""
        self._refuse_in_lite_mode()
        if self.training_active():
            raise Conflict("A fine-tuning run is using the GPU.", hint="Wait for training to finish or stop it first.")
        with self._load_lock:
            want_lora = lora_checkpoint or None
            if self.engine.is_loaded() and (self._active_lora == want_lora or (want_lora is None and self._active_lora)):
                if want_lora is None and self._active_lora:
                    self.engine.set_lora_active(False)
                elif want_lora:
                    self.engine.set_lora_active(True)
                self.last_used = time.time()
                return self.engine.runtime_info()
            self._require_installed()
            self._check_memory_before_load()
            lora_dir = self._resolve_lora(want_lora) if want_lora else None
            settings: AppSettings = self.get_settings()
            self._state = "loading"
            self._load_error = None
            if log:
                log(f"Loading VoxCPM2 on device '{settings.runtime.device}'" + (f" with LoRA {want_lora}" if want_lora else ""))
            try:
                info = self.engine.load(LoadOptions(model_dir=self.model_dir, device=settings.runtime.device,
                                                     load_denoiser=settings.runtime.load_denoiser,
                                                     optimize=settings.runtime.optimize_cuda, lora_dir=lora_dir))
            except AppError as exc:
                self._state = "error"
                self._load_error = {"message": exc.message, "hint": exc.hint or ""}
                raise
            self._state = "loaded"
            self._active_lora = want_lora
            self._loaded_at = time.time()
            self.last_used = time.time()
            if log:
                log(f"Model loaded on {info.get('device')} ({info.get('dtype')}) in {info.get('load_seconds')} s")
            return info

    def _resolve_lora(self, name: str) -> Path:
        base = self.paths.checkpoints.resolve()
        cand = (base / name).resolve()
        if base not in cand.parents or not (cand / "lora_weights.safetensors").exists() and not (cand / "lora_weights.ckpt").exists():
            raise ValidationFailed("That LoRA checkpoint was not found.", hint="Choose one from Fine-tuning → Checkpoints.")
        return cand

    def _check_memory_before_load(self) -> None:
        det = hardware.probe_torch()
        if not det["installed"]:
            return
        import psutil

        avail_gb = psutil.virtual_memory().available / 1024 ** 3
        device = self.get_settings().runtime.device
        if device == "auto":
            device = "cuda" if det["cuda_available"] else "mps" if det["mps_available"] else "cpu"
        need = hardware.EST_MEMORY_GB.get(device.split(":")[0], 6.0)
        if device in ("mps", "cpu") and avail_gb < need * 0.7:
            raise AppError(
                f"Only {avail_gb:.1f} GB of memory is free; VoxCPM2 on {device.upper()} needs roughly {need:.0f} GB (estimate).",
                hint="Quit other apps (browsers, video editors) and try again.", code="insufficient_memory", status_code=507)

    def start_load_async(self) -> dict[str, Any]:
        self._require_installed()
        if self._state == "loading":
            raise Conflict("The model is already loading.")
        if self.engine.is_loaded():
            return self.status()
        threading.Thread(target=self._safe_load, daemon=True, name="vcs-model-load").start()
        self._state = "loading"
        return self.status()

    def _safe_load(self) -> None:
        try:
            self.ensure_loaded()
        except AppError:
            pass  # recorded in self._load_error and shown by the UI

    def unload(self, *, force: bool = False) -> dict[str, Any]:
        busy = self.jobs.has_active("tts") or self.jobs.has_active("scenes") or self.jobs.has_active("model_test")
        if busy and not force:
            raise Conflict("A generation is running.", hint="Cancel it or wait before unloading the model.")
        with self._load_lock:
            self.engine.unload()
            self._state = "unloaded"
            self._active_lora = None
            self._loaded_at = None
        return self.status()

    # ------------------------------------------------------------------ idle unload
    def start_idle_watcher(self) -> None:
        def loop() -> None:
            while not self._stop_idle.wait(30):
                minutes = self.get_settings().runtime.idle_unload_minutes
                idle = bool(minutes and self.engine.is_loaded() and self.last_used and not self.jobs.has_active())
                if idle and time.time() - self.last_used > minutes * 60:
                    try:
                        self.unload()
                    except AppError:
                        pass
        threading.Thread(target=loop, daemon=True, name="vcs-idle-unload").start()

    def stop(self) -> None:
        self._stop_idle.set()
        if self._download_proc and self._download_proc.poll() is None:
            self._download_proc.terminate()

    # ------------------------------------------------------------------ test inference
    def start_test(self) -> dict[str, Any]:
        self._require_installed()
        job = self.jobs.submit("model_test", "Test inference", {})
        return job.model_dump(mode="json")

    def _run_test(self, ctx: JobContext, request: dict[str, Any]) -> None:
        ctx.stage("loading_model", "Loading model")
        info = self.ensure_loaded(ctx.log)
        ctx.set_runtime(info)
        ctx.check_cancel()
        ctx.stage("generating", "Generating a test sentence")
        t0 = time.perf_counter()
        wav, sr = self.engine.synthesize(SynthRequest(text=TEST_SENTENCE, seed=1234))
        gen_s = time.perf_counter() - t0
        ctx.stage("processing_audio", "Verifying audio")
        out = self.paths.temp / "model-test.wav"
        audio.write_wav(out, wav, sr)
        meta = audio.verify_output(out)
        peak = float(np.max(np.abs(wav))) if wav.size else 0.0
        if peak < 1e-3:
            raise AppError("The model returned silent audio.", hint="Try reloading the model or choosing another device.")
        rtf = gen_s / meta.duration_s
        ctx.set_metrics(audio_duration_s=meta.duration_s, generation_s=gen_s)
        record = {"verified": True, "device": info.get("device"), "dtype": info.get("dtype"),
                  "sample_rate": sr, "audio_seconds": round(meta.duration_s, 2), "generation_seconds": round(gen_s, 2),
                  "realtime_factor": round(rtf, 3), "voxcpm_version": info.get("voxcpm_version"),
                  "verified_at": utcnow_iso()}
        jsonio.write_json_atomic(self.model_dir / ".vcs-verification.json", record)
        ctx.set_result(**record)
        ctx.log(f"Verified on {record['device']}: {meta.duration_s:.2f}s of audio in {gen_s:.2f}s (RTF {rtf:.2f})")

    def delete_installation(self) -> None:
        """Remove the downloaded model folder (explicit user action only)."""
        if self.engine.is_loaded():
            raise Conflict("Unload the model first.")
        if self.jobs.has_active("model_download"):
            raise Conflict("A download is running.")
        base = self.paths.models.resolve()
        target = self.model_dir.resolve()
        if base not in target.parents:
            raise ValidationFailed("Refusing to delete outside the model directory.")
        shutil.rmtree(target, ignore_errors=True)
        target.mkdir(parents=True, exist_ok=True)


def _drain(proc: subprocess.Popen[str], tail: list[str]) -> None:
    if proc.stdout is None:
        return
    for line in proc.stdout:
        line = line.strip()
        if line:
            tail.append(line[-300:])
            del tail[:-20]


def _clean_env() -> dict[str, str]:
    import os

    env = dict(os.environ)
    env.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    env.setdefault("PYTHONUNBUFFERED", "1")
    return env
