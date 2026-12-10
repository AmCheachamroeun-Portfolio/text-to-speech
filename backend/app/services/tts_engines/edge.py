"""Microsoft Edge TTS: online neural voices. No model, no PyTorch, no GPU, no paid key — and no voice cloning."""

from __future__ import annotations

import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ...core.errors import Cancelled, ValidationFailed
from ...core.safe import utcnow_iso
from ...schemas import GenerationParams
from .. import audio
from ..jobs import JobContext
from ..text import detect_language
from . import base
from .base import Availability, Clip, Speaker, SpeechEngine, VoiceSelection
from .edge_client import EdgeClient, EdgeError
from .edge_voices import VOICE_ID_RE, VoiceCatalog, voice_locale, voice_name

MAX_ATTEMPTS = 3
BACKOFF_S = (1.0, 3.0)
RATE_LIMIT_BACKOFF_S = (5.0, 15.0)
CONNECTION_MEMORY_S = 300        # how long a failure keeps the "offline" badge before it is "unknown" again
PREVIEW_MAX_CHARS = 200

DEFAULT_VOICES = {"km": "km-KH-PisethNeural", "mixed": "km-KH-PisethNeural", "en": "en-US-AriaNeural"}

PREVIEW_TEXT = {
    "km": "សួស្តី នេះជាសំឡេងសាកល្បង។",
    "en": "Hello, this is a preview of this voice.",
    "zh": "你好，这是语音试听。", "ja": "こんにちは、これは音声のサンプルです。", "ko": "안녕하세요, 음성 미리 듣기입니다.",
    "th": "สวัสดี นี่คือตัวอย่างเสียง", "vi": "Xin chào, đây là giọng đọc thử.", "fr": "Bonjour, voici un aperçu de cette voix.",
    "es": "Hola, esta es una muestra de esta voz.", "de": "Hallo, dies ist eine Hörprobe dieser Stimme.",
}


class EdgeSettings(BaseModel):
    """Everything that is specific to Edge TTS. Unknown keys are rejected so other engines' settings cannot slip in."""
    model_config = ConfigDict(extra="forbid")
    voice: str = Field("km-KH-PisethNeural", max_length=80)
    rate: int = Field(0, ge=-50, le=100)       # percent
    pitch: int = Field(0, ge=-50, le=50)       # Hz
    volume: int = Field(0, ge=-50, le=50)      # percent


class EdgeSpeechEngine(SpeechEngine):
    id = "edge-tts"
    label = "Microsoft Edge TTS"
    summary = "Online neural voices from Microsoft. Your text is sent to Microsoft to be spoken."
    traits = ("Online inference", "Predefined neural voices", "No local model installation", "Internet connection required")
    capabilities = {"voice_cloning": False, "builtin_voices": True, "rate_pitch_volume": True, "needs_internet": True,
                    "needs_model": False, "voice_preview": True}

    def __init__(self, client: EdgeClient, cache_dir: Path, temp_dir: Path,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.client = client
        self.catalog = VoiceCatalog(client, cache_dir / "edge-voices.json")
        self.temp_dir = temp_dir
        self.sleep = sleep
        self._connection: tuple[str, float, str, str | None] | None = None    # (state, when, message, hint)
        self._checked_at: str | None = None

    def audio_name(self) -> str:
        return "edge-tts-test-double" if self.client.synthetic else self.id

    def is_synthetic(self) -> bool:
        return bool(self.client.synthetic)

    # ------------------------------------------------------------------ availability
    def note_success(self) -> None:
        self._connection, self._checked_at = ("ok", time.monotonic(), "", None), utcnow_iso()

    def note_failure(self, exc: EdgeError) -> None:
        if exc.connection:
            self._connection, self._checked_at = (exc.connection, time.monotonic(), exc.message, exc.hint), utcnow_iso()

    def availability(self, *, probe: bool = False) -> Availability:
        if not self.client.installed():
            return Availability(base.DEPS_MISSING, "The edge-tts library is not installed.",
                                "Run ./start.sh --lite (or ./start.sh --setup), then restart the app.")
        if probe:
            self.voices(refresh=True)
        connection, message, hint = "unknown", "Needs an internet connection. Not checked yet.", None
        if self._connection and time.monotonic() - self._connection[1] < CONNECTION_MEMORY_S:
            connection, _, message, hint = self._connection
            message = message or "The service answered recently."
        state = connection if connection in (base.OFFLINE, base.SERVICE_UNAVAILABLE) else base.AVAILABLE
        return Availability(state, message, hint, connection=connection, checked_at=self._checked_at)

    def ensure_ready(self) -> None:
        if not self.client.installed():
            raise EdgeError("The edge-tts library is not installed.", code="edge_deps_missing",
                            hint="Run ./start.sh --lite (or ./start.sh --setup), then restart the app.")

    # ------------------------------------------------------------------ voices
    def voices(self, *, refresh: bool = False) -> dict[str, Any]:
        result = self.catalog.get(refresh=refresh)
        error = self.catalog.last_error
        if result["source"] == "online":
            self.note_success()
        elif isinstance(error, EdgeError):
            self.note_failure(error)
        return result

    def parse_settings(self, raw: dict[str, Any] | None) -> dict[str, Any]:
        try:
            settings = EdgeSettings.model_validate(raw or {})
        except ValidationError as exc:
            first = exc.errors()[0]
            field = ".".join(str(p) for p in first.get("loc", []))
            raise ValidationFailed(f"Edge TTS setting {field}: {first.get('msg')}.",
                                   hint="Press \"Reset to defaults\" in the voice settings.") from exc
        if not VOICE_ID_RE.match(settings.voice):
            raise ValidationFailed(f"\"{settings.voice}\" is not an Edge voice name.", hint="Choose a voice from the list.",
                                   code="edge_invalid_voice")
        return settings.model_dump()

    def default_settings(self, language: str) -> dict[str, Any]:
        return EdgeSettings(voice=DEFAULT_VOICES.get(language, DEFAULT_VOICES["en"])).model_dump()

    def run_params(self, params: GenerationParams) -> GenerationParams:
        # Only the options every engine shares. Cloning, model and tempo settings never reach this engine.
        return GenerationParams(use_pronunciation=params.use_pronunciation, pause_sentence_ms=params.pause_sentence_ms,
                                pause_clause_ms=params.pause_clause_ms, pause_paragraph_ms=params.pause_paragraph_ms,
                                output_format=params.output_format)

    def voice_identity(self, params: GenerationParams, settings: dict[str, Any]) -> tuple[str, str]:
        voice = str(settings.get("voice") or "")
        return voice, f"{voice_name(voice)} ({voice_locale(voice)})" if voice else "No voice chosen"

    def select_voice(self, params: GenerationParams, settings: dict[str, Any]) -> VoiceSelection:
        clean = self.parse_settings(settings)
        known = self.catalog.known_ids()
        if known is not None and clean["voice"] not in known:
            raise ValidationFailed(f"The voice \"{clean['voice']}\" is not in Microsoft's current voice list.",
                                   hint="Refresh the voice list and choose another voice.", code="edge_invalid_voice")
        voice_id, label = self.voice_identity(params, clean)
        return VoiceSelection(voice_id, label, clean, clean)

    # ------------------------------------------------------------------ generation
    def prepare(self, ctx: JobContext, params: GenerationParams) -> dict[str, Any]:
        self.ensure_ready()
        ctx.log("Using Microsoft Edge TTS (online). The text to be spoken is sent to Microsoft.")
        return {"engine": self.audio_name(), "online": True, "edge_tts_version": self.client.version()}

    def speaker(self, params: GenerationParams, voice: VoiceSelection, *, segments: int) -> Speaker:
        return _EdgeSpeaker(self, voice.data)

    def signature(self, params: GenerationParams, settings: dict[str, Any], cache: dict[str, Any]) -> dict[str, Any]:
        return {"engine": self.audio_name(),
                "edge": {k: settings.get(k) for k in ("voice", "rate", "pitch", "volume")},
                "pauses": [params.pause_sentence_ms, params.pause_clause_ms, params.pause_paragraph_ms]}

    def request_audio(self, text: str, settings: dict[str, Any], *, cancelled: Callable[[], bool] | None = None,
                      log: Callable[[str], None] | None = None) -> bytes:
        """MP3 bytes for ``text``, with a bounded number of retries for temporary failures."""
        attempt = 0
        while True:
            if cancelled is not None and cancelled():
                raise Cancelled()
            try:
                data = self.client.synthesize(text, voice=settings["voice"], rate=settings["rate"], pitch=settings["pitch"],
                                              volume=settings["volume"], cancelled=cancelled)
            except EdgeError as exc:
                attempt += 1
                if not exc.retriable or attempt >= MAX_ATTEMPTS:
                    self.note_failure(exc)
                    raise
                waits = RATE_LIMIT_BACKOFF_S if exc.code == "edge_rate_limited" else BACKOFF_S
                wait = waits[min(attempt - 1, len(waits) - 1)]
                if log:
                    log(f"{exc.message} Retrying in {wait:.0f} s (attempt {attempt + 1} of {MAX_ATTEMPTS}).")
                self._pause(wait, cancelled)
                continue
            self.note_success()
            return data

    def _pause(self, seconds: float, cancelled: Callable[[], bool] | None) -> None:
        remaining = seconds
        while remaining > 0:
            if cancelled is not None and cancelled():
                raise Cancelled()
            step = min(0.25, remaining)
            self.sleep(step)
            remaining -= step

    def decode(self, mp3: bytes) -> tuple[Any, int]:
        """Decode the service's compressed audio with FFmpeg; the length is that of the decoded samples."""
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.temp_dir) as folder:
            source, wav = Path(folder) / "edge.mp3", Path(folder) / "edge.wav"
            source.write_bytes(mp3)
            audio.convert_to_wav(source, wav, mono=True)
            return audio.read_audio(wav)

    def preview(self, raw_settings: dict[str, Any], text: str = "") -> bytes:
        self.ensure_ready()
        voice = self.select_voice(GenerationParams(), raw_settings)
        sample = text.strip()[:PREVIEW_MAX_CHARS]
        if not sample:
            sample = PREVIEW_TEXT.get(voice.settings["voice"].split("-")[0], PREVIEW_TEXT["en"])
        return self.request_audio(sample, voice.settings)


class _EdgeSpeaker(Speaker):
    def __init__(self, engine: EdgeSpeechEngine, settings: dict[str, Any]) -> None:
        super().__init__()
        self.engine = engine
        self.settings = settings
        voice_language = settings["voice"].split("-")[0]
        self.voice_language = voice_language
        self._warned = False

    def speak(self, text: str, index: int, ctx: JobContext) -> Clip:
        if not self._warned and detect_language(text) == "km" and self.voice_language != "km":
            self._warned = True
            message = "This text is Khmer but the selected voice is not a Khmer voice; it may not be read correctly."
            self.warnings.append(message)
            ctx.log(message)
        mp3 = self.engine.request_audio(text, self.settings, cancelled=ctx.cancel_requested, log=ctx.log)
        data, sr = self.engine.decode(mp3)
        return Clip(data, sr, source=mp3, source_ext="mp3")
