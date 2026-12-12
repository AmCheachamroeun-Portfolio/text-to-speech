"""Voice profiles, audio editor, text-to-speech, generations, history and jobs."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from ..api_common import discard, get_ctx, require_confirm, save_upload
from ..context import AppContext
from ..core.errors import NotFound, ValidationFailed
from ..core.safe import attachment_header, safe_join, sanitize_filename
from ..schemas import (
    AudioEnhancement,
    ExportRequest,
    ProfileCreate,
    ProfileUpdate,
    RenameRequest,
    SubtitleCue,
    TranscriptUpdate,
    TtsRequest,
)
from ..services import audio, audio_enhancement
from ..services.editor import ConcatRequest, ProcessRequest
from ..services.exports import ExportScene, ExportSource
from ..services.profiles import profile_summary
from ..services.subtitles import cues_to_json, split_cues_by_sentence, to_srt, to_vtt, validate_cues
from ..services.text import detect_language, segment_text

router = APIRouter()

DEFAULT_SAMPLE_TEXT = {
    "km": "សួស្តី នេះជាការសាកល្បងសំឡេងរបស់ខ្ញុំ។",
    "en": "Hello, this is a short test of my cloned voice.",
    "mixed": "Hello, នេះជាការសាកល្បង voice profile របស់ខ្ញុំ។",
}


# =============================================================================== profiles
@router.get("/profiles")
def list_profiles(q: str = "", ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    items, problems = ctx.profiles.list(q)
    return {"items": [profile_summary(p) for p in items], "problems": problems,
            "default_profile_id": ctx.settings.default_profile_id}


@router.post("/profiles")
def create_profile(data: ProfileCreate, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return profile_summary(ctx.profiles.create(data))


@router.post("/profiles/import")
def import_profile(file: UploadFile = File(...), ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    tmp, _ = save_upload(ctx, file, max_bytes=500 * 1024 * 1024)
    try:
        profile = ctx.profiles.import_zip(tmp.read_bytes())
    finally:
        discard(tmp)
    return profile_summary(profile)


class FromEditor(BaseModel):
    item_id: str
    version_id: str | None = None
    name: str = Field(min_length=1, max_length=80)
    description: str = ""
    language: Literal["km", "en", "mixed", "other"] = "mixed"
    transcript: str = ""
    consent_confirmed: bool = False


@router.post("/profiles/from-editor")
def profile_from_editor(body: FromEditor, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    """Create a profile from a (possibly trimmed/normalised) editor version. The untouched original is kept too."""
    item = ctx.editor.get(body.item_id)
    version = ctx.editor.version(item, body.version_id)
    profile = ctx.profiles.create(ProfileCreate(name=body.name, description=body.description, language=body.language,
                                                consent_confirmed=body.consent_confirmed))
    try:
        original = safe_join(ctx.editor._dir(item.id), item.original_file)  # noqa: SLF001
        _, warnings = ctx.profiles.add_reference(profile.id, ctx.editor.version_path(item, version),
                                                 original_name=item.original_file, transcript=body.transcript,
                                                 original_src=original)
    except Exception:
        ctx.profiles.delete(profile.id)
        raise
    out = profile_summary(ctx.profiles.get(profile.id))
    out["warnings"] = warnings
    return out


@router.get("/profiles/{profile_id}")
def get_profile(profile_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return profile_summary(ctx.profiles.get(profile_id))


@router.patch("/profiles/{profile_id}")
def update_profile(profile_id: str, data: ProfileUpdate, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return profile_summary(ctx.profiles.update(profile_id, data))


class ConsentBody(BaseModel):
    confirmed: bool = False


@router.post("/profiles/{profile_id}/confirm-consent")
def confirm_consent(profile_id: str, body: ConsentBody, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    if not body.confirmed:
        raise ValidationFailed("Please confirm that you own this voice or have permission to use it.",
                               hint="Send confirmed=true only after the user has agreed.")
    return profile_summary(ctx.profiles.confirm_consent(profile_id))


@router.delete("/profiles/{profile_id}")
def delete_profile(profile_id: str, confirm: bool = Query(False), ctx: AppContext = Depends(get_ctx)) -> dict[str, str]:
    require_confirm(confirm, "delete this voice profile and its recordings")
    ctx.profiles.delete(profile_id)
    if ctx.settings.default_profile_id == profile_id:
        ctx.update_settings(ctx.settings.model_copy(update={"default_profile_id": None}))
    return {"status": "deleted"}


@router.post("/profiles/{profile_id}/duplicate")
def duplicate_profile(profile_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return profile_summary(ctx.profiles.duplicate(profile_id))


@router.post("/profiles/{profile_id}/default")
def set_default_profile(profile_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    ctx.profiles.get(profile_id)
    ctx.update_settings(ctx.settings.model_copy(update={"default_profile_id": profile_id}))
    return {"default_profile_id": profile_id}


@router.post("/profiles/{profile_id}/references")
def add_reference(profile_id: str, file: UploadFile = File(...), transcript: str = Form(""),
                  ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    tmp, name = save_upload(ctx, file)
    try:
        profile, warnings = ctx.profiles.add_reference(profile_id, tmp, original_name=name, transcript=transcript)
    finally:
        discard(tmp)
    out = profile_summary(profile)
    out["warnings"] = warnings
    return out


@router.patch("/profiles/{profile_id}/references/{reference_id}")
def set_reference_transcript(profile_id: str, reference_id: str, data: TranscriptUpdate,
                             ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return profile_summary(ctx.profiles.set_transcript(profile_id, reference_id, data.transcript))


@router.delete("/profiles/{profile_id}/references/{reference_id}")
def delete_reference(profile_id: str, reference_id: str, confirm: bool = Query(False),
                     ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    require_confirm(confirm, "delete this recording")
    return profile_summary(ctx.profiles.delete_reference(profile_id, reference_id))


@router.get("/profiles/{profile_id}/references/{reference_id}/audio")
def reference_audio(profile_id: str, reference_id: str, original: bool = False,
                    ctx: AppContext = Depends(get_ctx)) -> FileResponse:
    p = ctx.profiles.get(profile_id)
    take = ctx.profiles.take(p, reference_id)
    if take is None:
        raise NotFound("Reference recording not found.")
    path = ctx.profiles.original_path(p, take) if original else ctx.profiles.reference_path(p, take.id)
    if path is None or not path.exists():
        raise NotFound("The audio file is missing from the profile folder.")
    return FileResponse(path)


@router.get("/audio-enhancement/engines")
def enhancement_engines() -> dict[str, str | None]:
    return audio_enhancement.availability()


@router.post("/profiles/{profile_id}/references/{reference_id}/enhancement")
def preview_reference_enhancement(profile_id: str, reference_id: str, settings: AudioEnhancement,
                                  ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    profile = ctx.profiles.get(profile_id)
    path = ctx.profiles.reference_path(profile, reference_id)
    if path is None or not path.is_file():
        raise NotFound("Reference recording not found.")
    source, sr = audio.read_audio(path)
    enhanced = audio_enhancement.enhance(source, sr, settings)
    return audio_enhancement.save_comparison(ctx.paths.temp, (profile_id, reference_id), source, enhanced, sr)


@router.get("/profiles/{profile_id}/references/{reference_id}/enhancement/{preview_id}/{variant}")
def reference_enhancement_audio(profile_id: str, reference_id: str, preview_id: str, variant: Literal["original", "enhanced"],
                                ctx: AppContext = Depends(get_ctx)) -> FileResponse:
    path = audio_enhancement.comparison_file(ctx.paths.temp, (profile_id, reference_id), preview_id, variant)
    return FileResponse(path, media_type="audio/wav")


class EnhancedProfileRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80, pattern=r"\S")


@router.post("/profiles/{profile_id}/references/{reference_id}/enhancement/{preview_id}/profile")
def save_enhanced_reference(profile_id: str, reference_id: str, preview_id: str, body: EnhancedProfileRequest,
                            ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    profile = ctx.profiles.get(profile_id)
    take = ctx.profiles.take(profile, reference_id)
    if take is None:
        raise NotFound("Reference recording not found.")
    source = ctx.profiles.original_path(profile, take)
    if not source.is_file():
        raise NotFound("The original recording is missing.", hint="Restore the original file before creating a new profile.")
    enhanced = audio_enhancement.comparison_file(ctx.paths.temp, (profile_id, reference_id), preview_id, "enhanced")
    created = ctx.profiles.create(ProfileCreate(name=body.name, description=profile.description, language=profile.language,
                                                consent_confirmed=profile.consent_confirmed))
    try:
        result, warnings = ctx.profiles.add_reference(created.id, enhanced, original_name=take.original_filename,
                                                      transcript=take.transcript, original_src=source)
    except Exception:
        ctx.profiles.delete(created.id)
        raise
    return {**profile_summary(result), "warnings": warnings}


@router.get("/profiles/{profile_id}/export")
def export_profile(profile_id: str, ctx: AppContext = Depends(get_ctx)) -> FileResponse:
    path = ctx.profiles.export_zip(profile_id)
    return FileResponse(path, filename=path.name, media_type="application/zip")


class SampleRequest(BaseModel):
    text: str = ""
    style_instruction: str = ""
    mode: Literal["clone", "clone_hifi"] = "clone"


@router.post("/profiles/{profile_id}/sample")
def profile_sample(profile_id: str, body: SampleRequest, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    profile = ctx.profiles.get(profile_id)
    text = body.text.strip() or DEFAULT_SAMPLE_TEXT.get(profile.language, DEFAULT_SAMPLE_TEXT["en"])
    params = ctx.settings.generation.model_dump()
    params.update(mode=body.mode, profile_id=profile_id, style_instruction=body.style_instruction)
    from ..schemas import GenerationParams
    meta, job = ctx.generation.submit_tts(TtsRequest(text=text, title=f"Test: {profile.name}", params=GenerationParams(**params)),
                                          kind="sample")
    return {"generation": meta.model_dump(mode="json"), "job": job.model_dump(mode="json")}


# =============================================================================== editor
@router.get("/editor/items")
def editor_items(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    items, problems = ctx.editor.list()
    return {"items": [i.model_dump(mode="json") for i in items], "problems": problems}


@router.post("/editor/items")
def editor_upload(file: UploadFile = File(...), name: str = Form(""), ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    tmp, original = save_upload(ctx, file)
    try:
        audio.check_extension(original)
        audio.validate_audio_file(tmp, min_seconds=0.2)
        item = ctx.editor.create_from_file(tmp, name=name or original.rsplit(".", 1)[0], original_name=original,
                                           source={"type": "upload"})
    finally:
        discard(tmp)
    return item.model_dump(mode="json")


class EditorImport(BaseModel):
    source: Literal["generation", "profile_reference", "scene", "narration"]
    id: str
    sub_id: str | None = None


@router.post("/editor/import")
def editor_import(body: EditorImport, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    if body.source == "generation":
        meta = ctx.generation.get(body.id)
        path, name = ctx.generation.audio_path(meta), meta.title
    elif body.source == "profile_reference":
        p = ctx.profiles.get(body.id)
        path = ctx.profiles.reference_path(p, body.sub_id)
        if path is None or not path.exists():
            raise NotFound("Reference recording not found.")
        name = f"{p.name} reference"
    elif body.source == "scene":
        proj = ctx.projects.get(body.id)
        path = ctx.projects.scene_audio_path(proj, body.sub_id or "")
        name = f"{proj.name} scene"
    else:
        proj = ctx.projects.get(body.id)
        if not proj.narration_file:
            raise NotFound("This project has no merged narration yet.")
        path, name = ctx.projects.dir(proj.id) / proj.narration_file, f"{proj.name} narration"
    item = ctx.editor.create_from_file(path, name=name, original_name=path.name,
                                       source={"type": body.source, "id": body.id})
    return item.model_dump(mode="json")


@router.post("/editor/concat")
def editor_concat(body: ConcatRequest, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.editor.concat(body).model_dump(mode="json")


@router.get("/editor/items/{item_id}")
def editor_item(item_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.editor.get(item_id).model_dump(mode="json")


@router.patch("/editor/items/{item_id}")
def editor_rename(item_id: str, body: RenameRequest, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.editor.rename(item_id, body.title).model_dump(mode="json")


@router.delete("/editor/items/{item_id}")
def editor_delete(item_id: str, confirm: bool = Query(False), ctx: AppContext = Depends(get_ctx)) -> dict[str, str]:
    require_confirm(confirm, "delete this audio item and all its versions")
    ctx.editor.delete(item_id)
    return {"status": "deleted"}


@router.post("/editor/items/{item_id}/process")
def editor_process(item_id: str, body: ProcessRequest, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.editor.process(item_id, body).model_dump(mode="json")


@router.get("/editor/items/{item_id}/original")
def editor_original(item_id: str, ctx: AppContext = Depends(get_ctx)) -> FileResponse:
    item = ctx.editor.get(item_id)
    return FileResponse(safe_join(ctx.editor._dir(item.id), item.original_file))  # noqa: SLF001


@router.get("/editor/items/{item_id}/versions/{version_id}/audio")
def editor_audio(item_id: str, version_id: str, ctx: AppContext = Depends(get_ctx)) -> FileResponse:
    item = ctx.editor.get(item_id)
    return FileResponse(ctx.editor.version_path(item, ctx.editor.version(item, version_id)), media_type="audio/wav")


@router.get("/editor/items/{item_id}/versions/{version_id}/peaks")
def editor_peaks(item_id: str, version_id: str, buckets: int = Query(1200, ge=100, le=8000),
                 ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    item = ctx.editor.get(item_id)
    v = ctx.editor.version(item, version_id)
    return {"duration_s": v.duration_s, "peaks": audio.waveform_peaks(ctx.editor.version_path(item, v), buckets)}


@router.get("/editor/items/{item_id}/versions/{version_id}/info")
def editor_info(item_id: str, version_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.editor.describe(item_id, version_id)


@router.get("/editor/items/{item_id}/versions/{version_id}/download")
def editor_download(item_id: str, version_id: str, format: Literal["wav", "mp3"] = "wav",
                    bitrate: int = Query(192, ge=64, le=320), ctx: AppContext = Depends(get_ctx)) -> FileResponse:
    item = ctx.editor.get(item_id)
    path = ctx.editor.render(item_id, version_id, format, bitrate)
    return FileResponse(path, filename=sanitize_filename(f"{item.name}-{version_id}.{format}"),
                        media_type="audio/mpeg" if format == "mp3" else "audio/wav")


class EditorExport(BaseModel):
    format: Literal["wav", "mp3"] = "wav"
    bitrate: int = Field(192, ge=64, le=320)


@router.post("/editor/items/{item_id}/versions/{version_id}/export")
def editor_export(item_id: str, version_id: str, body: EditorExport, ctx: AppContext = Depends(get_ctx)) -> dict[str, str]:
    dest = ctx.editor.export(item_id, version_id, body.format, ctx.paths.exports, body.bitrate)
    from ..services.exports import display_path
    return {"path": display_path(dest, ctx.paths.root), "file": dest.name}


# =============================================================================== text-to-speech
class TextBody(BaseModel):
    text: str = Field("", max_length=200_000)
    engine: str = Field("voxcpm2", max_length=40)      # estimates are learned per engine


@router.post("/tts/estimate")
def tts_estimate(body: TextBody, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    out = ctx.generation.estimate(body.text, body.engine)
    out["language"] = detect_language(body.text)
    return out


@router.post("/tts/segments")
def tts_segments(body: TextBody) -> dict[str, Any]:
    segs = segment_text(body.text)
    return {"count": len(segs), "segments": [{"text": s.text, "kind": s.kind, "paragraph_end": s.paragraph_end} for s in segs[:200]]}


@router.post("/tts")
def tts(body: TtsRequest, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    meta, job = ctx.generation.submit_tts(body)
    return {"generation": meta.model_dump(mode="json"), "job": job.model_dump(mode="json")}


# =============================================================================== generations
def _gen_response(ctx: AppContext, gen_id: str) -> dict[str, Any]:
    meta = ctx.generation.get(gen_id)
    out = meta.model_dump(mode="json")
    out["audio_available"] = bool(meta.audio_file) and (ctx.generation.dir(meta.id) / (meta.audio_file or "x")).exists()
    return out


@router.get("/generations/{gen_id}")
def get_generation(gen_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return _gen_response(ctx, gen_id)


@router.patch("/generations/{gen_id}")
def rename_generation(gen_id: str, body: RenameRequest, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    ctx.generation.rename(gen_id, body.title)
    return _gen_response(ctx, gen_id)


@router.delete("/generations/{gen_id}")
def delete_generation(gen_id: str, confirm: bool = Query(False), ctx: AppContext = Depends(get_ctx)) -> dict[str, str]:
    require_confirm(confirm, "delete this generation and its audio")
    ctx.generation.delete(gen_id)
    return {"status": "deleted"}


@router.get("/generations/{gen_id}/audio")
def generation_audio(gen_id: str, format: Literal["wav", "mp3"] = "wav", ctx: AppContext = Depends(get_ctx)) -> FileResponse:
    meta = ctx.generation.get(gen_id)
    path = ctx.generation.audio_path(meta, format)
    return FileResponse(path, media_type="audio/mpeg" if format == "mp3" else "audio/wav")


@router.get("/generations/{gen_id}/peaks")
def generation_peaks(gen_id: str, buckets: int = Query(1200, ge=100, le=8000), ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    meta = ctx.generation.get(gen_id)
    return {"duration_s": meta.duration_s, "peaks": audio.waveform_peaks(ctx.generation.audio_path(meta), buckets)}


@router.get("/generations/{gen_id}/download")
def generation_download(gen_id: str, format: Literal["wav", "mp3", "zip"] = "wav",
                        ctx: AppContext = Depends(get_ctx)) -> FileResponse:
    meta = ctx.generation.get(gen_id)
    stem = sanitize_filename(meta.title, default="narration")
    if format == "zip":
        pkg = _export_generation(ctx, gen_id, ExportRequest(folder_name=f"download-{gen_id}", zip_package=True))
        return FileResponse(ctx.exports.zip_of(pkg["zip"]), filename=f"{stem}.zip", media_type="application/zip")
    if format == "mp3" and not meta.mp3_file:
        mp3 = ctx.generation.dir(gen_id) / "output.mp3"
        audio.encode_mp3(ctx.generation.audio_path(meta), mp3, 320 if ctx.settings.default_quality == "high" else 192)
        meta.mp3_file = "output.mp3"
        ctx.generation.save(meta)
    path = ctx.generation.audio_path(meta, format)
    return FileResponse(path, filename=f"{stem}.{format}", media_type="audio/mpeg" if format == "mp3" else "audio/wav")


@router.post("/generations/{gen_id}/regenerate")
def regenerate(gen_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    meta, job = ctx.generation.regenerate(gen_id)
    return {"generation": meta.model_dump(mode="json"), "job": job.model_dump(mode="json")}


def _generation_source(ctx: AppContext, gen_id: str) -> ExportSource:
    meta = ctx.generation.get(gen_id)
    wav = ctx.generation.audio_path(meta)
    manual = meta.subtitles if meta.subtitle_accuracy == "manual" else None
    return ExportSource(
        name=meta.title, script=meta.script,
        scenes=[ExportScene(id=meta.id, order=1, title=meta.title, text=meta.script, audio_path=wav, segments=meta.segments)],
        params=meta.params.model_dump(mode="json"), runtime=meta.runtime, profile_name=meta.profile_name,
        model_id=meta.model_id, engine=meta.engine, manual_cues=manual, default_fps=ctx.settings.remotion_fps)


def _export_generation(ctx: AppContext, gen_id: str, req: ExportRequest) -> dict[str, Any]:
    return ctx.exports.export(_generation_source(ctx, gen_id), req)


@router.post("/generations/{gen_id}/export")
def export_generation(gen_id: str, body: ExportRequest, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return _export_generation(ctx, gen_id, body)


@router.get("/generations/{gen_id}/subtitles")
def get_subtitles(gen_id: str, split: bool = False, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    meta = ctx.generation.get(gen_id)
    cues = split_cues_by_sentence(meta.subtitles) if split else meta.subtitles
    return {"cues": [c.model_dump(mode="json") for c in cues], "accuracy": "estimated" if split else meta.subtitle_accuracy,
            "duration_s": meta.duration_s,
            "note": "Cue boundaries come from the measured length of each generated segment. Splitting inside a segment is estimated."
            if not split else "Sentence splits inside a segment are estimated from text length."}


class CuesBody(BaseModel):
    cues: list[SubtitleCue]


@router.put("/generations/{gen_id}/subtitles")
def put_subtitles(gen_id: str, body: CuesBody, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    meta = ctx.generation.get(gen_id)
    ordered = validate_cues(body.cues, max_end_s=meta.duration_s)
    meta.subtitles = [c.model_copy(update={"index": i, "accuracy": "manual"}) for i, c in enumerate(ordered, 1)]
    meta.subtitle_accuracy = "manual"
    ctx.generation.save(meta)
    return {"cues": [c.model_dump(mode="json") for c in meta.subtitles], "accuracy": "manual"}


@router.get("/generations/{gen_id}/subtitles.{fmt}")
def subtitles_file(gen_id: str, fmt: Literal["srt", "vtt", "json"], split: bool = False,
                   ctx: AppContext = Depends(get_ctx)) -> PlainTextResponse:
    meta = ctx.generation.get(gen_id)
    cues = split_cues_by_sentence(meta.subtitles) if split else meta.subtitles
    if not cues:
        raise ValidationFailed("This generation has no subtitle timing.")
    if fmt == "srt":
        body, mime = to_srt(cues), "application/x-subrip"
    elif fmt == "vtt":
        body, mime = to_vtt(cues), "text/vtt"
    else:
        body, mime = json.dumps(cues_to_json(cues), ensure_ascii=False, indent=2), "application/json"
    stem = sanitize_filename(meta.title, default="subtitles")
    return PlainTextResponse(body, media_type=f"{mime}; charset=utf-8",
                             headers={"Content-Disposition": attachment_header(f"{stem}.{fmt}")})


# =============================================================================== history
@router.get("/history")
def history(q: str = "", profile_id: str = "", language: str = "", kind: str = "", status: str = "",
            date_from: str = "", date_to: str = "", sort: str = "newest",
            offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=200),
            ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.history.query(q=q, profile_id=profile_id, language=language, kind=kind, status=status,
                             date_from=date_from, date_to=date_to, offset=offset, limit=limit, sort=sort)


# =============================================================================== jobs
def _job_summary(j: Any) -> dict[str, Any]:
    d = j.model_dump(mode="json")
    d.pop("logs", None)
    d.pop("request", None)
    return d


@router.get("/jobs")
def list_jobs(active: bool = False, limit: int = Query(50, ge=1, le=200), ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return {"items": [_job_summary(j) for j in ctx.jobs.list(active_only=active, limit=limit)]}


@router.get("/jobs/stream")
async def jobs_stream(request: Request, ctx: AppContext = Depends(get_ctx)) -> StreamingResponse:
    """Server-Sent Events: a fresh job list every time any job changes."""
    async def gen():  # type: ignore[no-untyped-def]
        last = -1
        idle = 0
        while not await request.is_disconnected():
            v = ctx.jobs.version
            if v != last:
                last, idle = v, 0
                payload = json.dumps([_job_summary(j) for j in ctx.jobs.list(limit=50)], ensure_ascii=False)
                yield f"data: {payload}\n\n"
            else:
                idle += 1
                if idle % 30 == 0:
                    yield ": keep-alive\n\n"
            await asyncio.sleep(0.5)
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/jobs/{job_id}")
def get_job(job_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    d = ctx.jobs.get(job_id).model_dump(mode="json")
    d.pop("request", None)
    return d


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return _job_summary(ctx.jobs.cancel(job_id))


@router.post("/jobs/{job_id}/retry")
def retry_job(job_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return _job_summary(ctx.jobs.retry(job_id))


@router.delete("/jobs/{job_id}")
def delete_job(job_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, str]:
    ctx.jobs.delete_finished(job_id)
    return {"status": "deleted"}
