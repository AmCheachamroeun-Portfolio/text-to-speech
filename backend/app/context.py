"""Application context: builds and owns every service. Created once at startup."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path

from .core import jsonio
from .core.settings import AppSettings, Paths, SettingsStore, project_root, resolve_paths
from .services.datasets import DatasetService
from .services.editor import EditorService
from .services.engine import Engine, VoxCPMEngine
from .services.exports import ExportService
from .services.generation import GenerationService
from .services.history import HistoryService
from .services.jobs import JobManager
from .services.model_manager import ModelManager
from .services.narration import NarrationService
from .services.profiles import ProfileService
from .services.projects import ProjectService
from .services.pronunciation import PronunciationStore
from .services.training import TrainingService
from .services.tts_engines import EngineRegistry
from .services.tts_engines.edge import EdgeSpeechEngine
from .services.tts_engines.edge_client import EdgeClient
from .services.tts_engines.voxcpm import VoxCPMSpeechEngine

# No telemetry from any dependency.
for _k, _v in {"HF_HUB_DISABLE_TELEMETRY": "1", "DO_NOT_TRACK": "1", "GRADIO_ANALYTICS_ENABLED": "False",
               "ANONYMIZED_TELEMETRY": "False"}.items():
    os.environ.setdefault(_k, _v)


@dataclass
class AppContext:
    paths: Paths
    settings_store: SettingsStore
    settings: AppSettings
    engine: Engine                    # the VoxCPM2 model runtime
    engines: EngineRegistry           # every selectable speech engine
    jobs: JobManager
    models: ModelManager
    profiles: ProfileService
    editor: EditorService
    pronunciation: PronunciationStore
    generation: GenerationService
    projects: ProjectService
    narration: NarrationService
    history: HistoryService
    exports: ExportService
    datasets: DatasetService
    training: TrainingService
    settings_problem: str | None = None

    def get_settings(self) -> AppSettings:
        return self.settings

    def update_settings(self, new: AppSettings) -> None:
        self.settings_store.save(new)
        self.settings = new
        # services read settings through get_settings(), so most changes apply immediately

    def shutdown(self) -> None:
        self.models.stop()
        self.jobs.shutdown()
        try:
            self.engine.unload()
        except Exception:  # noqa: BLE001
            pass


def cleanup_temp(temp: Path, max_age_hours: int) -> int:
    """Delete old files inside the temp directory only. Returns the number removed."""
    if max_age_hours <= 0 or not temp.exists():
        return 0
    cutoff = time.time() - max_age_hours * 3600
    removed = 0
    for f in temp.rglob("*"):
        try:
            if f.is_file() and not f.name.startswith(".gitkeep") and f.stat().st_mtime < cutoff:
                f.unlink()
                removed += 1
        except OSError:
            continue
    return removed


def build_context(root: Path | None = None, engine: Engine | None = None,
                  edge_client: EdgeClient | None = None) -> AppContext:
    root = (root or project_root()).resolve()
    base = resolve_paths(root)
    store = SettingsStore(base.settings_file)
    base.storage.mkdir(parents=True, exist_ok=True)
    settings = store.load()
    paths = resolve_paths(root, settings)
    paths.ensure()
    jsonio.configure_lock_dir(paths.locks)
    cleanup_temp(paths.temp, settings.temp_cleanup_hours)

    eng: Engine = engine or VoxCPMEngine()
    holder: dict[str, AppContext] = {}

    def get_settings() -> AppSettings:
        return holder["ctx"].settings

    jobs = JobManager(paths.jobs)
    models = ModelManager(paths, get_settings, eng, jobs)
    profiles = ProfileService(paths.profiles, paths.temp)
    editor = EditorService(paths.editor, paths.temp)
    pronunciation = PronunciationStore(paths.storage / "pronunciation.json")
    engines = EngineRegistry([
        VoxCPMSpeechEngine(eng, models, profiles),
        EdgeSpeechEngine(edge_client or EdgeClient(), paths.storage / "engines", paths.temp),
    ])
    generation = GenerationService(paths, get_settings, eng, models, profiles, pronunciation, jobs, engines)
    projects = ProjectService(paths, get_settings, generation, pronunciation, jobs)
    narration = NarrationService(paths, get_settings, generation, pronunciation, jobs, projects)
    history = HistoryService(generation, projects)
    exports = ExportService(paths)
    datasets = DatasetService(paths.datasets)
    training = TrainingService(paths, get_settings, datasets, jobs, unload_model=lambda: models.unload(force=True),
                               model_loaded=eng.is_loaded)
    models.training_active = lambda: training.is_running
    ctx = AppContext(paths, store, settings, eng, engines, jobs, models, profiles, editor, pronunciation, generation, projects,
                     narration, history, exports, datasets, training, settings_problem=store.load_problem)
    holder["ctx"] = ctx
    models.start_idle_watcher()
    return ctx
