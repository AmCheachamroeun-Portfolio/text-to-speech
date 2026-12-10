"""The common speech engine interface: identity, availability, capabilities, voice selection, generation, progress,
cancellation, errors and audio output metadata."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from ...core.errors import ValidationFailed
from ...schemas import GenerationParams
from ..jobs import JobContext

# Availability states the UI can tell apart.
AVAILABLE = "available"
DISABLED = "disabled"                    # switched off by the start mode (Lite)
DEPS_MISSING = "deps_missing"            # optional libraries are not installed
MODEL_MISSING = "model_missing"          # libraries are there, model files are not
INIT_FAILED = "init_failed"              # loading was attempted and failed
OFFLINE = "offline"                      # online engine: no internet connection
SERVICE_UNAVAILABLE = "service_unavailable"   # online engine: the service refused or failed


@dataclass
class Availability:
    state: str
    message: str = ""
    hint: str | None = None
    connection: str | None = None        # online engines only: "unknown" | "ok" | "offline" | "service_unavailable"
    checked_at: str | None = None

    @property
    def usable(self) -> bool:
        """Whether a generation may be attempted (an online failure is worth retrying, a missing install is not)."""
        return self.state in (AVAILABLE, OFFLINE, SERVICE_UNAVAILABLE, INIT_FAILED)


@dataclass
class VoiceSelection:
    """A validated voice, ready to speak with."""
    voice_id: str                        # stable identity, used to detect mixed voices
    label: str                           # shown to people
    settings: dict[str, Any] = field(default_factory=dict)   # recorded next to the audio it produced
    data: Any = None                     # engine private


@dataclass
class Clip:
    data: np.ndarray                     # (frames, 1) float32 at ``sr``
    sr: int
    source: bytes | None = None          # the engine's own output file, when it is not raw samples (kept as is)
    source_ext: str = ""


class Speaker(ABC):
    """One generation run: speaks the segments of a script, in order."""

    def __init__(self) -> None:
        self.warnings: list[str] = []

    @abstractmethod
    def speak(self, text: str, index: int, ctx: JobContext) -> Clip: ...

    def accepted(self, index: int, segment_file: Path, ctx: JobContext) -> None:
        """Called after segment ``index`` passed the checks and was written to ``segment_file``."""
        return None


class SpeechEngine(ABC):
    id: str
    label: str
    summary: str
    traits: tuple[str, ...] = ()
    capabilities: dict[str, bool] = {}

    # ---- identity and availability
    @abstractmethod
    def availability(self, *, probe: bool = False) -> Availability:
        """Current state. ``probe=True`` may contact an online service; it never loads or downloads a model."""

    def audio_name(self) -> str:
        """Name recorded on the audio this engine produces."""
        return self.id

    def is_synthetic(self) -> bool:
        """True only for test doubles, whose output is not real speech."""
        return False

    def describe(self, *, probe: bool = False) -> dict[str, Any]:
        return {"id": self.id, "label": self.label, "summary": self.summary, "traits": list(self.traits),
                "capabilities": dict(self.capabilities), "availability": asdict(self.availability(probe=probe))}

    # ---- settings and voices
    def parse_settings(self, raw: dict[str, Any] | None) -> dict[str, Any]:
        """Validate this engine's own settings. Engines without any reject unexpected values."""
        if raw:
            raise ValidationFailed(f"{self.label} does not take those engine settings.",
                                   hint="Send the settings of the selected engine only.")
        return {}

    def default_settings(self, language: str) -> dict[str, Any]:
        return self.parse_settings({})

    def run_params(self, params: GenerationParams) -> GenerationParams:
        """The generation options this engine may see (settings of other engines are removed)."""
        return params

    @abstractmethod
    def voice_identity(self, params: GenerationParams, settings: dict[str, Any]) -> tuple[str, str]:
        """(voice id, label) that these inputs would produce. Never raises, never validates."""

    @abstractmethod
    def select_voice(self, params: GenerationParams, settings: dict[str, Any]) -> VoiceSelection:
        """Validate the chosen voice, with a clear error when it cannot be used."""

    # ---- generation
    @abstractmethod
    def ensure_ready(self) -> None:
        """Fail early, before a job is queued, when this engine cannot run at all."""

    def prepare(self, ctx: JobContext, params: GenerationParams) -> dict[str, Any]:
        """Inside the job: load whatever is needed. Returns runtime facts for the job record."""
        return {"engine": self.audio_name()}

    @abstractmethod
    def speaker(self, params: GenerationParams, voice: VoiceSelection, *, segments: int) -> Speaker: ...

    # ---- cache invalidation
    @abstractmethod
    def signature(self, params: GenerationParams, settings: dict[str, Any], cache: dict[str, Any]) -> dict[str, Any]:
        """Everything about this engine that shapes the audio (the text is added by the caller)."""


class EngineRegistry:
    def __init__(self, engines: list[SpeechEngine]) -> None:
        self._engines = {e.id: e for e in engines}

    def get(self, engine_id: str) -> SpeechEngine:
        engine = self._engines.get(engine_id)
        if engine is None:
            raise ValidationFailed(f"Unknown speech engine \"{engine_id}\".",
                                   hint=f"Choose one of: {', '.join(self._engines)}.", code="unknown_engine")
        return engine

    def all(self) -> list[SpeechEngine]:
        return list(self._engines.values())

    def __contains__(self, engine_id: str) -> bool:
        return engine_id in self._engines
