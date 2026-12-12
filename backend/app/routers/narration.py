"""Narration production endpoints (phrase-level Batch Studio and the Tech Video Studio export)."""

from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse, PlainTextResponse

from ..api_common import get_ctx
from ..context import AppContext
from ..core.errors import ValidationFailed
from ..schemas import (
    ConvertClassicRequest,
    NarrationEnhancementPreview,
    NarrationExportRequest,
    NarrationGenerateRequest,
    NarrationSettings,
    SplitPhrasesRequest,
    StructureReplace,
)
from ..services import audio_enhancement
from ..services import narration_contract as contract
from ..services.narration_timeline import build_timeline, segment_dicts, to_srt, to_vtt
from .projects import _project_out

router = APIRouter(prefix="/narration")


@router.get("/contract")
def contract_info() -> dict[str, Any]:
    """Which Tech Video Studio contract this build exports to (provenance of the bundled schema)."""
    src = contract.contract_source()
    return {"schema_version": contract.schema_version(), "schema_sha256": contract.schema_sha256(),
            "source_repository": src["sourceRepository"], "source_commit": src["sourceCommit"],
            "import_command": src["importCommand"]}


@router.post("/split")
def split(body: SplitPhrasesRequest, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    scenes = ctx.narration.split_preview(body.script, body.group_by, body.max_phrase_chars)
    return {"scenes": scenes, "phrases": sum(len(s["phrases"]) for s in scenes)}


@router.post("/projects/{project_id}/import")
def import_script(project_id: str, body: SplitPhrasesRequest, replace: bool = Query(False),
                  ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    ctx.narration.import_script(project_id, body.script, body.group_by, body.max_phrase_chars, replace=replace)
    return _project_out(ctx, project_id)


@router.post("/projects/{project_id}/convert")
def convert_classic(project_id: str, body: ConvertClassicRequest | None = None,
                    ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    """Create a narration project from a classic scene project, reusing its audio. The classic project is not changed."""
    body = body or ConvertClassicRequest()
    new, summary = ctx.narration.convert_classic(project_id, body.name, body.export_id)
    out = _project_out(ctx, new.id)
    out["conversion"] = summary
    return out


@router.put("/projects/{project_id}/structure")
def put_structure(project_id: str, body: StructureReplace, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    _, id_map = ctx.narration.replace_structure(project_id, body)
    out = _project_out(ctx, project_id)
    out["id_map"] = id_map
    return out


@router.put("/projects/{project_id}/settings")
def put_settings(project_id: str, body: NarrationSettings, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    ctx.narration.update_settings(project_id, body)
    return _project_out(ctx, project_id)


@router.post("/projects/{project_id}/generate")
def generate(project_id: str, body: NarrationGenerateRequest, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.narration.submit_generate(project_id, body)


@router.get("/projects/{project_id}/timeline")
def timeline(project_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.narration.timeline(project_id)


@router.get("/projects/{project_id}/pronunciation")
def pronunciation(project_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.narration.phrase_details(project_id)


@router.get("/projects/{project_id}/waveform")
def waveform(project_id: str, bins: int = Query(800, ge=50, le=4000), ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.narration.peaks(project_id, bins)


@router.get("/projects/{project_id}/audio")
def full_audio(project_id: str, ctx: AppContext = Depends(get_ctx)) -> FileResponse:
    return FileResponse(ctx.narration.preview_path(project_id), media_type="audio/wav")


@router.post("/projects/{project_id}/enhancement")
def preview_narration_enhancement(project_id: str, settings: NarrationEnhancementPreview,
                                  ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    before, after, sr = ctx.narration.compare_enhancement(project_id, settings)
    return audio_enhancement.save_comparison(ctx.paths.temp, (project_id,), before, after, sr)


@router.get("/projects/{project_id}/enhancement/{preview_id}/{variant}")
def narration_enhancement_audio(project_id: str, preview_id: str, variant: Literal["original", "enhanced"],
                                ctx: AppContext = Depends(get_ctx)) -> FileResponse:
    path = audio_enhancement.comparison_file(ctx.paths.temp, (project_id,), preview_id, variant)
    return FileResponse(path, media_type="audio/wav")


@router.get("/projects/{project_id}/phrases/{phrase_id}/audio")
def phrase_audio(project_id: str, phrase_id: str, trimmed: bool = Query(True), ctx: AppContext = Depends(get_ctx)) -> FileResponse:
    return FileResponse(ctx.narration.phrase_audio_path(project_id, phrase_id, trimmed=trimmed), media_type="audio/wav")


@router.get("/projects/{project_id}/captions.{fmt}")
def captions(project_id: str, fmt: str, ctx: AppContext = Depends(get_ctx)) -> PlainTextResponse:
    """Captions from the same timeline as the export (preview of what captions.srt / captions.vtt will contain)."""
    if fmt not in ("srt", "vtt", "json"):
        raise ValidationFailed("Unknown caption format.", hint="Use srt, vtt or json.")
    p = ctx.narration.get(project_id)
    tl = build_timeline(p)
    segs = segment_dicts(tl, scene_ids=any(e.scene.scene_key for e in tl.entries)) if tl else []
    if fmt == "json":
        return PlainTextResponse(json.dumps(segs, ensure_ascii=False, indent=2), media_type="application/json; charset=utf-8")
    body = to_srt(segs) if fmt == "srt" else to_vtt(segs)
    return PlainTextResponse(body, media_type="application/x-subrip; charset=utf-8" if fmt == "srt" else "text/vtt; charset=utf-8")


@router.post("/projects/{project_id}/validate")
def validate(project_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.narration.validate(project_id)


@router.post("/projects/{project_id}/export")
def export(project_id: str, body: NarrationExportRequest, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.narration.export(project_id, body)
