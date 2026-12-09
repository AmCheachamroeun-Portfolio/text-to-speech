"""Text-to-speech generation pipeline (single script → one audio file) and history storage."""

from __future__ import annotations

import shutil
import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from ..core import jsonio
from ..core.errors import AppError, Cancelled, NotFound, ValidationFailed
from ..core.safe import new_id, require_id, safe_join, sanitize_filename, utcnow_iso
from ..core.settings import Paths
from ..schemas import GenerationMeta, GenerationParams, SegmentRecord, TtsRequest, VoiceProfile
from . import audio
from .engine import Engine, SynthRequest
from .jobs import JobContext, JobManager
from .model_manager import MODEL_ID, ModelManager
from .profiles import ProfileService
from .pronunciation import PronunciationStore, apply_pronunciation
from .subtitles import cues_from_segments
from .text import count_graphemes, detect_language, estimate_duration_s, pause_after_ms, segment_text

SILENCE_PEAK = 1e-4


@dataclass
class VoiceSetup:
    profile: VoiceProfile | None = None
    reference: Path | None = None
    prompt_wav: Path | None = None
    prompt_text: str | None = None


@dataclass
class SynthOutput:
    data: np.ndarray                    # (frames, 1) float32
    sr: int
    segments: list[SegmentRecord]
    generation_seconds: float
    warnings: list[str] = field(default_factory=list)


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


class GenerationService:
    def __init__(self, paths: Paths, get_settings: Any, engine: Engine, models: ModelManager,
                 profiles: ProfileService, pronunciation: PronunciationStore, jobs: JobManager) -> None:
        self.paths = paths
        self.get_settings = get_settings
        self.engine = engine
        self.models = models
        self.profiles = profiles
        self.pronunciation = pronunciation
        self.jobs = jobs
        self._meta_cache: dict[str, tuple[int, GenerationMeta]] = {}
        jobs.register("tts", self._run_tts, lane="heavy")
        self._mark_interrupted()

    # ------------------------------------------------------------------ storage
    def dir(self, gen_id: str) -> Path:
        return safe_join(self.paths.generated, require_id(gen_id))

    def save(self, meta: GenerationMeta) -> GenerationMeta:
        meta.updated_at = utcnow_iso()
        jsonio.write_json_atomic(self.dir(meta.id) / "meta.json", meta)
        return meta

    def get(self, gen_id: str) -> GenerationMeta:
        try:
            return jsonio.read_model(self.dir(gen_id) / "meta.json", GenerationMeta)
        except FileNotFoundError as exc:
            raise NotFound("Generation not found.") from exc
        except jsonio.CorruptMetadata as exc:
            raise NotFound("This generation's metadata is damaged.", hint=exc.reason) from exc

    def list_all(self) -> tuple[list[GenerationMeta], list[dict[str, str]]]:
        items: list[GenerationMeta] = []
        problems: list[dict[str, str]] = []
        if not self.paths.generated.exists():
            return items, problems
        seen: set[str] = set()
        for d in self.paths.generated.iterdir():
            if not d.is_dir() or d.name.startswith("."):
                continue
            f = d / "meta.json"
            seen.add(d.name)
            try:
                mtime = f.stat().st_mtime_ns
            except FileNotFoundError:
                problems.append({"id": d.name, "problem": "meta.json is missing"})
                continue
            cached = self._meta_cache.get(d.name)
            if cached and cached[0] == mtime:
                items.append(cached[1])
                continue
            try:
                meta = jsonio.read_model(f, GenerationMeta)
            except jsonio.CorruptMetadata as exc:
                problems.append({"id": d.name, "problem": exc.reason})
                continue
            self._meta_cache[d.name] = (mtime, meta)
            items.append(meta)
        for stale in set(self._meta_cache) - seen:
            self._meta_cache.pop(stale, None)
        return items, problems

    def delete(self, gen_id: str) -> None:
        d = self.dir(gen_id)
        if not d.exists():
            raise NotFound("Generation not found.")
        shutil.rmtree(d)
        self._meta_cache.pop(gen_id, None)

    def rename(self, gen_id: str, title: str) -> GenerationMeta:
        meta = self.get(gen_id)
        meta.title = title.strip()
        return self.save(meta)

    def audio_path(self, meta: GenerationMeta, fmt: str = "wav") -> Path:
        rel = meta.audio_file if fmt == "wav" else meta.mp3_file
        if not rel:
            raise NotFound(f"This generation has no {fmt.upper()} file.")
        p = safe_join(self.dir(meta.id), rel)
        if not p.exists():
            raise NotFound("The audio file is missing from disk.", hint="It may have been moved or deleted outside the app.")
        return p

    def _mark_interrupted(self) -> None:
        """Generations left 'pending' by a crash/close become 'interrupted' so the UI never shows a stuck spinner."""
        items, _ = self.list_all()
        for m in items:
            if m.status == "pending":
                m.status = "interrupted"
                m.error = "The app was closed before this generation finished."
                self.save(m)

    # ------------------------------------------------------------------ calibration for estimates
    def calibration(self) -> dict[str, float]:
        items, _ = self.list_all()
        rates: dict[str, list[float]] = {"km": [], "en": []}
        for m in items:
            if m.status == "completed" and m.duration_s and m.duration_s > 1 and m.language in rates:
                n = count_graphemes(m.script)
                if n > 10:
                    rates[m.language].append(n / m.duration_s)
        return {k: round(statistics.median(v), 2) for k, v in rates.items() if len(v) >= 3}

    def estimate(self, text: str) -> dict[str, Any]:
        cal = self.calibration()
        return {"estimated_seconds": estimate_duration_s(text, cal), "basis": "measured" if cal else "default",
                "calibrated_languages": sorted(cal), "is_estimate": True}

    # ------------------------------------------------------------------ voice resolution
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
                raise ValidationFailed("That reference has no transcript.", hint="Add the exact transcript to use high-fidelity cloning.")
        if mode == "clone_hifi":
            return VoiceSetup(profile=profile, reference=path, prompt_wav=path, prompt_text=take.transcript.strip())
        return VoiceSetup(profile=profile, reference=path)

    # ------------------------------------------------------------------ submit
    def _preflight(self, params: GenerationParams) -> VoiceSetup:
        voice = self.resolve_voice(params)
        self.engine_check()
        if not self.models.installed():
            from ..core.errors import ModelNotReady
            raise ModelNotReady("VoxCPM2 is not downloaded yet.", hint="Open Models, then press Download.")
        return voice

    def engine_check(self) -> None:
        check = getattr(self.engine, "check_runtime", None)
        if callable(check):
            check()

    def submit_tts(self, req: TtsRequest, *, kind: str = "tts") -> tuple[GenerationMeta, Any]:
        script = req.text.replace("\r\n", "\n")
        if not script.strip():
            raise ValidationFailed("The script is empty.", hint="Type or paste some text first.")
        if not segment_text(script):
            raise ValidationFailed("The script has no speakable text.", hint="Add words or sentences, not only symbols.")
        voice = self._preflight(req.params)
        now = utcnow_iso()
        gen_id = new_id("gen")
        title = req.title.strip() or _auto_title(script)
        meta = GenerationMeta(
            id=gen_id, title=title, kind=kind if kind in ("tts", "sample") else "tts", status="pending", script=script,
            language=detect_language(script), params=req.params, profile_id=req.params.profile_id,
            profile_name=voice.profile.name if voice.profile else None, created_at=now, updated_at=now)
        self.dir(gen_id).mkdir(parents=True)
        self.save(meta)
        job = self.jobs.submit("tts", title, {"generation_id": gen_id})
        meta.job_id = job.id
        self.save(meta)
        return meta, job

    def regenerate(self, gen_id: str) -> tuple[GenerationMeta, Any]:
        src = self.get(gen_id)
        title = src.title if src.title.endswith("(redo)") else f"{src.title} (redo)"
        return self.submit_tts(TtsRequest(text=src.script, title=title, params=src.params), kind=src.kind)

    # ------------------------------------------------------------------ the pipeline
    def synthesize_script(self, ctx: JobContext, text: str, params: GenerationParams, voice: VoiceSetup, *,
                          work_dir: Path, tag: str, progress_range: tuple[float, float] = (0.0, 1.0),
                          label: str = "") -> SynthOutput:
        entries = self.pronunciation.load().entries if params.use_pronunciation else []
        segs = segment_text(text)
        if not segs:
            raise ValidationFailed("The script has no speakable text.")
        seg_dir = work_dir / "segments"
        seg_dir.mkdir(parents=True, exist_ok=True)
        prefix_full = build_prefix(params)
        prefix_style_only = build_prefix(params, include_description=False)
        lock_enabled = (params.lock_voice and voice.reference is None and voice.prompt_wav is None and len(segs) > 1)
        lock_ref: Path | None = None
        lo, hi = progress_range
        arrays: list[np.ndarray] = []
        records: list[SegmentRecord] = []
        warnings: list[str] = []
        sr = 0
        gen_total = 0.0
        for i, seg in enumerate(segs):
            ctx.check_cancel()
            spoken = apply_pronunciation(seg.text, entries)
            prefix = prefix_full if (i == 0 or lock_ref is None) else prefix_style_only
            if not prefix and spoken.lstrip().startswith("(") and "(" in spoken[:2]:
                msg = f"Segment {i + 1} starts with '(' — VoxCPM treats a leading (…) as a style instruction."
                warnings.append(msg)
                ctx.log(msg)
            req = SynthRequest(
                text=f"{prefix}{spoken}", reference_wav=voice.reference or lock_ref, prompt_wav=voice.prompt_wav,
                prompt_text=voice.prompt_text, cfg_value=params.cfg_value, inference_timesteps=params.inference_timesteps,
                seed=params.seed, normalize=params.normalize_text, denoise=params.denoise_reference,
                retry_badcase=params.retry_badcase)
            t0 = time.perf_counter()
            wav, sr = self.engine.synthesize(req)
            dt = time.perf_counter() - t0
            gen_total += dt
            wav2d = audio.trim_edges(wav.reshape(-1, 1).astype(np.float32), sr)
            if wav2d.size == 0 or float(np.max(np.abs(wav2d))) < SILENCE_PEAK:
                raise AppError(f"Segment {i + 1} came out silent.",
                               hint="Try again, simplify the text, or lower the CFG value in Advanced settings.")
            seg_file = seg_dir / f"{tag}-seg-{i + 1:03d}.wav"
            audio.write_wav(seg_file, wav2d, sr, subtype="PCM_24")
            if abs(params.post_speed - 1.0) > 1e-3:
                sped = seg_dir / f"{tag}-seg-{i + 1:03d}.speed.wav"
                audio.change_tempo(seg_file, sped, params.post_speed)
                wav2d, sr = audio.read_audio(sped)
                sped.replace(seg_file)
            if lock_enabled and lock_ref is None:
                lock_ref = seg_file
                ctx.log("Voice lock: using the first segment as the voice reference for the remaining segments.")
            dur = wav2d.shape[0] / sr
            ctx.log(f"Segment {i + 1}/{len(segs)}: {dur:.2f}s of audio in {dt:.2f}s (RTF {dt / dur:.2f})")
            arrays.append(wav2d)
            records.append(SegmentRecord(
                index=i, text=seg.text, spoken_text=spoken, audio_file=str(seg_file.relative_to(work_dir)),
                kind=seg.kind if not seg.paragraph_end else "paragraph",
                pause_after_s=pause_after_ms(seg, sentence_ms=params.pause_sentence_ms, clause_ms=params.pause_clause_ms,
                                             paragraph_ms=params.pause_paragraph_ms, is_last=i == len(segs) - 1) / 1000))
            ctx.progress(lo + (hi - lo) * (i + 1) / len(segs), f"{label}Segment {i + 1} of {len(segs)}")
        # merge with measured, sample-accurate boundaries
        merged: list[np.ndarray] = []
        cursor = 0
        for arr, rec in zip(arrays, records):
            rec.start_s = round(cursor / sr, 6)
            cursor += arr.shape[0]
            rec.end_s = round(cursor / sr, 6)
            merged.append(arr)
            pause = audio.silence(rec.pause_after_s, sr)
            rec.pause_after_s = round(pause.shape[0] / sr, 6)
            if pause.shape[0]:
                merged.append(pause)
                cursor += pause.shape[0]
        return SynthOutput(np.concatenate(merged, axis=0), sr, records, gen_total, warnings)

    def _run_tts(self, ctx: JobContext, request: dict[str, Any]) -> None:
        gen_id = request["generation_id"]
        meta = self.get(gen_id)
        meta.status, meta.error, meta.job_id = "pending", None, ctx.job_id
        self.save(meta)
        try:
            self._execute(ctx, meta)
        except Cancelled:
            meta.status, meta.error = "cancelled", None
            self.save(meta)
            raise
        except AppError as exc:
            meta.status, meta.error = "failed", exc.message + (f" — {exc.hint}" if exc.hint else "")
            self.save(meta)
            raise
        except Exception as exc:  # noqa: BLE001
            meta.status, meta.error = "failed", f"{type(exc).__name__}: {exc}"
            self.save(meta)
            raise

    def _execute(self, ctx: JobContext, meta: GenerationMeta) -> None:
        wall0 = time.perf_counter()
        ctx.stage("preparing", "Checking voice and text")
        voice = self.resolve_voice(meta.params)
        ctx.check_cancel()
        ctx.stage("loading_model", "Loading VoxCPM2" if not self.engine.is_loaded() else "Model ready")
        info = self.models.ensure_loaded(ctx.log, lora_checkpoint=meta.params.lora_checkpoint)
        ctx.set_runtime(info)
        meta.runtime = info
        ctx.check_cancel()
        ctx.stage("generating", "Generating speech", 0.0)
        out = self.synthesize_script(ctx, meta.script, meta.params, voice, work_dir=self.dir(meta.id), tag="seg")
        ctx.stage("processing_audio", "Saving and verifying audio")
        settings = self.get_settings()
        quality = settings.default_quality
        wav_path = self.dir(meta.id) / "output.wav"
        audio.write_wav(wav_path, out.data, out.sr, subtype="PCM_24" if quality == "high" else "PCM_16")
        info_wav = audio.verify_output(wav_path)
        meta.audio_file = "output.wav"
        if meta.params.output_format == "mp3":
            mp3 = self.dir(meta.id) / "output.mp3"
            audio.encode_mp3(wav_path, mp3, 320 if quality == "high" else 192)
            audio.verify_output(mp3)
            meta.mp3_file = "output.mp3"
        meta.sample_rate = out.sr
        meta.duration_s = round(out.data.shape[0] / out.sr, 4)
        if abs(info_wav.duration_s - meta.duration_s) > 0.05:
            raise AppError("The saved audio length does not match the generated audio.", hint="Please retry the generation.")
        meta.segments = out.segments
        meta.subtitles = cues_from_segments(out.segments)
        meta.subtitle_accuracy = "measured-segment"
        meta.spoken_script = " ".join(s.spoken_text for s in out.segments) if any(
            s.spoken_text != s.text for s in out.segments) else None
        meta.elapsed_s = round(time.perf_counter() - wall0, 2)
        meta.realtime_factor = round(out.generation_seconds / meta.duration_s, 3) if meta.duration_s else None
        meta.model_id = MODEL_ID
        meta.status = "completed"
        self.save(meta)
        if meta.kind == "sample" and meta.profile_id:
            try:
                p = self.profiles.get(meta.profile_id)
                p.sample_generation_id = meta.id
                self.profiles._save(p)  # noqa: SLF001
            except AppError:
                pass
        ctx.set_metrics(audio_duration_s=meta.duration_s, generation_s=out.generation_seconds)
        ctx.set_result(generation_id=meta.id, audio_duration_s=meta.duration_s)
        ctx.log(f"Done: {meta.duration_s:.2f}s of audio, total {meta.elapsed_s:.1f}s, RTF {meta.realtime_factor}")


def _auto_title(script: str) -> str:
    first = " ".join(script.strip().split())[:48]
    return sanitize_filename(first, default="Untitled", max_len=60).strip(". ") or "Untitled"

