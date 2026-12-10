"""Optional LoRA fine-tuning via the *official* VoxCPM training script.

Nothing here implements training. It prepares the manifest/config the official script expects, runs
``scripts/train_voxcpm_finetune.py`` from the pinned official repository as a subprocess, and reports the
script's real log lines (loss, step, learning rate). The pretrained model folder is only ever read.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from ..core import jsonio
from ..core.errors import AppError, Conflict, NotFound, ValidationFailed
from ..core.safe import new_id, require_id, safe_join, utcnow_iso
from ..core.settings import Paths, app_mode
from ..schemas import TrainingConfig
from . import hardware
from .datasets import DatasetService
from .jobs import JobManager

_STEP_RE = re.compile(r"^\[(?P<split>train|val)\] step (?P<step>\d+): (?P<rest>.*)$")
_METRIC_RE = re.compile(r"([\w/]+): (-?\d+(?:\.\d+)?(?:e[-+]?\d+)?)")
TRAIN_TAG = "2.0.3"


def _yaml_scalar(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    return json.dumps(str(v), ensure_ascii=False)   # JSON strings are valid YAML scalars


def dump_yaml(data: dict[str, Any], indent: int = 0) -> str:
    pad = "  " * indent
    out: list[str] = []
    for k, v in data.items():
        if isinstance(v, dict):
            out.append(f"{pad}{k}:")
            out.append(dump_yaml(v, indent + 1))
        else:
            out.append(f"{pad}{k}: {_yaml_scalar(v)}")
    return "\n".join(out)


class TrainingService:
    def __init__(self, paths: Paths, get_settings: Any, datasets: DatasetService, jobs: JobManager,
                 unload_model: Any, model_loaded: Any) -> None:
        self.paths = paths
        self.get_settings = get_settings
        self.datasets = datasets
        self.jobs = jobs
        self._unload_model = unload_model
        self._model_loaded = model_loaded
        self._proc: subprocess.Popen[str] | None = None
        self._run_id: str | None = None
        self._lock = threading.RLock()
        self._tail: list[str] = []
        self._recover()

    # ------------------------------------------------------------------ capability
    @property
    def script_path(self) -> Path:
        return self.paths.root / "vendor" / "VoxCPM" / "scripts" / "train_voxcpm_finetune.py"

    def capability(self) -> dict[str, Any]:
        hw = hardware.probe_torch()
        reasons: list[str] = []
        experimental = False
        if app_mode() == "lite":
            reasons.append("Fine-tuning belongs to VoxCPM2, which is turned off in Lite mode. Restart with ./start.sh --full.")
        elif not hw["installed"]:
            reasons.append("PyTorch is not installed (run ./start.sh --full).")
        if hw["installed"] and not hw["cuda_available"]:
            if self.get_settings().runtime.allow_unverified_training:
                experimental = True   # user explicitly opted in; the official docs only list CUDA
            else:
                reasons.append("The official VoxCPM fine-tuning guide lists CUDA 12+ GPUs (about 20 GB VRAM for VoxCPM2 LoRA). "
                               "No CUDA GPU was found, so training is disabled here. You can still prepare datasets and "
                               "manifests and train on a CUDA machine.")
        if not self.script_path.exists():
            reasons.append("The official training script is not installed. Run scripts/fetch-training-scripts.sh.")
        missing = [m for m in ("argbind", "tensorboardX", "transformers", "safetensors") if importlib.util.find_spec(m) is None]
        if missing and hw["installed"]:
            reasons.append(f"Missing Python packages for the official trainer: {', '.join(missing)}.")
        supported = not reasons
        return {"supported": supported, "experimental": experimental and supported, "reasons": reasons,
                "script_found": self.script_path.exists(), "pinned_tag": TRAIN_TAG,
                "cuda_available": hw["cuda_available"], "official_vram_note": "about 20 GB VRAM for VoxCPM2 LoRA (official figure)",
                "supports_resume": True, "supports_full_finetune": False,
                "note": "Full fine-tuning is supported by VoxCPM but needs about 40 GB VRAM, so only LoRA is exposed here."}

    # ------------------------------------------------------------------ runs on disk
    def run_dir(self, run_id: str) -> Path:
        return safe_join(self.paths.checkpoints, require_id(run_id))

    def _save(self, run: dict[str, Any]) -> None:
        jsonio.write_json_atomic(self.run_dir(run["id"]) / "run.json", run)

    def get_run(self, run_id: str) -> dict[str, Any]:
        try:
            run = jsonio.read_json(self.run_dir(run_id) / "run.json")
        except FileNotFoundError as exc:
            raise NotFound("Training run not found.") from exc
        except jsonio.CorruptMetadata as exc:
            raise NotFound("This run's metadata is damaged.", hint=exc.reason) from exc
        run["checkpoints"] = self._checkpoints(run["id"])
        return run

    def list_runs(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if self.paths.checkpoints.exists():
            for d in sorted(self.paths.checkpoints.iterdir()):
                if d.is_dir() and (d / "run.json").exists():
                    try:
                        out.append(self.get_run(d.name))
                    except AppError:
                        continue
        out.sort(key=lambda r: r.get("created_at", ""), reverse=True)
        return out

    def _checkpoints(self, run_id: str) -> list[dict[str, Any]]:
        d = self.run_dir(run_id)
        cps = []
        for c in sorted(d.glob("step_*")):
            if c.is_dir() and ((c / "lora_weights.safetensors").exists() or (c / "lora_weights.ckpt").exists()):
                size = sum(f.stat().st_size for f in c.rglob("*") if f.is_file())
                cps.append({"name": f"{run_id}/{c.name}", "step": int(c.name.split("_")[-1] or 0), "size_bytes": size})
        return cps

    def all_checkpoints(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for run in self.list_runs():
            out += [{**cp, "run_id": run["id"], "run_name": run["name"]} for cp in run["checkpoints"]]
        return out

    def _recover(self) -> None:
        for run in self.list_runs():
            if run.get("status") == "running":
                run["status"] = "interrupted"
                run["error"] = "The app was closed while training was running. Resume to continue from the last checkpoint."
                self._save({k: v for k, v in run.items() if k != "checkpoints"})

    @property
    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    # ------------------------------------------------------------------ start / stop
    def start(self, cfg: TrainingConfig, *, unload_inference_model: bool = False) -> dict[str, Any]:
        cap = self.capability()
        if not cap["supported"]:
            raise AppError("Training is not available on this computer.", hint=" ".join(cap["reasons"]), code="training_unsupported",
                           status_code=409)
        with self._lock:
            if self.is_running:
                raise Conflict("A training run is already in progress.")
            if self.jobs.has_active("tts") or self.jobs.has_active("scenes") or self.jobs.has_active("model_test"):
                raise Conflict("A generation is running.", hint="Wait for it to finish before training.")
            if self._model_loaded():
                if not unload_inference_model:
                    raise Conflict("The speech model is loaded and would compete for memory.",
                                   hint="Confirm unloading it, then start training.", code="model_loaded")
                self._unload_model()
            ds = self.datasets.get(cfg.dataset_id)
            manifests = self.datasets.prepare_manifests(ds.id, val_fraction=cfg.val_fraction)
            run_id = cfg.resume_from or new_id("run")
            resume = bool(cfg.resume_from)
            rdir = self.run_dir(run_id)
            if resume and not (rdir / "run.json").exists():
                raise NotFound("The run to resume was not found.")
            rdir.mkdir(parents=True, exist_ok=True)
            ddir = self.datasets.dir(ds.id)
            model_dir = self.paths.model_dir
            if not (model_dir / "config.json").exists():
                raise ValidationFailed("VoxCPM2 is not downloaded.", hint="Download the base model in Models first.")
            conf: dict[str, Any] = {
                "pretrained_path": str(model_dir), "train_manifest": str(ddir / manifests["train_manifest"]),
                "sample_rate": 16000, "out_sample_rate": 48000, "batch_size": cfg.batch_size,
                "grad_accum_steps": cfg.grad_accum_steps, "num_workers": 2, "preprocessing_num_workers": 2,
                "num_iters": cfg.num_iters, "log_interval": cfg.log_interval,
                "valid_interval": cfg.save_interval, "save_interval": cfg.save_interval,
                "learning_rate": cfg.learning_rate, "weight_decay": 0.01, "warmup_steps": cfg.warmup_steps,
                "max_steps": cfg.num_iters, "max_batch_tokens": 8192, "max_grad_norm": 1.0,
                "save_path": str(rdir), "tensorboard": str(rdir / "logs"),
                "lambdas": {"loss/diff": 1.0, "loss/stop": 1.0},
                "lora": {"enable_lm": True, "enable_dit": True, "enable_proj": False, "r": cfg.lora_rank,
                         "alpha": cfg.lora_alpha, "dropout": cfg.lora_dropout},
            }
            if manifests["val_manifest"]:
                conf["val_manifest"] = str(ddir / manifests["val_manifest"])
            (rdir / "config.yaml").write_text(dump_yaml(conf) + "\n", encoding="utf-8")
            prev = jsonio.read_json(rdir / "run.json") if resume else {}
            run = {**prev, "id": run_id, "name": cfg.name, "dataset_id": ds.id, "dataset_name": ds.name,
                   "status": "running", "method": "lora", "config": cfg.model_dump(mode="json"),
                   "created_at": prev.get("created_at") or utcnow_iso(), "started_at": utcnow_iso(), "finished_at": None,
                   "max_steps": cfg.num_iters, "step": prev.get("step", 0), "metrics": prev.get("metrics", []),
                   "error": None, "device": "cuda" if hardware.probe_torch()["cuda_available"] else "unverified",
                   "train_samples": manifests["train_samples"], "train_seconds": manifests["train_seconds"],
                   "resumed": resume}
            self._save(run)
            env = dict(os.environ)
            env.update({"PYTHONUNBUFFERED": "1", "TOKENIZERS_PARALLELISM": "false", "HF_HUB_DISABLE_TELEMETRY": "1"})
            cmd = [sys.executable, str(self.script_path), "--config_path", str(rdir / "config.yaml")]
            logf = open(rdir / "stdout.log", "a", encoding="utf-8")  # noqa: SIM115 - closed by the monitor thread
            self._proc = subprocess.Popen(cmd, cwd=str(self.script_path.parents[1]), env=env, stdout=subprocess.PIPE,
                                          stderr=subprocess.STDOUT, text=True, bufsize=1,
                                          start_new_session=(os.name != "nt"))
            self._run_id = run_id
            self._tail = []
            threading.Thread(target=self._monitor, args=(run_id, self._proc, logf), daemon=True, name="vcs-train-monitor").start()
            return self.get_run(run_id)

    def _monitor(self, run_id: str, proc: subprocess.Popen[str], logf: Any) -> None:
        run = jsonio.read_json(self.run_dir(run_id) / "run.json")
        last_save = 0.0
        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                line = line.rstrip("\n")
                logf.write(line + "\n")
                logf.flush()
                self._tail.append(line[-400:])
                del self._tail[:-400]
                m = _STEP_RE.match(line.strip())
                if m:
                    step = int(m["step"])
                    metrics = {k: float(v) for k, v in _METRIC_RE.findall(m["rest"]) if k != "log"}
                    run["step"] = max(run.get("step", 0), step) if m["split"] == "train" else run.get("step", 0)
                    entry = {"split": m["split"], "step": step, **metrics, "t": round(time.time(), 1)}
                    run["metrics"] = (run.get("metrics", []) + [entry])[-2000:]
                if time.time() - last_save > 2:
                    last_save = time.time()
                    jsonio.write_json_atomic(self.run_dir(run_id) / "run.json", run)
        finally:
            code = proc.wait()
            logf.close()
            run = jsonio.read_json(self.run_dir(run_id) / "run.json") | {k: run[k] for k in ("step", "metrics")}
            stopped = run.get("stop_requested")
            if code == 0 and not stopped:
                run["status"] = "completed"
            elif stopped:
                run["status"] = "stopped"
            else:
                run["status"] = "failed"
                run["error"] = f"The training process exited with code {code}. See the log for details."
            run["finished_at"] = utcnow_iso()
            jsonio.write_json_atomic(self.run_dir(run_id) / "run.json", run)
            with self._lock:
                self._proc = None

    def stop(self) -> dict[str, Any]:
        """Ask the official script to stop. Its SIGINT/SIGTERM handler saves a checkpoint first."""
        with self._lock:
            if not self.is_running or self._run_id is None:
                raise Conflict("No training run is active.")
            run = jsonio.read_json(self.run_dir(self._run_id) / "run.json")
            run["stop_requested"] = True
            jsonio.write_json_atomic(self.run_dir(self._run_id) / "run.json", run)
            try:
                if os.name == "nt":
                    self._proc.terminate()  # type: ignore[union-attr]
                else:
                    os.killpg(os.getpgid(self._proc.pid), signal.SIGINT)  # type: ignore[union-attr]
            except (ProcessLookupError, PermissionError):
                pass
            return self.get_run(self._run_id)

    def logs(self, run_id: str, tail: int = 200) -> dict[str, Any]:
        run = self.get_run(run_id)
        lines: list[str] = []
        if self._run_id == run_id and self.is_running:
            lines = self._tail[-tail:]
        else:
            f = self.run_dir(run_id) / "stdout.log"
            if f.exists():
                lines = f.read_text(encoding="utf-8", errors="replace").splitlines()[-tail:]
        return {"run": run, "lines": lines, "running": self._run_id == run_id and self.is_running}

    def delete_run(self, run_id: str) -> None:
        if self.is_running and self._run_id == run_id:
            raise Conflict("Stop the run before deleting it.")
        import shutil
        d = self.run_dir(run_id)
        if not d.exists():
            raise NotFound("Training run not found.")
        shutil.rmtree(d)
