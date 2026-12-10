"""User settings (persisted to ``storage/settings.json``) and resolved storage paths."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from . import jsonio
from .errors import ValidationFailed
from .jsonio import CorruptMetadata

SCHEMA_VERSION = 1

GenerationMode = Literal["standard", "voice_design", "clone", "clone_hifi"]


class GenerationDefaults(BaseModel):
    model_config = ConfigDict(extra="ignore")
    mode: GenerationMode = "standard"
    cfg_value: float = Field(2.0, ge=0.5, le=5.0)
    inference_timesteps: int = Field(10, ge=1, le=60)
    seed: int | None = None
    normalize_text: bool = False
    denoise_reference: bool = False
    retry_badcase: bool = True
    lock_voice: bool = True
    pause_sentence_ms: int = Field(250, ge=0, le=5000)
    pause_clause_ms: int = Field(120, ge=0, le=5000)
    pause_paragraph_ms: int = Field(450, ge=0, le=10000)
    scene_pause_ms: int = Field(600, ge=0, le=20000)
    post_speed: float = Field(1.0, ge=0.5, le=2.0)  # FFmpeg tempo, NOT a native model control


class Directories(BaseModel):
    """Absolute paths; ``None`` means "use the default under the project root"."""
    model_config = ConfigDict(extra="ignore")
    models_dir: str | None = None
    profiles_dir: str | None = None
    datasets_dir: str | None = None
    generated_dir: str | None = None
    projects_dir: str | None = None
    exports_dir: str | None = None
    temp_dir: str | None = None


class RuntimePrefs(BaseModel):
    model_config = ConfigDict(extra="ignore")
    device: Literal["auto", "cuda", "mps", "cpu"] = "auto"
    load_denoiser: bool = False
    optimize_cuda: bool = True
    idle_unload_minutes: int = Field(0, ge=0, le=1440)
    min_free_disk_gb: float = Field(10.0, ge=0, le=2000)
    allow_unverified_training: bool = False


class AppSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")
    schema_version: int = SCHEMA_VERSION
    app_language: Literal["en", "km"] = "en"
    theme: Literal["system", "light", "dark"] = "system"
    default_profile_id: str | None = None
    default_audio_format: Literal["wav", "mp3"] = "wav"
    default_quality: Literal["standard", "high"] = "standard"
    generation: GenerationDefaults = Field(default_factory=GenerationDefaults)
    directories: Directories = Field(default_factory=Directories)
    runtime: RuntimePrefs = Field(default_factory=RuntimePrefs)
    temp_cleanup_hours: int = Field(24, ge=0, le=24 * 365)
    remotion_fps: int = Field(30, ge=1, le=120)


@dataclass(frozen=True)
class Paths:
    root: Path
    storage: Path
    models: Path
    checkpoints: Path
    model_dir: Path
    profiles: Path
    datasets: Path
    generated: Path
    projects: Path
    jobs: Path
    editor: Path
    exports: Path
    temp: Path
    settings_file: Path
    locks: Path

    def managed_roots(self) -> list[Path]:
        return [self.storage, self.models, self.profiles, self.datasets, self.generated,
                self.projects, self.jobs, self.editor, self.exports, self.temp]

    def ensure(self) -> None:
        for p in (self.storage, self.models, self.checkpoints, self.model_dir, self.profiles, self.datasets,
                  self.generated, self.projects, self.jobs, self.editor, self.exports, self.temp, self.locks):
            p.mkdir(parents=True, exist_ok=True)


def app_mode() -> str:
    """How the app was started: "lite" (never load local AI libraries), "full", or "auto" (use what is installed)."""
    mode = os.environ.get("VCS_MODE", "").strip().lower()
    return mode if mode in ("lite", "full") else "auto"


def project_root() -> Path:
    env = os.environ.get("VCS_ROOT")
    return Path(env).expanduser().resolve() if env else Path(__file__).resolve().parents[3]


def resolve_paths(root: Path, settings: AppSettings | None = None) -> Paths:
    root = root.resolve()
    storage = Path(os.environ.get("VCS_STORAGE") or root / "storage").expanduser().resolve()
    d = settings.directories if settings else Directories()

    def pick(custom: str | None, default: Path) -> Path:
        return Path(custom).expanduser().resolve() if custom else default.resolve()

    models = pick(d.models_dir, root / "models")
    return Paths(
        root=root,
        storage=storage,
        models=models,
        checkpoints=models / "checkpoints",
        model_dir=models / "voxcpm2",
        profiles=pick(d.profiles_dir, storage / "voice-profiles"),
        datasets=pick(d.datasets_dir, storage / "datasets"),
        generated=pick(d.generated_dir, storage / "generated"),
        projects=pick(d.projects_dir, storage / "projects"),
        jobs=storage / "jobs",
        editor=storage / "editor",
        exports=pick(d.exports_dir, root / "exports"),
        temp=pick(d.temp_dir, storage / "temporary"),
        settings_file=storage / "settings.json",
        locks=storage / ".locks",
    )


def validate_directories(d: Directories) -> None:
    """Reject directory settings that are relative, unwritable, or are system locations."""
    system_dirs = [Path(p) for p in ("/etc", "/usr", "/bin", "/sbin", "/System", "/Library", "/dev", "/proc",
                                      "/sys", "/boot", "/lib", "/opt/homebrew/bin")]
    for field, value in d.model_dump().items():
        if not value:
            continue
        p = Path(value).expanduser()
        if not p.is_absolute():
            raise ValidationFailed(f"{field}: path must be absolute.", hint="Use a full path such as /Users/you/voice-data.")
        rp = p.resolve()
        if rp == Path(rp.anchor) or any(rp == s or s in rp.parents for s in system_dirs):
            raise ValidationFailed(f"{field}: refusing to use a system directory.",
                                   hint="Pick a folder inside your home directory.")
        try:
            rp.mkdir(parents=True, exist_ok=True)
            probe = rp / ".write-test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
        except OSError as exc:
            raise ValidationFailed(f"{field}: folder is not writable ({exc.strerror}).",
                                   hint="Choose a folder you have permission to write to.") from exc


class SettingsStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.load_problem: str | None = None

    def load(self) -> AppSettings:
        try:
            s = jsonio.read_model(self.path, AppSettings)
            self.load_problem = None
            return s
        except FileNotFoundError:
            return AppSettings()
        except CorruptMetadata as exc:
            # Keep the damaged file for the user, fall back to defaults, and report it.
            self.load_problem = exc.reason
            backup = self.path.with_suffix(".json.corrupt")
            try:
                os.replace(self.path, backup)
            except OSError:
                pass
            return AppSettings()

    def save(self, settings: AppSettings) -> None:
        jsonio.write_json_atomic(self.path, settings)
