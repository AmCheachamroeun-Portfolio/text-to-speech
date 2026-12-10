"""VoxCPM2: local inference and personal voice cloning, wrapped as a :class:`SpeechEngine`.

The model runtime itself stays in ``services/engine.py``; model files stay with ``ModelManager``. Nothing here imports
PyTorch or VoxCPM: that happens inside the runtime, when a model is really loaded.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ...core.errors import AppError, ModelNotReady, RuntimeUnavailable, ValidationFailed
from ...core.safe import safe_join
from ...core.settings import app_mode
from ...schemas import GenerationParams, VoiceProfile
from ..engine import Engine, SynthRequest
from ..jobs import JobContext
from ..model_manager import ModelManager
from ..profiles import ProfileService
from . import base
from .base import Availability, Clip, Speaker, SpeechEngine, VoiceSelection

LITE_MESSAGE = "VoxCPM2 is turned off because the app was started in Lite mode."
LITE_HINT = "Restart with ./start.sh (or ./start.sh --full to install it)."


class VoiceSetup:
    """What a VoxCPM2 run needs from the chosen voice."""

    def __init__(self, profile: VoiceProfile | None = None, reference: Path | None = None,
                 prompt_wav: Path | None = None, prompt_text: str | None = None) -> None:
        self.profile = profile
        self.reference = reference
        self.prompt_wav = prompt_wav
        self.prompt_text = prompt_text


def build_prefix(params: GenerationParams, *, include_description: bool = True) -> str:
    """Native VoxCPM2 voice-design / style control: a parenthesised instruction before the text."""
    parts: list[str] = []
    if params.mode == "voice_design" and include_description and params.voice_description.strip():
        parts.append(params.voice_description)
    if params.mode != "clone_hifi" and params.style_instruction.strip():
        parts.append(params.style_instruction)
    cleaned = [p.replace("(", " ").replace(")", " ").replace("（", " ").replace("）", " ").strip() for p in parts]
    cleaned = [c for c in cleaned if c]
    return f"({', '.join(cleaned)})" if cleaned else ""


class VoxCPMSpeechEngine(SpeechEngine):
    id = "voxcpm2"
    label = "VoxCPM2"
    summary = "Runs on this computer and can clone your own voice."
    traits = ("Local inference", "Personal voice cloning", "Requires local model installation")
    capabilities = {"voice_cloning": True, "builtin_voices": False, "rate_pitch_volume": False, "needs_internet": False,
                    "needs_model": True, "voice_preview": False}

    def __init__(self, runtime: Engine, models: ModelManager, profiles: ProfileService) -> None:
        self.runtime = runtime
        self.models = models
        self.profiles = profiles

    def audio_name(self) -> str:
        return str(getattr(self.runtime, "name", "unknown"))

    def is_synthetic(self) -> bool:
        return self.audio_name() != self.id

    # ------------------------------------------------------------------ availability
    def _check_runtime(self) -> None:
        check = getattr(self.runtime, "check_runtime", None)
        if callable(check):
            check()

    def availability(self, *, probe: bool = False) -> Availability:
        if app_mode() == "lite":
            return Availability(base.DISABLED, LITE_MESSAGE, LITE_HINT)
        try:
            self._check_runtime()
        except AppError as exc:
            return Availability(base.DEPS_MISSING, exc.message, "Run ./start.sh --full to install it.")
        if not self.models.installed():
            return Availability(base.MODEL_MISSING, "VoxCPM2 is installed but its model files are not downloaded.",
                                "Open Models and press Download. Nothing is downloaded automatically.")
        status = self.models.status()
        if status.get("state") == "error":
            error = status.get("error") or {}
            return Availability(base.INIT_FAILED, error.get("message") or "VoxCPM2 failed to load.", error.get("hint"))
        return Availability(base.AVAILABLE, "Ready on this computer.")

    def ensure_ready(self) -> None:
        if app_mode() == "lite":
            raise RuntimeUnavailable(LITE_MESSAGE, hint=LITE_HINT)
        self._check_runtime()
        if not self.models.installed():
            raise ModelNotReady("VoxCPM2 is not downloaded yet.", hint="Open Models, then press Download.")

    # ------------------------------------------------------------------ voices
    def resolve_voice(self, params: GenerationParams) -> VoiceSetup:
        mode = params.mode
        if mode == "standard":
            return VoiceSetup()
        if mode == "voice_design":
            if not params.voice_description.strip():
                raise ValidationFailed("Describe the voice you want.",
                                       hint='For example: "A calm middle-aged man, warm and clear voice".')
            return VoiceSetup()
        if not params.profile_id:
            raise ValidationFailed("Choose a voice profile for cloning.", hint="Create one in Voice Cloning or Voice Profiles.")
        profile, take, path = self.profiles.require_usable(params.profile_id, need_transcript=(mode == "clone_hifi"))
        if params.reference_id:
            take2 = next((t for t in profile.references if t.id == params.reference_id), None)
            if take2 is None:
                raise ValidationFailed("That reference recording is not part of the profile.")
            take, path = take2, safe_join(self.profiles.dir(profile.id), "references", take2.filename)
            if mode == "clone_hifi" and not take.transcript.strip():
                raise ValidationFailed("That reference has no transcript.",
                                       hint="Add the exact transcript to use high-fidelity cloning.")
        if mode == "clone_hifi":
            return VoiceSetup(profile=profile, reference=path, prompt_wav=path, prompt_text=take.transcript.strip())
        return VoiceSetup(profile=profile, reference=path)

    def voice_identity(self, params: GenerationParams, settings: dict[str, Any]) -> tuple[str, str]:
        if params.profile_id and params.mode in ("clone", "clone_hifi"):
            try:
                name = self.profiles.get(params.profile_id).name
            except AppError:
                name = "Unavailable voice profile"
            return f"profile:{params.profile_id}", name
        if params.mode == "voice_design":
            return f"design:{params.voice_description.strip()}", "Designed voice"
        return "default", "VoxCPM2 default voice"

    def select_voice(self, params: GenerationParams, settings: dict[str, Any]) -> VoiceSelection:
        setup = self.resolve_voice(params)
        voice_id, label = self.voice_identity(params, settings)
        used = {"mode": params.mode, "cfg_value": params.cfg_value, "inference_timesteps": params.inference_timesteps,
                "seed": params.seed}
        return VoiceSelection(voice_id, label, used, setup)

    # ------------------------------------------------------------------ generation
    def prepare(self, ctx: JobContext, params: GenerationParams) -> dict[str, Any]:
        if app_mode() == "lite":
            raise RuntimeUnavailable(LITE_MESSAGE, hint=LITE_HINT)
        ctx.stage("loading_model", "Loading VoxCPM2" if not self.runtime.is_loaded() else "Model ready")
        return self.models.ensure_loaded(ctx.log, lora_checkpoint=params.lora_checkpoint)

    def speaker(self, params: GenerationParams, voice: VoiceSelection, *, segments: int) -> Speaker:
        return _VoxCPMSpeaker(self.runtime, params, voice.data, segments)

    def signature(self, params: GenerationParams, settings: dict[str, Any], cache: dict[str, Any]) -> dict[str, Any]:
        # The keys and values here must never change: they are part of the hash stored with existing audio.
        return {"p": params.model_dump(mode="json"), "pf": self._profile_signature(params, cache)}

    def _profile_signature(self, params: GenerationParams, cache: dict[str, Any]) -> Any:
        if not params.profile_id:
            return None
        key = f"{params.profile_id}|{params.reference_id}"
        if key not in cache:
            try:
                prof = self.profiles.get(params.profile_id)
                take = self.profiles.take(prof, params.reference_id)
                cache[key] = [prof.id, take.id if take else None, take.transcript if take else None]
            except AppError:
                cache[key] = [params.profile_id, "unavailable"]
        return cache[key]


class _VoxCPMSpeaker(Speaker):
    def __init__(self, runtime: Engine, params: GenerationParams, voice: VoiceSetup, segments: int) -> None:
        super().__init__()
        self.runtime = runtime
        self.params = params
        self.voice = voice
        self.prefix_full = build_prefix(params)
        self.prefix_style_only = build_prefix(params, include_description=False)
        # keep one voice across segments when there is no reference recording to anchor it
        self.lock_enabled = params.lock_voice and voice.reference is None and voice.prompt_wav is None and segments > 1
        self.lock_ref: Path | None = None

    def speak(self, text: str, index: int, ctx: JobContext) -> Clip:
        params, voice = self.params, self.voice
        prefix = self.prefix_full if (index == 0 or self.lock_ref is None) else self.prefix_style_only
        if not prefix and text.lstrip().startswith("(") and "(" in text[:2]:
            message = f"Segment {index + 1} starts with '(' — VoxCPM treats a leading (…) as a style instruction."
            self.warnings.append(message)
            ctx.log(message)
        request = SynthRequest(
            text=f"{prefix}{text}", reference_wav=voice.reference or self.lock_ref, prompt_wav=voice.prompt_wav,
            prompt_text=voice.prompt_text, cfg_value=params.cfg_value, inference_timesteps=params.inference_timesteps,
            seed=params.seed, normalize=params.normalize_text, denoise=params.denoise_reference,
            retry_badcase=params.retry_badcase)
        wav, sr = self.runtime.synthesize(request)
        return Clip(wav.reshape(-1, 1), sr)

    def accepted(self, index: int, segment_file: Path, ctx: JobContext) -> None:
        if self.lock_enabled and self.lock_ref is None:
            self.lock_ref = segment_file
            ctx.log("Voice lock: using the first segment as the voice reference for the remaining segments.")
