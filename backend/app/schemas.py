"""Pydantic models for persisted metadata (JSON on disk) and for API payloads."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .core.settings import GenerationMode

SCHEMA_VERSION = 1

TimingAccuracy = Literal["measured-segment", "measured-scene", "estimated", "manual"]
JobStatus = Literal["queued", "preparing", "loading_model", "generating", "processing_audio",
                    "completed", "failed", "cancelled", "interrupted"]
JobKind = Literal["tts", "scenes", "model_download", "model_test"]
Language = Literal["km", "en", "mixed", "other"]


class Base(BaseModel):
    model_config = ConfigDict(extra="ignore")


# ---------------------------------------------------------------- voice profiles
class ReferenceTake(Base):
    id: str
    filename: str                 # processed file used by the model (inside the profile folder)
    original_filename: str        # untouched original upload (preserved)
    source_name: str = ""
    duration_s: float
    sample_rate: int
    channels: int = 1
    transcript: str = ""
    created_at: str


class VoiceProfile(Base):
    schema_version: int = SCHEMA_VERSION
    id: str
    name: str
    description: str = ""
    language: Language = "mixed"
    references: list[ReferenceTake] = Field(default_factory=list)
    active_reference_id: str | None = None
    consent_confirmed: bool = False
    consent_confirmed_at: str | None = None
    sample_generation_id: str | None = None
    created_at: str
    updated_at: str


class ProfileCreate(Base):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field("", max_length=500)
    language: Language = "mixed"
    consent_confirmed: bool = False

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name must not be blank")
        return v


class ProfileUpdate(Base):
    name: str | None = Field(None, min_length=1, max_length=80)
    description: str | None = Field(None, max_length=500)
    language: Language | None = None
    active_reference_id: str | None = None


class TranscriptUpdate(Base):
    transcript: str = Field("", max_length=4000)


# ---------------------------------------------------------------- generation
class GenerationParams(Base):
    mode: GenerationMode = "standard"
    profile_id: str | None = None
    reference_id: str | None = None
    voice_description: str = Field("", max_length=300)   # native "voice design" prefix
    style_instruction: str = Field("", max_length=300)   # native style control prefix
    cfg_value: float = Field(2.0, ge=0.5, le=5.0)
    inference_timesteps: int = Field(10, ge=1, le=60)
    seed: int | None = Field(None, ge=0, le=2**31 - 1)
    normalize_text: bool = False
    denoise_reference: bool = False
    retry_badcase: bool = True
    lock_voice: bool = True
    use_pronunciation: bool = True
    pause_sentence_ms: int = Field(250, ge=0, le=5000)
    pause_clause_ms: int = Field(120, ge=0, le=5000)
    pause_paragraph_ms: int = Field(450, ge=0, le=10000)
    post_speed: float = Field(1.0, ge=0.5, le=2.0)
    output_format: Literal["wav", "mp3"] = "wav"
    lora_checkpoint: str | None = None


class TtsRequest(Base):
    text: str = Field(min_length=1, max_length=200_000)
    title: str = Field("", max_length=120)
    params: GenerationParams = Field(default_factory=GenerationParams)


class SegmentRecord(Base):
    index: int
    text: str                       # display text (never silently modified)
    spoken_text: str                # pronunciation-adjusted text actually sent to the model
    audio_file: str | None = None   # relative to the generation folder
    start_s: float = 0.0
    end_s: float = 0.0
    pause_after_s: float = 0.0
    kind: Literal["sentence", "clause", "paragraph", "forced"] = "sentence"


class SubtitleCue(Base):
    index: int
    start_s: float
    end_s: float
    text: str
    accuracy: TimingAccuracy = "measured-segment"


class GenerationMeta(Base):
    schema_version: int = SCHEMA_VERSION
    id: str
    title: str
    kind: Literal["tts", "scenes", "sample"] = "tts"
    status: Literal["pending", "completed", "failed", "cancelled", "interrupted"] = "pending"
    script: str                                    # original script, preserved verbatim
    spoken_script: str | None = None
    language: Language = "en"
    params: GenerationParams
    profile_id: str | None = None
    profile_name: str | None = None
    model_id: str = "openbmb/VoxCPM2"
    runtime: dict[str, Any] = Field(default_factory=dict)
    audio_file: str | None = None                   # relative to generation folder
    mp3_file: str | None = None
    duration_s: float | None = None
    sample_rate: int | None = None
    elapsed_s: float | None = None
    realtime_factor: float | None = None
    segments: list[SegmentRecord] = Field(default_factory=list)
    subtitles: list[SubtitleCue] = Field(default_factory=list)
    subtitle_accuracy: TimingAccuracy | None = None
    error: str | None = None
    job_id: str | None = None
    project_id: str | None = None
    created_at: str
    updated_at: str


class RenameRequest(Base):
    title: str = Field(min_length=1, max_length=120)


# ---------------------------------------------------------------- jobs
class JobRecord(Base):
    schema_version: int = SCHEMA_VERSION
    id: str
    kind: JobKind
    title: str = ""
    status: JobStatus = "queued"
    stage_label: str = ""
    progress: float | None = None        # 0..1, or None when the runtime exposes no real progress
    determinate: bool = False
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    elapsed_s: float | None = None
    audio_duration_s: float | None = None
    realtime_factor: float | None = None
    runtime: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    error_hint: str | None = None
    logs: list[str] = Field(default_factory=list)
    result: dict[str, Any] = Field(default_factory=dict)   # e.g. {"generation_id": "..."}
    request: dict[str, Any] = Field(default_factory=dict)  # kept so failed jobs can be retried
    cancel_requested: bool = False


# ---------------------------------------------------------------- projects / scenes
class Scene(Base):
    id: str
    order: int
    text: str
    title: str = ""
    profile_id: str | None = None          # None → project default
    style_instruction: str = ""
    audio_file: str | None = None           # relative to project folder
    duration_s: float | None = None
    status: Literal["empty", "stale", "ready", "failed"] = "empty"
    text_hash: str | None = None            # hash of inputs used for the current audio
    error: str | None = None
    segments: list[SegmentRecord] = Field(default_factory=list)
    generation_seconds: float | None = None
    pause_after_ms: int | None = None       # None → project default


class Project(Base):
    schema_version: int = SCHEMA_VERSION
    id: str
    name: str
    slug: str
    default_profile_id: str | None = None
    params: GenerationParams = Field(default_factory=GenerationParams)
    scene_pause_ms: int = 600
    fps: int = 30
    scenes: list[Scene] = Field(default_factory=list)
    narration_file: str | None = None
    narration_duration_s: float | None = None
    narration_scene_ids: list[str] = Field(default_factory=list)
    narration_signature: str | None = None
    subtitle_cues_manual: list[SubtitleCue] | None = None   # user-edited cues replace the derived ones
    created_at: str
    updated_at: str


class ProjectCreate(Base):
    name: str = Field(min_length=1, max_length=100)
    script: str = ""
    default_profile_id: str | None = None
    split: Literal["paragraphs", "lines", "headings", "none"] = "paragraphs"


class ProjectUpdate(Base):
    name: str | None = Field(None, min_length=1, max_length=100)
    default_profile_id: str | None = None
    scene_pause_ms: int | None = Field(None, ge=0, le=20000)
    fps: int | None = Field(None, ge=1, le=120)
    params: GenerationParams | None = None


class SceneInput(Base):
    id: str | None = None
    text: str = ""
    title: str = ""
    profile_id: str | None = None
    style_instruction: str = ""
    pause_after_ms: int | None = Field(None, ge=0, le=20000)


class ScenesReplace(Base):
    scenes: list[SceneInput]


class ScenesGenerateRequest(Base):
    scene_ids: list[str] | None = None      # None → every scene that is not ready
    force: bool = False                     # regenerate even if ready
    merge: bool = True


# ---------------------------------------------------------------- exports
class ExportRequest(Base):
    folder_name: str = Field("", max_length=80)       # sub-folder inside the export directory
    formats: list[Literal["wav", "mp3"]] = Field(default_factory=lambda: ["wav", "mp3"])
    include_subtitles: bool = True
    include_scenes: bool = True
    zip_package: bool = False
    fps: int | None = Field(None, ge=1, le=120)
    mp3_bitrate_kbps: int | None = Field(None, ge=64, le=320)


# ---------------------------------------------------------------- pronunciation
class PronunciationEntry(Base):
    written: str = Field(min_length=1, max_length=80)
    spoken: str = Field(max_length=160)
    case_sensitive: bool = False
    whole_word: bool = True
    enabled: bool = True


class PronunciationDictionary(Base):
    schema_version: int = SCHEMA_VERSION
    entries: list[PronunciationEntry] = Field(default_factory=list)


# ---------------------------------------------------------------- datasets / training
class DatasetSample(Base):
    id: str
    audio_file: str            # relative to dataset folder
    original_file: str
    transcript: str = ""
    duration_s: float
    sample_rate: int
    ref_sample_id: str | None = None
    issues: list[str] = Field(default_factory=list)


class Dataset(Base):
    schema_version: int = SCHEMA_VERSION
    id: str
    name: str
    description: str = ""
    consent_confirmed: bool = False
    samples: list[DatasetSample] = Field(default_factory=list)
    created_at: str
    updated_at: str


class DatasetCreate(Base):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field("", max_length=500)
    consent_confirmed: bool = False


class SampleUpdate(Base):
    transcript: str = Field("", max_length=4000)
    ref_sample_id: str | None = None


class TrainingConfig(Base):
    dataset_id: str
    name: str = Field("lora-run", min_length=1, max_length=60)
    method: Literal["lora"] = "lora"
    learning_rate: float = Field(1e-4, gt=0, le=1e-2)
    num_iters: int = Field(1000, ge=10, le=200_000)
    batch_size: int = Field(2, ge=1, le=64)
    grad_accum_steps: int = Field(8, ge=1, le=256)
    warmup_steps: int = Field(100, ge=0, le=10_000)
    save_interval: int = Field(500, ge=10, le=50_000)
    log_interval: int = Field(10, ge=1, le=1000)
    lora_rank: int = Field(32, ge=1, le=256)
    lora_alpha: int = Field(32, ge=1, le=512)
    lora_dropout: float = Field(0.0, ge=0.0, le=0.5)
    val_fraction: float = Field(0.0, ge=0.0, le=0.3)
    resume_from: str | None = None


class ApiError(Base):
    code: str
    message: str
    hint: str | None = None
