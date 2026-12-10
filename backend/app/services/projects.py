"""Batch Studio: scene-based narration projects (e.g. one tech-explainer video)."""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from ..core import jsonio
from ..core.errors import AppError, Conflict, NotFound, ValidationFailed
from ..core.safe import new_id, require_id, safe_join, sanitize_stem, utcnow_iso
from ..core.settings import Paths
from ..schemas import (
    GenerationParams,
    Project,
    ProjectCreate,
    ProjectUpdate,
    Scene,
    ScenesGenerateRequest,
    ScenesReplace,
    SubtitleCue,
)
from . import audio
from .generation import GenerationService
from .jobs import JobContext, JobManager
from .pronunciation import PronunciationStore
from .subtitles import cues_from_segments, validate_cues
from .text import scene_heading_and_body, split_into_scenes


@dataclass
class SceneTiming:
    scene: Scene
    audio_path: Path
    start_sample: int
    end_sample: int
    pause_samples: int


@dataclass
class Timeline:
    sample_rate: int
    scenes: list[SceneTiming]

    @property
    def total_samples(self) -> int:
        return self.scenes[-1].end_sample if self.scenes else 0


class ProjectService:
    def __init__(self, paths: Paths, get_settings: Any, generation: GenerationService,
                 pronunciation: PronunciationStore, jobs: JobManager) -> None:
        self.paths = paths
        self.get_settings = get_settings
        self.generation = generation
        self.pronunciation = pronunciation
        self.jobs = jobs
        jobs.register("scenes", self._run_scenes, lane="heavy")
        self.narration: Any = None          # NarrationService, set by the application context

    # ------------------------------------------------------------------ storage
    def dir(self, project_id: str) -> Path:
        return safe_join(self.paths.projects, require_id(project_id))

    def save(self, p: Project) -> Project:
        p.updated_at = utcnow_iso()
        jsonio.write_json_atomic(self.dir(p.id) / "project.json", p)
        return p

    def get(self, project_id: str, *, refresh: bool = True) -> Project:
        try:
            p = jsonio.read_model(self.dir(project_id) / "project.json", Project)
        except FileNotFoundError as exc:
            raise NotFound("Project not found.") from exc
        except jsonio.CorruptMetadata as exc:
            raise NotFound("This project's metadata is damaged.", hint=exc.reason) from exc
        if refresh:
            self._refresh_status(p)
        return p

    def list(self) -> tuple[list[Project], list[dict[str, str]]]:
        items, problems = jsonio.load_models_in(self.paths.projects, "project.json", Project)
        for p in items:
            self._refresh_status(p)
        items.sort(key=lambda p: p.updated_at, reverse=True)
        return items, problems

    def delete(self, project_id: str) -> None:
        d = self.dir(project_id)
        if not d.exists():
            raise NotFound("Project not found.")
        shutil.rmtree(d)

    # ------------------------------------------------------------------ create / edit
    def create(self, data: ProjectCreate) -> Project:
        if data.kind == "narration" and self.narration is not None:
            return self.narration.create(data)
        now = utcnow_iso()
        pid = new_id("proj")
        scenes: list[Scene] = []
        for i, chunk in enumerate(split_into_scenes(data.script, data.split), 1):
            title, body = scene_heading_and_body(chunk)
            if body.strip():
                scenes.append(Scene(id=new_id("scn"), order=i, text=body, title=title))
        for i, s in enumerate(scenes, 1):
            s.order = i
        defaults = self.get_settings().generation
        dflt = defaults.model_dump()
        dflt.pop("scene_pause_ms", None)
        params = GenerationParams(**dflt, profile_id=data.default_profile_id)
        if data.default_profile_id:
            params.mode = "clone"
        proj = Project(id=pid, name=data.name.strip(), slug=sanitize_stem(data.name, default="project").replace(" ", "-").lower(),
                       default_profile_id=data.default_profile_id, params=params, scene_pause_ms=defaults.scene_pause_ms,
                       fps=self.get_settings().remotion_fps, scenes=scenes, created_at=now, updated_at=now)
        (self.dir(pid) / "scenes").mkdir(parents=True)
        return self.save(proj)

    def update(self, project_id: str, data: ProjectUpdate) -> Project:
        p = self.get(project_id, refresh=False)
        sent = data.model_fields_set
        if "name" in sent and data.name:
            p.name = data.name.strip()
        if "default_profile_id" in sent:
            p.default_profile_id = data.default_profile_id
            p.params.profile_id = data.default_profile_id
            if data.default_profile_id and p.params.mode in ("standard", "voice_design"):
                p.params.mode = "clone"
        if "scene_pause_ms" in sent and data.scene_pause_ms is not None:
            p.scene_pause_ms = data.scene_pause_ms
        if "fps" in sent and data.fps is not None:
            p.fps = data.fps
        if "params" in sent and data.params is not None:
            p.params = data.params
            p.params.profile_id = p.default_profile_id
        self.save(p)
        return self.get(project_id)

    def _scenes_only(self, p: Project) -> None:
        if p.kind == "narration":
            raise ValidationFailed("This is a narration project.", hint="Use the phrase-level narration tools for it.")

    def replace_scenes(self, project_id: str, data: ScenesReplace) -> Project:
        p = self.get(project_id, refresh=False)
        self._scenes_only(p)
        existing = {s.id: s for s in p.scenes}
        new_scenes: list[Scene] = []
        for i, inp in enumerate(data.scenes, 1):
            old = existing.get(inp.id or "")
            if old:
                s = old.model_copy(update={"order": i, "text": inp.text, "title": inp.title, "profile_id": inp.profile_id,
                                           "style_instruction": inp.style_instruction,
                                           "pause_after_ms": inp.pause_after_ms})
            else:
                s = Scene(id=new_id("scn"), order=i, text=inp.text, title=inp.title, profile_id=inp.profile_id,
                          style_instruction=inp.style_instruction, pause_after_ms=inp.pause_after_ms)
            new_scenes.append(s)
        removed = set(existing) - {s.id for s in new_scenes}
        for sid in removed:  # drop audio of deleted scenes only
            (self.dir(p.id) / "scenes" / f"{sid}.wav").unlink(missing_ok=True)
        p.scenes = new_scenes
        self.save(p)
        return self.get(project_id)

    # ------------------------------------------------------------------ scene state
    def effective_params(self, p: Project, scene: Scene) -> GenerationParams:
        params = p.params.model_copy(deep=True)
        pid = scene.profile_id or p.default_profile_id
        params.profile_id = pid
        if pid and params.mode in ("standard", "voice_design"):
            params.mode = "clone"
        if scene.style_instruction.strip():
            params.style_instruction = scene.style_instruction
        return params

    def scene_hash(self, p: Project, scene: Scene) -> str:
        params = self.effective_params(p, scene)
        entries = [e.model_dump() for e in self.pronunciation.load().entries if e.enabled] if params.use_pronunciation else []
        profile_sig: Any = None
        if params.profile_id:
            try:
                prof = self.generation.profiles.get(params.profile_id)
                take = self.generation.profiles.take(prof, params.reference_id)
                profile_sig = [prof.id, take.id if take else None, take.transcript if take else None]
            except AppError:
                profile_sig = [params.profile_id, "unavailable"]
        payload = json.dumps({"t": scene.text, "p": params.model_dump(mode="json"), "d": entries, "pf": profile_sig},
                             sort_keys=True, ensure_ascii=False)
        return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]

    def _refresh_status(self, p: Project) -> None:
        if p.kind == "narration":
            if self.narration is not None:
                self.narration.refresh(p)
            return
        for s in p.scenes:
            audio_file = self.dir(p.id) / "scenes" / f"{s.id}.wav"
            if not s.text.strip():
                s.status = "empty"
            elif not audio_file.exists() or not s.audio_file:
                s.status = "failed" if s.error else "empty"
            elif s.text_hash == self.scene_hash(p, s):
                s.status = "ready"
            else:
                s.status = "stale"

    def scene_audio_path(self, p: Project, scene_id: str) -> Path:
        s = next((x for x in p.scenes if x.id == scene_id), None)
        if s is None:
            raise NotFound("Scene not found.")
        f = self.dir(p.id) / "scenes" / f"{s.id}.wav"
        if not f.exists():
            raise NotFound("This scene has not been generated yet.")
        return f

    # ------------------------------------------------------------------ generate
    def submit_generate(self, project_id: str, req: ScenesGenerateRequest) -> dict[str, Any]:
        p = self.get(project_id)
        self._scenes_only(p)
        if not any(s.text.strip() for s in p.scenes):
            raise ValidationFailed("There is no scene text to generate.")
        if req.scene_ids:
            unknown = set(req.scene_ids) - {s.id for s in p.scenes}
            if unknown:
                raise ValidationFailed("Some selected scenes no longer exist.")
        # fail fast on voice problems before queueing
        for s in p.scenes:
            if s.text.strip():
                self.generation.resolve_voice(self.effective_params(p, s))
                break
        self.generation.engine_check()
        if not self.generation.models.installed():
            from ..core.errors import ModelNotReady
            raise ModelNotReady("VoxCPM2 is not downloaded yet.", hint="Open Models, then press Download.")
        job = self.jobs.submit("scenes", f"Scenes: {p.name}", {"project_id": p.id, **req.model_dump()})
        return job.model_dump(mode="json")

    def _run_scenes(self, ctx: JobContext, request: dict[str, Any]) -> None:
        req = ScenesGenerateRequest(scene_ids=request.get("scene_ids"), force=request.get("force", False),
                                    merge=request.get("merge", True))
        pid = request["project_id"]
        p = self.get(pid)
        def wanted(sc: Scene) -> bool:
            if not sc.text.strip():
                return False
            if req.scene_ids is not None:       # an explicit selection always regenerates those scenes
                return sc.id in req.scene_ids
            return req.force or sc.status != "ready"

        targets = [sc for sc in p.scenes if wanted(sc)]
        ctx.stage("preparing", f"{len(targets)} scene(s) to generate")
        gen_total = 0.0
        audio_total = 0.0
        if targets:
            ctx.stage("loading_model", "Loading VoxCPM2" if not self.generation.engine.is_loaded() else "Model ready")
            info = self.generation.models.ensure_loaded(ctx.log, lora_checkpoint=p.params.lora_checkpoint)
            ctx.set_runtime(info)
        for k, target in enumerate(targets):
            ctx.check_cancel()
            ctx.stage("generating", f"Scene {target.order} of {len(p.scenes)}", k / len(targets))
            params = self.effective_params(p, target)
            try:
                voice = self.generation.resolve_voice(params)
                work = self.dir(pid) / "work" / target.id
                out = self.generation.synthesize_script(ctx, target.text, params, voice, work_dir=work, tag="s",
                                                        progress_range=(k / len(targets), (k + 1) / len(targets)),
                                                        label=f"Scene {target.order}: ")
                final = self.dir(pid) / "scenes" / f"{target.id}.wav"
                tmp = work / "scene.wav"
                audio.write_wav(tmp, out.data, out.sr, subtype="PCM_24")
                audio.verify_output(tmp)
                final.parent.mkdir(parents=True, exist_ok=True)
                tmp.replace(final)   # replace only after the new audio verified: old audio survives failures
            except AppError as exc:
                self._update_scene(pid, target.id, error=exc.message)
                shutil.rmtree(self.dir(pid) / "work" / target.id, ignore_errors=True)
                raise
            except BaseException:
                shutil.rmtree(self.dir(pid) / "work" / target.id, ignore_errors=True)
                raise
            for seg in out.segments:
                seg.audio_file = None
            dur = out.data.shape[0] / out.sr
            current = self.get(pid, refresh=False)
            cur_scene = next((s for s in current.scenes if s.id == target.id), None)
            if cur_scene is not None:
                self._update_scene(pid, target.id, audio_file=f"scenes/{target.id}.wav", duration_s=round(dur, 4),
                                   segments=out.segments, text_hash=self.scene_hash(current, cur_scene), error=None,
                                   generation_seconds=round(out.generation_seconds, 2))
            shutil.rmtree(self.dir(pid) / "work" / target.id, ignore_errors=True)
            gen_total += out.generation_seconds
            audio_total += dur
            ctx.log(f"Scene {target.order}: {dur:.2f}s of audio")
        if audio_total:
            ctx.set_metrics(audio_duration_s=audio_total, generation_s=gen_total)
        if req.merge:
            ctx.stage("processing_audio", "Merging scenes into narration", None)
            try:
                self.merge(pid)
            except ValidationFailed as exc:
                ctx.log(f"Not merged: {exc.message}")
        ctx.set_result(project_id=pid, generated=len(targets))
        shutil.rmtree(self.dir(pid) / "work", ignore_errors=True)

    def _update_scene(self, project_id: str, scene_id: str, **fields: Any) -> None:
        p = self.get(project_id, refresh=False)
        for s in p.scenes:
            if s.id == scene_id:
                for k, v in fields.items():
                    setattr(s, k, v)
        self.save(p)

    # ------------------------------------------------------------------ merge / timeline
    def timeline(self, p: Project) -> Timeline:
        self._scenes_only(p)
        scenes = [s for s in p.scenes if s.text.strip()]
        timings: list[SceneTiming] = []
        sr: int | None = None
        cursor = 0
        for idx, s in enumerate(scenes):
            f = self.dir(p.id) / "scenes" / f"{s.id}.wav"
            if not f.exists():
                raise ValidationFailed(f"Scene {s.order} has no audio yet.", hint="Generate it first, then merge.")
            info = sf.info(str(f))
            sr = sr or info.samplerate
            if info.samplerate != sr:
                raise ValidationFailed("Scenes have different sample rates.", hint="Regenerate the affected scenes.")
            last = idx == len(scenes) - 1
            pause_ms = s.pause_after_ms if s.pause_after_ms is not None else p.scene_pause_ms
            pause = 0 if last else int(round(pause_ms / 1000 * sr))
            timings.append(SceneTiming(s, f, cursor, cursor + info.frames, pause))
            cursor += info.frames + pause
        if sr is None:
            raise ValidationFailed("There are no scenes with text to merge.")
        return Timeline(sr, timings)

    def merge(self, project_id: str) -> Project:
        p = self.get(project_id, refresh=False)
        self._scenes_only(p)
        tl = self.timeline(p)
        parts: list[np.ndarray] = []
        for t in tl.scenes:
            data, _ = audio.read_audio(t.audio_path)
            parts.append(audio.to_mono(data))
            if t.pause_samples:
                parts.append(np.zeros((t.pause_samples, 1), dtype=np.float32))
        out = self.dir(p.id) / "narration.wav"
        audio.write_wav(out, np.concatenate(parts, axis=0), tl.sample_rate, subtype="PCM_24")
        info = audio.verify_output(out)
        p.narration_file = "narration.wav"
        p.narration_duration_s = round(info.duration_s, 4)
        p.narration_scene_ids = [t.scene.id for t in tl.scenes]
        p.narration_signature = self.narration_signature(p)
        self.save(p)
        return self.get(project_id)

    def narration_signature(self, p: Project) -> str:
        bits = []
        for s in p.scenes:
            if not s.text.strip():
                continue
            f = self.dir(p.id) / "scenes" / f"{s.id}.wav"
            st = f.stat() if f.exists() else None
            pause = s.pause_after_ms if s.pause_after_ms is not None else p.scene_pause_ms
            bits.append([s.id, st.st_size if st else 0, st.st_mtime_ns if st else 0, pause])
        return hashlib.sha1(json.dumps(bits).encode()).hexdigest()[:16]

    def narration_outdated(self, p: Project) -> bool:
        """True when the merged narration no longer matches the script: a scene's text changed (so it is stale, empty
        or failed), or the scene audio / pauses changed since the last merge."""
        if p.kind == "narration" or not p.narration_file:
            return False
        if any(s.text.strip() and s.status != "ready" for s in p.scenes):
            return True
        return p.narration_signature != self.narration_signature(p)

    def cues(self, p: Project) -> list[SubtitleCue]:
        if p.subtitle_cues_manual:
            return p.subtitle_cues_manual
        tl = self.timeline(p)
        cues: list[SubtitleCue] = []
        for t in tl.scenes:
            cues += cues_from_segments(t.scene.segments, offset_s=t.start_sample / tl.sample_rate,
                                       start_index=len(cues) + 1)
        return cues

    def set_manual_cues(self, project_id: str, cues: list[SubtitleCue] | None) -> Project:
        p = self.get(project_id, refresh=False)
        if cues is None:
            p.subtitle_cues_manual = None
        else:
            total = (p.narration_duration_s or 0) or None
            ordered = validate_cues(cues, max_end_s=total)
            p.subtitle_cues_manual = [c.model_copy(update={"index": i, "accuracy": "manual"})
                                      for i, c in enumerate(ordered, 1)]
        self.save(p)
        return self.get(project_id)

    def require_not_running(self, project_id: str) -> None:
        for j in self.jobs.list(active_only=True):
            if j.kind in ("scenes", "narration") and j.request.get("project_id") == project_id:
                raise Conflict("Scenes are being generated for this project.", hint="Wait for the job to finish or cancel it.")
