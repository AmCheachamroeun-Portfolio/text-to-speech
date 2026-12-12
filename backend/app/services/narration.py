"""Narration production: phrase-level scripts → generated clips → one exact timeline → Tech Video Studio package.

A narration project is an ordinary Batch Studio project (``kind == "narration"``) whose scenes hold *phrases*. Each phrase
is generated on its own with the project's speech engine, through the same pipeline and job system as everything else,
cached by a hash of every input
that shapes its audio, and assembled on demand from the stored clips. See ``narration_timeline.py`` for the timing model.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import threading
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from ..core.errors import AppError, Conflict, NotFound, ValidationFailed
from ..core.safe import new_id, safe_join, sanitize_stem, unique_path, utcnow_iso
from ..core.settings import Paths
from ..schemas import (
    AudioEnhancement,
    GenerationParams,
    NarrationEnhancementPreview,
    NarrationExportRequest,
    NarrationGenerateRequest,
    NarrationSettings,
    Phrase,
    Project,
    ProjectCreate,
    PronunciationEntry,
    Scene,
    StructureReplace,
)
from . import audio, audio_enhancement
from . import narration_contract as contract
from .exports import display_path
from .generation import GenerationService
from .jobs import JobContext, JobManager
from .narration_audio import (
    MAX_LIMITING_DB,
    PEAK_CEILING_DBFS,
    assemble,
    detect_speech_bounds,
    limit_peaks,
    loudness_gain,
    measure_loudness,
    peak_dbfs,
    write_and_verify,
)
from .narration_export import PackageOptions, write_package
from .narration_text import ParsedScene, parse_script, suggest_export_id, valid_export_id, valid_scene_key
from .narration_timeline import (
    Timeline,
    build_timeline,
    is_speakable,
    ms_at,
    segment_dicts,
    speakable,
    timeline_json,
    timeline_signature,
    to_srt,
    to_vtt,
)
from .projects import ProjectService
from .pronunciation import AppliedTerm, PronunciationStore, apply_pronunciation_detailed, uncovered_terms
from .tts_engines.edge_client import NETWORK_CODES, STOP_BATCH_CODES

PHRASE_DIR = "phrases"
PREVIEW_DIR = "preview"
MAX_NETWORK_FAILURES = 2      # consecutive phrases lost to the network before the rest of a batch is left for later


@dataclass
class Rendered:
    data: np.ndarray
    clips: list[np.ndarray]
    gain_db: float
    measured_lufs: float | None
    limited: bool
    peak_dbfs: float | None
    limiter: dict[str, float] | None = None


class NarrationService:
    def __init__(self, paths: Paths, get_settings: Any, generation: GenerationService, pronunciation: PronunciationStore,
                 jobs: JobManager, projects: ProjectService) -> None:
        self.paths = paths
        self.get_settings = get_settings
        self.generation = generation
        self.pronunciation = pronunciation
        self.jobs = jobs
        self.projects = projects
        self._locks: dict[str, threading.RLock] = {}
        self._locks_guard = threading.Lock()
        self._active: dict[str, dict[str, Any]] = {}          # project id → {"queued": set, "current": str | None}
        self._peaks_cache: dict[tuple[str, int], list[float]] = {}
        jobs.register("narration", self._run_narration, lane="heavy")
        projects.narration = self                              # lets ProjectService delegate narration projects

    # ------------------------------------------------------------------ plumbing
    def lock(self, project_id: str) -> threading.RLock:
        with self._locks_guard:
            return self._locks.setdefault(project_id, threading.RLock())

    def dir(self, project_id: str) -> Path:
        return self.projects.dir(project_id)

    def get(self, project_id: str, *, refresh: bool = True) -> Project:
        p = self.projects.get(project_id, refresh=refresh)
        if p.kind != "narration":
            raise ValidationFailed("This is a scene project, not a narration project.",
                                   hint="Create a narration project to use phrase-level production.")
        return p

    # ------------------------------------------------------------------ creation
    def create(self, data: ProjectCreate) -> Project:
        now = utcnow_iso()
        pid = new_id("proj")
        defaults = self.get_settings().generation
        dflt = defaults.model_dump()
        dflt.pop("scene_pause_ms", None)
        params = GenerationParams(**dflt, profile_id=data.default_profile_id)
        if data.default_profile_id:
            params.mode = "clone"
        export_id = data.export_id.strip() or suggest_export_id(data.name)
        if not valid_export_id(export_id):
            raise ValidationFailed("The export id must be a lowercase slug such as \"csr-vs-ssr\".",
                                   hint="Use a-z, 0-9 and single hyphens; up to 64 characters.")
        proj = Project(id=pid, name=data.name.strip(), slug=sanitize_stem(data.name, default="project").replace(" ", "-").lower(),
                       kind="narration", default_profile_id=data.default_profile_id, params=params,
                       scene_pause_ms=defaults.scene_pause_ms, fps=self.get_settings().remotion_fps,
                       narration=NarrationSettings(language=data.language, export_id=export_id),
                       created_at=now, updated_at=now)
        self._load_script(proj, parse_script(data.script, group_by=data.group_by, max_chars=data.max_phrase_chars))
        self.projects.choose_engine(proj, data.engine, data.engine_settings)
        (self.dir(pid) / PHRASE_DIR).mkdir(parents=True)
        return self.projects.save(proj)

    # ------------------------------------------------------------------ converting a classic project
    def convert_classic(self, source_id: str, name: str = "", export_id: str = "") -> tuple[Project, dict[str, Any]]:
        """Make a NEW narration project from a classic scene project, reusing its existing audio (nothing is regenerated).

        The classic project is left untouched. Each classic scene becomes one scene holding one phrase (the scene's text and
        its stored clip), so the exported segments are exactly the audio the person already approved. A scene whose audio
        is current becomes a ready phrase; a scene with older audio is carried over as *outdated* (honest, never silently
        current); a scene with no audio becomes a pending phrase.
        """
        src = self.projects.get(source_id)
        if src.kind == "narration":
            raise ValidationFailed("This project is already a narration project.",
                                   hint="Open it and use the Export tab.")
        self.projects.require_not_running(source_id)
        usable = [s for s in src.scenes if s.text.strip()]
        if not usable:
            raise ValidationFailed("This project has no scene text to convert.")
        title = (name.strip() or f"{src.name} - narration")[:100]
        eid = export_id.strip() or suggest_export_id(src.name)
        if not valid_export_id(eid):
            raise ValidationFailed("The export id must be a lowercase slug such as \"csr-vs-ssr\".",
                                   hint="Use a-z, 0-9 and single hyphens; up to 64 characters.")
        now = utcnow_iso()
        pid = new_id("proj")
        text_all = " ".join(s.text for s in usable)
        has_khmer = any("\u1780" <= c <= "\u17ff" for c in text_all)
        has_latin = any(c.isascii() and c.isalpha() for c in text_all)
        language = "mixed" if has_khmer and has_latin else "km" if has_khmer else "en"
        proj = Project(id=pid, name=title, slug=sanitize_stem(title, default="project").replace(" ", "-").lower(),
                       kind="narration", default_profile_id=src.default_profile_id, params=src.params.model_copy(deep=True),
                       scene_pause_ms=src.scene_pause_ms, fps=src.fps, engine=src.engine,
                       engine_settings={k: dict(v) for k, v in src.engine_settings.items()},
                       narration=NarrationSettings(language=language, export_id=eid), created_at=now, updated_at=now)
        voxcpm = self.generation.engines.get("voxcpm2")
        out_dir = self.dir(pid)
        (out_dir / PHRASE_DIR).mkdir(parents=True)
        summary: dict[str, Any] = {"source_project_id": src.id, "source_name": src.name, "scenes": len(usable),
                                   "ready": 0, "outdated": 0, "pending": 0, "audio_copied": 0, "regenerated": 0}
        try:
            copies: list[tuple[str, Path, np.ndarray, int]] = []
            for i, ss in enumerate(usable, 1):
                sc = Scene(id=new_id("scn"), order=i, title=ss.title, pause_after_ms=ss.pause_after_ms,
                           profile_id=ss.profile_id, style_instruction=ss.style_instruction)
                ph = Phrase(id=self._next_phrase_id(proj), text=ss.text.strip())
                sc.phrases = [ph]
                proj.scenes.append(sc)
                clip = self.dir(src.id) / "scenes" / f"{ss.id}.wav"
                if ss.audio_file and clip.exists():
                    data, sr = audio.read_audio(clip)
                    data = audio.to_mono(data)
                    if data.shape[0] > 0:
                        copies.append((ph.id, out_dir / PHRASE_DIR / f"{ph.id}.wav", data, sr))
                        ph.audio_file = f"{PHRASE_DIR}/{ph.id}.wav"
                        ph.sample_rate, ph.frames = sr, int(data.shape[0])
                        ph.generation_seconds = ss.generation_seconds
                        bounds = detect_speech_bounds(data, sr)
                        ph.speech_start_sample, ph.speech_end_sample = (bounds if bounds else (None, None))
                        ph.peak_dbfs = peak_dbfs(data)
                        ph.generated_at = src.updated_at
                        ph.engine_name = ss.engine_name or voxcpm.audio_name()
                        ph.synthetic = ss.synthetic if ss.engine_name else voxcpm.is_synthetic()
                        ph.voice_id, ph.voice_label, ph.voice_settings = ss.voice_id, ss.voice_label, dict(ss.voice_settings)
                        ph.input_hash = self.phrase_hash(proj, sc, ph) if ss.status == "ready" else "imported-outdated"
                        summary["ready" if ss.status == "ready" else "outdated"] += 1
                        continue
                summary["pending"] += 1
            for _pid, dest, data, sr in copies:
                write_and_verify(dest, data, sr, 24)                 # written and read back before the project exists
                summary["audio_copied"] += 1
            return self.projects.save(proj), summary
        except Exception:
            shutil.rmtree(out_dir, ignore_errors=True)               # a failed conversion leaves nothing half-made
            raise

    def _next_phrase_id(self, p: Project) -> str:
        used = {ph.id for s in p.scenes for ph in s.phrases}
        while True:
            pid = f"p{p.next_phrase_number:03d}"
            p.next_phrase_number += 1
            if pid not in used:
                return pid

    def _load_script(self, p: Project, parsed: list[ParsedScene]) -> None:
        for i, ps in enumerate(parsed, 1):
            sc = Scene(id=new_id("scn"), order=i, title=ps.title, scene_key=ps.key)
            sc.phrases = [Phrase(id=self._next_phrase_id(p), text=t) for t in ps.phrases]
            p.scenes.append(sc)

    def split_preview(self, script: str, group_by: str, max_chars: int) -> list[dict[str, Any]]:
        """What pasting this script would create (nothing is saved)."""
        parsed = parse_script(script, group_by=group_by, max_chars=max_chars)
        return [{"title": s.title, "scene_key": s.key, "phrases": s.phrases} for s in parsed]

    def import_script(self, project_id: str, script: str, group_by: str, max_chars: int, *, replace: bool) -> Project:
        with self.lock(project_id):
            p = self.get(project_id, refresh=False)
            parsed = parse_script(script, group_by=group_by, max_chars=max_chars)
            if not parsed:
                raise ValidationFailed("There is no text to split into phrases.")
            if replace:
                self._delete_files(p, [ph.id for s in p.scenes for ph in s.phrases])
                p.scenes = []
            self._load_script(p, parsed)
            for i, s in enumerate(p.scenes, 1):
                s.order = i
            self.projects.save(p)
        return self.get(project_id)

    # ------------------------------------------------------------------ settings
    def update_settings(self, project_id: str, new: NarrationSettings) -> Project:
        if new.export_id and not valid_export_id(new.export_id):
            raise ValidationFailed("The export id must be a lowercase slug such as \"csr-vs-ssr\".",
                                   hint="Use a-z, 0-9 and single hyphens; up to 64 characters.")
        with self.lock(project_id):
            p = self.get(project_id, refresh=False)
            p.narration = new
            self.projects.save(p)
        return self.get(project_id)

    # ------------------------------------------------------------------ structure editing
    def replace_structure(self, project_id: str, data: StructureReplace) -> tuple[Project, dict[str, str]]:
        """Id-merge the whole script: existing ids keep their audio, new phrases get fresh ids, removed ones lose audio."""
        with self.lock(project_id):
            p = self.get(project_id, refresh=False)
            old_scenes = {s.id: s for s in p.scenes}
            old_phrases = {ph.id: ph for s in p.scenes for ph in s.phrases}
            seen_phrases: set[str] = set()
            id_map: dict[str, str] = {}
            new_scenes: list[Scene] = []
            for i, si in enumerate(data.scenes, 1):
                if si.scene_key and not valid_scene_key(si.scene_key):
                    raise ValidationFailed(f"Scene id \"{si.scene_key}\" is not valid.",
                                           hint="Use 1-64 letters, digits, \"-\" or \"_\", starting with a letter or digit.")
                base = old_scenes.get(si.id or "")
                scene = (base.model_copy(update={"order": i, "title": si.title, "scene_key": si.scene_key,
                                                  "pause_after_ms": si.pause_after_ms}) if base
                         else Scene(id=new_id("scn"), order=i, title=si.title, scene_key=si.scene_key,
                                    pause_after_ms=si.pause_after_ms))
                phrases: list[Phrase] = []
                for pi in si.phrases:
                    old = old_phrases.get(pi.id or "")
                    if old is not None and old.id not in seen_phrases:
                        seen_phrases.add(old.id)
                        ph = old.model_copy(update={
                            "text": pi.text, "caption_text": (pi.caption_text or None), "engine_text": (pi.engine_text or None),
                            "pronunciation": pi.pronunciation, "pause_after_ms": pi.pause_after_ms, "profile_id": pi.profile_id,
                            "style_instruction": pi.style_instruction, "seed": pi.seed,
                            "trim_start_ms": pi.trim_start_ms, "trim_end_ms": pi.trim_end_ms})
                    else:
                        ph = Phrase(id=self._next_phrase_id(p), text=pi.text, caption_text=pi.caption_text or None,
                                    engine_text=pi.engine_text or None, pronunciation=pi.pronunciation,
                                    pause_after_ms=pi.pause_after_ms, profile_id=pi.profile_id,
                                    style_instruction=pi.style_instruction, seed=pi.seed,
                                    trim_start_ms=pi.trim_start_ms, trim_end_ms=pi.trim_end_ms)
                        if pi.client_key:
                            id_map[pi.client_key] = ph.id
                    phrases.append(ph)
                if si.client_key and not base:
                    id_map[si.client_key] = scene.id
                scene.phrases = phrases
                new_scenes.append(scene)
            removed = set(old_phrases) - {ph.id for s in new_scenes for ph in s.phrases}
            p.scenes = new_scenes
            self.projects.save(p)
            self._delete_files(p, sorted(removed))
        return self.get(project_id), id_map

    def _delete_files(self, p: Project, phrase_ids: list[str]) -> None:
        for pid in phrase_ids:
            (self.dir(p.id) / PHRASE_DIR / f"{pid}.wav").unlink(missing_ok=True)
            self.projects.store_originals(self.dir(p.id) / PHRASE_DIR, pid, [])

    # ------------------------------------------------------------------ text → what the engine receives
    def effective_params(self, p: Project, scene: Scene, ph: Phrase) -> GenerationParams:
        params = p.params.model_copy(deep=True)
        pid = ph.profile_id or scene.profile_id or p.default_profile_id
        params.profile_id = pid
        if pid and params.mode in ("standard", "voice_design"):
            params.mode = "clone"
        style = ph.style_instruction.strip() or scene.style_instruction.strip()
        if style:
            params.style_instruction = style
        if ph.seed is not None:
            params.seed = ph.seed
        return params

    def spoken_text(self, params: GenerationParams, ph: Phrase,
                    entries: list[PronunciationEntry] | None = None) -> tuple[str, list[AppliedTerm], str]:
        """(text sent to the engine, terms that were replaced, source). The three representations of a phrase:
        ``text`` (script), ``caption_text`` (what is shown) and this (what is spoken)."""
        if (ph.engine_text or "").strip():
            return ph.engine_text.strip(), [], "engine_text"          # type: ignore[union-attr]
        if entries is None:
            entries = [e for e in self.pronunciation.load().entries if e.enabled] if params.use_pronunciation else []
        hints = [PronunciationEntry(written=h.term, spoken=h.spoken, case_sensitive=h.case_sensitive, whole_word=h.whole_word)
                 for h in ph.pronunciation]
        hint_terms = {h.written.lower() for h in hints}
        combined = hints + [e for e in entries if e.written.lower() not in hint_terms]
        text, applied = apply_pronunciation_detailed(ph.text.strip(), combined)
        relabelled = [AppliedTerm(a.term, a.spoken, "phrase" if a.term.lower() in hint_terms else "dictionary") for a in applied]
        return text, relabelled, ("pronunciation" if applied else "text")

    def phrase_hash(self, p: Project, scene: Scene, ph: Phrase, *, entries: list[PronunciationEntry] | None = None,
                    cache: dict[str, Any] | None = None) -> str:
        """Everything that shapes the audio. Caption text, pauses and trims are deliberately NOT part of it."""
        engine = self.projects.engine_for(p)
        params = engine.run_params(self.effective_params(p, scene, ph))
        spoken, _, _ = self.spoken_text(params, ph, entries)
        signature = engine.signature(params, self.projects.settings_for(p, engine), cache if cache is not None else {})
        payload = {"engine": engine.audio_name(), "spoken": spoken, **signature}
        if p.narration.single_take_phrases:
            payload["single_take"] = True
        return hashlib.sha1(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]

    # ------------------------------------------------------------------ state
    def refresh(self, p: Project) -> None:
        """Compute every phrase's state from disk and from the running job (never stored, so it cannot go stale)."""
        entries = [e for e in self.pronunciation.load().entries if e.enabled]
        cache: dict[str, Any] = {}
        active = self._active.get(p.id) or {}
        for scene in p.scenes:
            for ph in scene.phrases:
                ph.voice_changed = False
                if not is_speakable(ph):
                    ph.state = "empty"
                    continue
                if ph.id == active.get("current"):
                    ph.state = "generating"
                    continue
                if ph.id in active.get("queued", ()):
                    ph.state = "queued"
                    continue
                f = self.dir(p.id) / PHRASE_DIR / f"{ph.id}.wav"
                if not ph.audio_file or not f.exists():
                    ph.state = "failed" if ph.error else "pending"
                    continue
                try:
                    engine = self.projects.engine_for(p)
                    params = self.effective_params(p, scene, ph)
                    voice_id, _ = engine.voice_identity(params, self.projects.settings_for(p, engine))
                    ph.voice_changed = self.projects.voice_differs(engine, voice_id, ph.engine_name, ph.voice_id)
                    use = entries if params.use_pronunciation else []
                    current = ph.input_hash == self.phrase_hash(p, scene, ph, entries=use, cache=cache)
                except AppError:                          # unknown engine or damaged settings: never claim "current"
                    current = False
                ph.state = "failed" if ph.error else "ready" if current else "outdated"

    def stats(self, p: Project) -> dict[str, int]:
        counts: dict[str, int] = {}
        for s in p.scenes:
            for ph in s.phrases:
                counts[ph.state] = counts.get(ph.state, 0) + 1
        counts["total"] = sum(1 for s in p.scenes for ph in s.phrases if ph.state != "empty")
        return counts

    def phrase_details(self, project_id: str) -> dict[str, Any]:
        """Per-phrase view of the three text representations, for the pronunciation panel."""
        p = self.get(project_id)
        entries = [e for e in self.pronunciation.load().entries if e.enabled]
        out: list[dict[str, Any]] = []
        for s in p.scenes:
            for ph in s.phrases:
                if not is_speakable(ph):
                    continue
                params = self.effective_params(p, s, ph)
                spoken, applied, source = self.spoken_text(params, ph, entries if params.use_pronunciation else [])
                covered = [PronunciationEntry(written=a.term, spoken=a.spoken) for a in applied]
                out.append({"id": ph.id, "text": ph.text, "caption_text": ph.caption_text or ph.text, "spoken_text": spoken,
                            "spoken_source": source,
                            "applied": [{"term": a.term, "spoken": a.spoken, "source": a.source} for a in applied],
                            "unresolved_terms": [] if source == "engine_text" else uncovered_terms(ph.text, entries + covered)})
        return {"phrases": out, "note": "Unresolved terms are suggestions only: this app cannot know how a term should be pronounced."}

    # ------------------------------------------------------------------ editing helpers used by the job
    def _update_phrase(self, project_id: str, phrase_id: str, **fields: Any) -> bool:
        with self.lock(project_id):
            p = self.projects.get(project_id, refresh=False)
            for s in p.scenes:
                for ph in s.phrases:
                    if ph.id == phrase_id:
                        for k, v in fields.items():
                            setattr(ph, k, v)
                        self.projects.save(p)
                        return True
        return False

    # ------------------------------------------------------------------ generation
    def submit_generate(self, project_id: str, req: NarrationGenerateRequest) -> dict[str, Any]:
        p = self.get(project_id)
        speakable_ids = {ph.id for s in p.scenes for ph in speakable(s)}
        if not speakable_ids:
            raise ValidationFailed("There is no narration text to generate.", hint="Add or paste the script first.")
        if req.phrase_ids is not None:
            unknown = set(req.phrase_ids) - speakable_ids
            if unknown:
                raise ValidationFailed("Some selected phrases no longer exist or have no text.")
            if not req.phrase_ids:
                raise ValidationFailed("No phrases are selected.")
        engine = self.projects.engine_for(p)
        settings = self.projects.settings_for(p, engine)
        for s in p.scenes:                                        # fail fast on voice problems before queueing
            first = next(iter(speakable(s)), None)
            if first:
                engine.select_voice(engine.run_params(self.effective_params(p, s, first)), settings)
                break
        engine.ensure_ready()
        self.require_not_running(project_id)
        targets = self._targets(p, req)
        if not targets:
            return {"status": "nothing_to_do", "message": "Every phrase already has current audio."}
        if not req.allow_mixed:
            self.projects.require_consistent_voices(
                set(targets), [(ph.id, ph.voice_changed, ph.voice_label) for s in p.scenes for ph in s.phrases])
        self._active[project_id] = {"queued": set(targets), "current": None}
        try:
            job = self.jobs.submit("narration", f"Narration: {p.name}", {"project_id": p.id, **req.model_dump()})
        except BaseException:
            self._active.pop(project_id, None)
            raise
        return job.model_dump(mode="json")

    def _targets(self, p: Project, req: NarrationGenerateRequest) -> list[str]:
        out: list[str] = []
        for s in p.scenes:
            for ph in speakable(s):
                if req.phrase_ids is not None:
                    if ph.id in req.phrase_ids:
                        out.append(ph.id)
                elif req.force or ph.state != "ready":
                    out.append(ph.id)
        return out

    def require_not_running(self, project_id: str) -> None:
        for j in self.jobs.list(active_only=True):
            if j.kind == "narration" and j.request.get("project_id") == project_id:
                raise Conflict("Narration is already being generated for this project.",
                               hint="Wait for the job to finish or cancel it.")

    def _run_narration(self, ctx: JobContext, request: dict[str, Any]) -> None:
        req = NarrationGenerateRequest(phrase_ids=request.get("phrase_ids"), force=request.get("force", False))
        pid = request["project_id"]
        failures: list[str] = []
        try:
            p = self.get(pid)
            ids = self._targets(p, req)
            self._active[pid] = {"queued": set(ids), "current": None}
            ctx.stage("preparing", f"{len(ids)} phrase(s) to generate")
            if not ids:
                ctx.set_result(project_id=pid, generated=0, failed=0)
                return
            engine = self.projects.engine_for(p)
            ctx.set_runtime(engine.prepare(ctx, engine.run_params(p.params)))
            gen_total = audio_total = 0.0
            done = network_failures = 0
            skipped: list[str] = []
            for k, phrase_id in enumerate(ids):
                ctx.check_cancel()
                self._active[pid]["queued"].discard(phrase_id)
                self._active[pid]["current"] = phrase_id
                ctx.stage("generating", f"Phrase {k + 1} of {len(ids)}", k / len(ids))
                try:
                    dur, gen_s = self._generate_phrase(ctx, pid, phrase_id, (k / len(ids), (k + 1) / len(ids)),
                                                      f"Phrase {k + 1}/{len(ids)}: ")
                    gen_total += gen_s
                    audio_total += dur
                    done += 1
                    network_failures = 0
                except AppError as exc:
                    # one bad phrase never discards the others; its previous audio (if any) stays untouched
                    message = exc.message + (f" — {exc.hint}" if exc.hint else "")
                    self._update_phrase(pid, phrase_id, error=message)
                    failures.append(phrase_id)
                    ctx.log(f"{phrase_id} failed: {message}")
                    network_failures = network_failures + 1 if exc.code in NETWORK_CODES else 0
                    if exc.code in STOP_BATCH_CODES or network_failures >= MAX_NETWORK_FAILURES:
                        skipped = ids[k + 1:]
                        if skipped:
                            ctx.log(f"Stopping: the speech service is not reachable. {len(skipped)} phrase(s) were not attempted.")
                        break
                finally:
                    self._active[pid]["current"] = None
            if audio_total:
                ctx.set_metrics(audio_duration_s=audio_total, generation_s=gen_total)
            ctx.set_result(project_id=pid, generated=done, failed=len(failures), failed_phrase_ids=failures,
                           not_attempted=len(skipped))
            if failures:
                raise AppError(f"{len(failures)} phrase(s) could not be generated; {done} succeeded"
                               + (f", {len(skipped)} not attempted." if skipped else "."),
                               hint="Open the failed phrases to read the reason, then press Regenerate on them.",
                               code="phrases_failed")
        finally:
            self._active.pop(pid, None)
            shutil.rmtree(self.dir(pid) / "work", ignore_errors=True)

    def _generate_phrase(self, ctx: JobContext, pid: str, phrase_id: str, rng: tuple[float, float], label: str) -> tuple[float, float]:
        p = self.get(pid, refresh=False)
        found = next(((s, ph) for s in p.scenes for ph in s.phrases if ph.id == phrase_id), None)
        if found is None:
            return 0.0, 0.0                                       # deleted while queued
        scene, ph = found
        engine = self.projects.engine_for(p)
        params = engine.run_params(self.effective_params(p, scene, ph))
        voice = engine.select_voice(params, self.projects.settings_for(p, engine))
        entries = [e for e in self.pronunciation.load().entries if e.enabled] if params.use_pronunciation else []
        spoken, _, _ = self.spoken_text(params, ph, entries)
        input_hash = self.phrase_hash(p, scene, ph, entries=entries)
        # The text is already final: stop the shared pipeline from applying the dictionary a second time.
        run_params = params.model_copy(update={"use_pronunciation": False})
        work = self.dir(pid) / "work" / phrase_id
        out = self.generation.synthesize_script(ctx, spoken, run_params, voice, engine=engine, work_dir=work, tag="ph",
                                                progress_range=rng, label=label,
                                                single_take=p.narration.single_take_phrases)
        data = out.data
        final = self.dir(pid) / PHRASE_DIR / f"{phrase_id}.wav"
        tmp = work / "phrase.wav"
        write_and_verify(tmp, data, out.sr, 24)                    # written and read back before it can replace anything
        final.parent.mkdir(parents=True, exist_ok=True)
        tmp.replace(final)
        self.projects.store_originals(final.parent, phrase_id, out.sources)
        bounds = detect_speech_bounds(data, out.sr)
        stored = self._update_phrase(
            pid, phrase_id, audio_file=f"{PHRASE_DIR}/{phrase_id}.wav", sample_rate=out.sr, frames=int(data.shape[0]),
            input_hash=input_hash, engine_name=engine.audio_name(), synthetic=engine.is_synthetic(),
            voice_id=voice.voice_id, voice_label=voice.label, voice_settings=voice.settings,
            generation_seconds=round(out.generation_seconds, 2), generated_at=utcnow_iso(),
            speech_start_sample=bounds[0] if bounds else None, speech_end_sample=bounds[1] if bounds else None,
            peak_dbfs=peak_dbfs(data), error=None)
        if not stored:
            final.unlink(missing_ok=True)                           # the phrase was deleted while it was generating
            self.projects.store_originals(final.parent, phrase_id, [])
        shutil.rmtree(work, ignore_errors=True)
        dur = data.shape[0] / out.sr
        ctx.log(f"{phrase_id}: {dur:.2f}s of audio")
        return dur, out.generation_seconds

    # ------------------------------------------------------------------ timeline / preview
    def timeline(self, project_id: str) -> dict[str, Any]:
        p = self.get(project_id)
        tl = build_timeline(p)
        sig = timeline_signature(p, tl, self._mtimes(p)) if tl else None
        out = timeline_json(p, tl, sig)
        out["states"] = self.stats(p)
        out["can_export"] = not self.readiness(p, tl).errors
        return out

    def _mtimes(self, p: Project) -> dict[str, int]:
        out: dict[str, int] = {}
        for s in p.scenes:
            for ph in s.phrases:
                f = self.dir(p.id) / PHRASE_DIR / f"{ph.id}.wav"
                if f.exists():
                    out[ph.id] = f.stat().st_mtime_ns
        return out

    def render(self, p: Project, tl: Timeline, *, max_frames: int | None = None) -> Rendered:
        """Assemble, enhance, then apply the project's measured gain and optional limiter."""
        data, clips = assemble(self.dir(p.id), tl, max_frames=max_frames)
        entries = tl.entries[:len(clips)]
        if p.narration.enhancement.enabled:
            filtered = audio_enhancement.enhance(data, tl.sample_rate, p.narration.enhancement)
            # Keep the timeline's inserted pauses and lead/trail at digital zero.
            for e in entries:
                data[e.start:e.end] = filtered[e.start:e.end]
            clips = [data[e.start:e.end] for e in entries]
        target = p.narration.loudness_target_lufs
        peak = peak_dbfs(data)
        if target is None:
            return Rendered(data, clips, 0.0, None, False, peak)
        self.paths.temp.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.paths.temp) as td:
            probe = Path(td) / "measure.wav"
            write_and_verify(probe, data, tl.sample_rate, 24)
            measured = measure_loudness(probe)
        gain, limited = loudness_gain(measured, peak, target)
        use_limiter = p.narration.peak_limiter and measured is not None and peak is not None
        ceiling = PEAK_CEILING_DBFS
        if use_limiter:
            wanted = target - measured
            if p.narration.gentle_voice_limits:
                ceiling = -1.5
                gain = min(wanted, 12.0, ceiling - peak + 1.5)
            else:
                gain = round(min(wanted, ceiling - peak + MAX_LIMITING_DB), 3)
            limited = gain < wanted
        if gain:
            data *= np.float32(10 ** (gain / 20))
            clips = [data[e.start:e.end] for e in entries]
        info = None
        if use_limiter:
            data, reduction, share = limit_peaks(data, tl.sample_rate, ceiling_db=ceiling)
            clips = [data[e.start:e.end] for e in entries]
            info = {"ceilingDbfs": ceiling, "maxReductionDb": reduction, "reducedFraction": share}
        return Rendered(data, clips, gain, measured, limited, peak_dbfs(data), info)

    def compare_enhancement(self, project_id: str, settings: NarrationEnhancementPreview) -> tuple[np.ndarray, np.ndarray, int]:
        with self.lock(project_id):
            p = self.get(project_id)
            tl = build_timeline(p)
            if tl is None:
                raise NotFound("Nothing has been generated yet.", hint="Generate at least one phrase first.")
            # Keep enough initial speech to compare even when a project has a long leading pause.
            cap = tl.entries[0].start + 15 * tl.sample_rate
            offset = tl.entries[0].start
            if "loudness_target_lufs" in settings.model_fields_set:
                p.narration.loudness_target_lufs = settings.loudness_target_lufs
            if "peak_limiter" in settings.model_fields_set:
                p.narration.peak_limiter = settings.peak_limiter
            if "gentle_voice_limits" in settings.model_fields_set:
                p.narration.gentle_voice_limits = settings.gentle_voice_limits
            p.narration.enhancement = AudioEnhancement()
            original = self.render(p, tl, max_frames=cap)
            p.narration.enhancement = AudioEnhancement(engine=settings.engine, preset=settings.preset, voice_eq=settings.voice_eq)
            improved = self.render(p, tl, max_frames=cap)
            return original.data[offset:], improved.data[offset:], tl.sample_rate

    def preview_path(self, project_id: str) -> Path:
        with self.lock(project_id):
            p = self.get(project_id)
            tl = build_timeline(p)
            if tl is None:
                raise NotFound("Nothing has been generated yet.", hint="Generate at least one phrase first.")
            sig = timeline_signature(p, tl, self._mtimes(p))
            folder = self.dir(p.id) / PREVIEW_DIR
            target = folder / f"narration-{sig}.wav"
            if not target.exists():
                r = self.render(p, tl)
                folder.mkdir(parents=True, exist_ok=True)
                part = folder / f".narration-{sig}.part.wav"
                write_and_verify(part, r.data, tl.sample_rate, p.narration.bit_depth)
                for old in folder.glob("narration-*.wav"):
                    old.unlink(missing_ok=True)
                part.replace(target)
            return target

    def phrase_audio_path(self, project_id: str, phrase_id: str, *, trimmed: bool) -> Path:
        p = self.get(project_id, refresh=False)
        ph = next((x for s in p.scenes for x in s.phrases if x.id == phrase_id), None)
        if ph is None:
            raise NotFound("Phrase not found.")
        raw = self.dir(p.id) / PHRASE_DIR / f"{phrase_id}.wav"
        if not ph.audio_file or not raw.exists():
            raise NotFound("This phrase has not been generated yet.")
        if not trimmed or not (ph.trim_start_ms or ph.trim_end_ms):
            return raw
        tl = build_timeline(p)
        e = next((x for x in (tl.entries if tl else []) if x.id == phrase_id), None)
        if e is None:
            return raw
        from .narration_audio import load_clip
        folder = self.dir(p.id) / PREVIEW_DIR
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / f"phrase-{phrase_id}-{ph.trim_start_ms}-{ph.trim_end_ms}-{raw.stat().st_mtime_ns}.wav"
        if not out.exists():
            for old in folder.glob(f"phrase-{phrase_id}-*.wav"):
                old.unlink(missing_ok=True)
            audio.write_wav(out, load_clip(self.dir(p.id), e), tl.sample_rate, subtype="PCM_24")
        return out

    def peaks(self, project_id: str, bins: int) -> dict[str, Any]:
        """Real waveform of the assembled narration (max absolute sample per bin), for the timeline display."""
        path = self.preview_path(project_id)
        key = (path.name, bins)
        if key not in self._peaks_cache:
            if len(self._peaks_cache) > 16:
                self._peaks_cache.clear()
            data, sr = audio.read_audio(path)
            mono = np.abs(audio.to_mono(data)[:, 0])
            edges = np.linspace(0, mono.size, bins + 1, dtype=np.int64)
            self._peaks_cache[key] = [round(float(mono[a:b].max()) if b > a else 0.0, 4) for a, b in zip(edges[:-1], edges[1:])]
        return {"bins": bins, "peaks": self._peaks_cache[key], "signature": path.stem.removeprefix("narration-")}

    # ------------------------------------------------------------------ readiness and validation
    def readiness(self, p: Project, tl: Timeline | None) -> contract.Report:
        rep = contract.Report()
        st = p.narration
        if not any(speakable(s) for s in p.scenes):
            rep.err("no-phrases", "script", "The script has no phrases yet.")
            return rep
        if not valid_export_id(st.export_id):
            rep.err("invalid-export-id", "narration.export_id",
                    'The export id must be a lowercase slug such as "csr-vs-ssr" (a-z, 0-9, single hyphens).')
        keys = [s.scene_key for s in p.scenes if speakable(s) and s.scene_key]
        for k in keys:
            if not valid_scene_key(k):
                rep.err("invalid-scene-id", "scenes", f'Scene id "{k}" is not valid (letters, digits, "-" or "_").')
        for k in sorted({k for k in keys if keys.count(k) > 1}):
            rep.err("duplicate-scene-id", "scenes", f'Scene id "{k}" is used by more than one scene.')
        titles = [s for s in p.scenes if speakable(s)]
        if keys and len(keys) < len(titles):
            rep.warn("partial-scene-ids", "scenes", "Only some scenes have a scene id.")
        for s in p.scenes:
            for ph in speakable(s):
                if ph.state != "ready":
                    label = {"pending": "has no audio yet", "outdated": "changed since its audio was generated",
                             "failed": f"failed: {ph.error or 'unknown error'}", "queued": "is waiting to be generated",
                             "generating": "is being generated"}.get(ph.state, ph.state)
                    rep.err("phrase-not-ready", ph.id, f"Phrase {ph.id} {label}.")
        if tl is not None and tl.entries and any(e.phrase.synthetic for e in tl.entries):
            rep.warn("synthetic-audio", "audio",
                     "Some audio comes from a test engine, not real speech. The package will be marked synthetic.")
        return rep

    def validate(self, project_id: str) -> dict[str, Any]:
        """Dry run: everything that can be checked without writing the package."""
        p = self.get(project_id)
        tl = build_timeline(p)
        rep = self.readiness(p, tl)
        rep.check("Every phrase has current audio", not any(i.code == "phrase-not-ready" for i in rep.issues))
        id_codes = ("invalid-export-id", "invalid-scene-id", "duplicate-scene-id")
        rep.check("Export id and scene ids are valid", not any(i.code in id_codes for i in rep.issues))
        if tl is not None and not rep.errors:
            segs = segment_dicts(tl, scene_ids=any(e.scene.scene_key for e in tl.entries))
            doc = {"schemaVersion": contract.schema_version(), "projectId": p.narration.export_id, "title": p.name.strip(),
                   "language": p.narration.language,
                   "audio": {"file": "narration.wav", "durationMs": ms_at(tl.total, tl.sample_rate)}, "segments": segs}
            issues = contract.validate_document(doc)
            rep.issues.extend(issues)
            rep.check("Timing document passes the shared schema and cross-field rules", not any(i.severity == "error" for i in issues),
                      f"schema {contract.schema_version()}")
            texts = {"captions.srt": to_srt(segs), "captions.vtt": to_vtt(segs)}
            contract.check_subtitles(rep, doc, texts)
        out = rep.to_dict()
        out["contract"] = {"schema_version": contract.schema_version(), "schema_sha256": contract.schema_sha256(),
                           "source_commit": contract.contract_source()["sourceCommit"]}
        return out

    # ------------------------------------------------------------------ export
    def export(self, project_id: str, req: NarrationExportRequest) -> dict[str, Any]:
        with self.lock(project_id):
            p = self.get(project_id)
            tl = build_timeline(p)
            rep = self.readiness(p, tl)
            if rep.errors or tl is None:
                raise ValidationFailed("The narration is not ready to export.", hint=rep.errors[0].message if rep.errors else None,
                                       code="export_not_ready", details={"report": rep.to_dict()})
            st = p.narration
            opts = PackageOptions(
                audio_format=req.audio_format or st.audio_format, bit_depth=st.bit_depth, mp3_bitrate_kbps=st.mp3_bitrate_kbps,
                include_segment_files=st.include_segment_files if req.include_segment_files is None else req.include_segment_files,
                synthetic=any(e.phrase.synthetic for e in tl.entries),
                engine_name="+".join(sorted({e.phrase.engine_name or "voxcpm2" for e in tl.entries})))
            rendered = self.render(p, tl)
            if st.loudness_target_lufs is not None:
                opts.loudness = {"targetLufs": st.loudness_target_lufs, "measuredLufs": rendered.measured_lufs,
                                 "gainDb": rendered.gain_db, "peakLimited": rendered.limited}
                if rendered.limiter:
                    opts.loudness["limiter"] = rendered.limiter
            pron = self._package_pronunciation(p, tl)
            name = sanitize_stem(req.folder_name or st.export_id, default="narration").replace(" ", "-")
            self.paths.exports.mkdir(parents=True, exist_ok=True)
            dest = unique_path(safe_join(self.paths.exports, name))
            dest.mkdir(parents=True)
            zip_path: Path | None = None
            try:
                summary = write_package(dest, p, tl, rendered.data, rendered.clips, pron, opts)
                report = contract.validate_package(dest, private_markers=self._private_markers(p), expect_synthetic=opts.synthetic)
                if req.output in ("zip", "both"):
                    zip_path = unique_path(dest.with_suffix(".zip"))
                    self._write_zip(dest, zip_path)
                    zrep = contract.validate_zip(zip_path)
                    report.issues.extend(zrep.issues)
                    report.checks.extend(zrep.checks)
                    if zrep.ok:
                        self._check_zip_contents(zip_path, report, opts)
                if not report.ok:
                    raise ValidationFailed("The exported package failed validation, so it was not kept.",
                                           hint=report.errors[0].message, code="export_validation_failed",
                                           details={"report": report.to_dict()})
            except BaseException:
                shutil.rmtree(dest, ignore_errors=True)
                if zip_path:
                    zip_path.unlink(missing_ok=True)
                raise
            if req.output == "zip":
                shutil.rmtree(dest)                                  # only the verified archive is kept
            return self._export_result(p, dest, zip_path, req, summary, report, rendered, opts)

    def _write_zip(self, folder: Path, zip_path: Path) -> None:
        """Package files go at the top of the archive: Tech Video Studio's importer cannot unpack a wrapping folder."""
        part = zip_path.with_name(f".{zip_path.name}.part")
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(folder.rglob("*")):
                if f.is_file():
                    zf.write(f, f.relative_to(folder).as_posix())
        part.replace(zip_path)

    def _check_zip_contents(self, zip_path: Path, report: contract.Report, opts: PackageOptions) -> None:
        """Extract the archive somewhere temporary and run the full package validation on what comes out."""
        self.paths.temp.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.paths.temp) as td, zipfile.ZipFile(zip_path) as zf:
            zf.extractall(td)
            sub = contract.validate_package(Path(td), expect_synthetic=opts.synthetic)
            for i in sub.issues:
                if i.severity == "error":
                    report.err(i.code, f"zip:{i.path}", i.message)
            report.check("Archive extracts to a valid package", sub.ok)

    def _private_markers(self, p: Project) -> list[str]:
        markers = [str(self.paths.root)]
        for pid in {p.default_profile_id, *[ph.profile_id for s in p.scenes for ph in s.phrases], *[s.profile_id for s in p.scenes]}:
            if pid:
                markers.append(pid)
                try:
                    prof = self.generation.profiles.get(pid)
                    markers += [t.filename for t in prof.references if t.filename]
                    markers += [t.id for t in prof.references]
                except AppError:
                    continue
        return sorted({m for m in markers if m and len(m) > 3})

    def _package_pronunciation(self, p: Project, tl: Timeline) -> dict[str, list[dict[str, str]]]:
        """Only terms that were actually replaced in each phrase (never the whole dictionary)."""
        out: dict[str, list[dict[str, str]]] = {}
        entries = [e for e in self.pronunciation.load().entries if e.enabled]
        for e in tl.entries:
            params = self.effective_params(p, e.scene, e.phrase)
            _, applied, source = self.spoken_text(params, e.phrase, entries if params.use_pronunciation else [])
            if applied:
                out[e.id] = [{"term": a.term, "spoken": a.spoken} for a in applied]
        return out

    def _export_result(self, p: Project, dest: Path, zip_path: Path | None, req: NarrationExportRequest, summary: dict[str, Any],
                       report: contract.Report, rendered: Rendered, opts: PackageOptions) -> dict[str, Any]:
        kept = dest if req.output != "zip" else None
        target = display_path(kept or zip_path or dest, self.paths.root)
        cmd = str(contract.contract_source()["importCommand"]).replace("<package-folder-or-zip>", f'"{target}"')
        return {
            "folder": dest.name if kept else None, "path": target, "zip": zip_path.name if zip_path else None,
            "files": summary["files"], "duration_ms": summary["duration_ms"], "segments": summary["segments"],
            "sample_rate": summary["sample_rate"], "audio_file": summary["audio_file"], "synthetic": opts.synthetic,
            "loudness": opts.loudness, "validation": report.to_dict(),
            "contract": {"schema_version": contract.schema_version(), "schema_sha256": contract.schema_sha256(),
                         "source_commit": contract.contract_source()["sourceCommit"]},
            "import_command": cmd,
            "import_note": "Run it from the Tech Video Studio folder. Tech Video Studio's own importer is the final check.",
        }
