"""Batch Studio (projects & scenes) endpoints."""

from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel

from ..api_common import get_ctx, require_confirm
from ..context import AppContext
from ..core.errors import NotFound
from ..core.safe import attachment_header, sanitize_filename
from ..schemas import ExportRequest, ProjectCreate, ProjectUpdate, ScenesGenerateRequest, ScenesReplace, SubtitleCue
from ..services.exports import ExportScene, ExportSource
from ..services.generation import MODEL_IDS
from ..services.subtitles import cues_to_json, frame_at_samples, to_srt, to_vtt
from ..services.text import scene_heading_and_body, split_into_scenes

router = APIRouter()


def _project_out(ctx: AppContext, project_id: str) -> dict[str, Any]:
    p = ctx.projects.get(project_id)
    out = p.model_dump(mode="json")
    out["narration_outdated"] = ctx.projects.narration_outdated(p)
    out["running"] = any(j.kind in ("scenes", "narration") and j.request.get("project_id") == p.id
                         for j in ctx.jobs.list(active_only=True))
    if p.kind == "narration":
        out["phrase_stats"] = ctx.narration.stats(p)
    return out


class ScriptSplit(BaseModel):
    script: str
    mode: Literal["paragraphs", "lines", "headings", "none"] = "paragraphs"


@router.post("/scripts/split")
def split_script(body: ScriptSplit) -> dict[str, Any]:
    scenes = []
    for chunk in split_into_scenes(body.script, body.mode):
        title, text = scene_heading_and_body(chunk)
        if text.strip():
            scenes.append({"title": title, "text": text})
    return {"scenes": scenes}


@router.get("/projects")
def list_projects(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    items, problems = ctx.projects.list()
    def row(p: Any) -> dict[str, Any]:
        if p.kind == "narration":
            phrases = [ph for s in p.scenes for ph in s.phrases if ph.state != "empty"]
            return {"id": p.id, "name": p.name, "kind": p.kind, "scenes": len(p.scenes), "phrases": len(phrases),
                    "ready": sum(1 for ph in phrases if ph.state == "ready"), "updated_at": p.updated_at,
                    "narration_duration_s": p.narration_duration_s}
        return {"id": p.id, "name": p.name, "kind": p.kind, "scenes": len(p.scenes),
                "ready": sum(1 for s in p.scenes if s.status == "ready"), "updated_at": p.updated_at,
                "narration_duration_s": p.narration_duration_s}

    return {"items": [row(p) for p in items], "problems": problems}


@router.post("/projects")
def create_project(body: ProjectCreate, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return _project_out(ctx, ctx.projects.create(body).id)


@router.get("/projects/{project_id}")
def get_project(project_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return _project_out(ctx, project_id)


@router.patch("/projects/{project_id}")
def update_project(project_id: str, body: ProjectUpdate, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    ctx.projects.update(project_id, body)
    return _project_out(ctx, project_id)


@router.delete("/projects/{project_id}")
def delete_project(project_id: str, confirm: bool = Query(False), ctx: AppContext = Depends(get_ctx)) -> dict[str, str]:
    require_confirm(confirm, "delete this project and all of its scene audio")
    ctx.projects.require_not_running(project_id)
    ctx.projects.delete(project_id)
    return {"status": "deleted"}


@router.put("/projects/{project_id}/scenes")
def replace_scenes(project_id: str, body: ScenesReplace, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    ctx.projects.require_not_running(project_id)
    ctx.projects.replace_scenes(project_id, body)
    return _project_out(ctx, project_id)


@router.post("/projects/{project_id}/generate")
def generate_scenes(project_id: str, body: ScenesGenerateRequest, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    ctx.projects.require_not_running(project_id)
    return ctx.projects.submit_generate(project_id, body)


@router.post("/projects/{project_id}/merge")
def merge_project(project_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    ctx.projects.require_not_running(project_id)
    ctx.projects.merge(project_id)
    return _project_out(ctx, project_id)


@router.get("/projects/{project_id}/scenes/{scene_id}/audio")
def scene_audio(project_id: str, scene_id: str, ctx: AppContext = Depends(get_ctx)) -> FileResponse:
    p = ctx.projects.get(project_id, refresh=False)
    return FileResponse(ctx.projects.scene_audio_path(p, scene_id), media_type="audio/wav")


@router.get("/projects/{project_id}/narration")
def narration_audio(project_id: str, ctx: AppContext = Depends(get_ctx)) -> FileResponse:
    p = ctx.projects.get(project_id, refresh=False)
    if not p.narration_file:
        raise NotFound("This project has no merged narration yet.", hint="Generate the scenes, then merge them.")
    f = ctx.projects.dir(p.id) / p.narration_file
    if not f.exists():
        raise NotFound("The narration file is missing from disk.", hint="Merge the scenes again.")
    return FileResponse(f, media_type="audio/wav")


@router.get("/projects/{project_id}/timeline")
def timeline(project_id: str, fps: int | None = Query(None, ge=1, le=120), ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    p = ctx.projects.get(project_id)
    ctx.projects._scenes_only(p)  # noqa: SLF001
    tl = ctx.projects.timeline(p)
    use_fps = fps or p.fps
    sr = tl.sample_rate
    scenes = []
    for t in tl.scenes:
        sf_, ef_ = frame_at_samples(t.start_sample, sr, use_fps), frame_at_samples(t.end_sample, sr, use_fps)
        scenes.append({"id": t.scene.id, "order": t.scene.order, "title": t.scene.title, "start_s": t.start_sample / sr,
                       "end_s": t.end_sample / sr, "duration_s": (t.end_sample - t.start_sample) / sr,
                       "pause_after_s": t.pause_samples / sr, "start_frame": sf_, "end_frame": ef_,
                       "duration_frames": ef_ - sf_})
    return {"fps": use_fps, "sample_rate": sr, "total_s": tl.total_samples / sr,
            "total_frames": frame_at_samples(tl.total_samples, sr, use_fps), "scenes": scenes,
            "timing_accuracy": "measured-scene"}


@router.get("/projects/{project_id}/subtitles")
def project_subtitles(project_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    p = ctx.projects.get(project_id)
    ctx.projects._scenes_only(p)  # noqa: SLF001
    cues = ctx.projects.cues(p)
    return {"cues": [c.model_dump(mode="json") for c in cues],
            "accuracy": "manual" if p.subtitle_cues_manual else "measured-segment",
            "duration_s": p.narration_duration_s}


class CuesBody(BaseModel):
    cues: list[SubtitleCue]


@router.put("/projects/{project_id}/subtitles")
def put_project_subtitles(project_id: str, body: CuesBody, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    ctx.projects.set_manual_cues(project_id, body.cues)
    return project_subtitles(project_id, ctx)


@router.delete("/projects/{project_id}/subtitles")
def reset_project_subtitles(project_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    ctx.projects.set_manual_cues(project_id, None)
    return project_subtitles(project_id, ctx)


@router.get("/projects/{project_id}/subtitles.{fmt}")
def project_subtitles_file(project_id: str, fmt: Literal["srt", "vtt", "json"], ctx: AppContext = Depends(get_ctx)) -> PlainTextResponse:
    p = ctx.projects.get(project_id)
    ctx.projects._scenes_only(p)  # noqa: SLF001
    cues = ctx.projects.cues(p)
    if fmt == "srt":
        body, mime = to_srt(cues), "application/x-subrip"
    elif fmt == "vtt":
        body, mime = to_vtt(cues), "text/vtt"
    else:
        body, mime = json.dumps(cues_to_json(cues, p.fps), ensure_ascii=False, indent=2), "application/json"
    stem = sanitize_filename(p.name, default="subtitles")
    return PlainTextResponse(body, media_type=f"{mime}; charset=utf-8",
                             headers={"Content-Disposition": attachment_header(f"{stem}.{fmt}")})


@router.post("/projects/{project_id}/export")
def export_project(project_id: str, body: ExportRequest, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    ctx.projects.require_not_running(project_id)
    p = ctx.projects.get(project_id)
    ctx.projects._scenes_only(p)  # noqa: SLF001
    tl = ctx.projects.timeline(p)   # raises with a clear message if a scene has no audio
    scenes: list[ExportScene] = []
    for t in tl.scenes:
        scenes.append(ExportScene(id=t.scene.id, order=len(scenes) + 1, title=t.scene.title, text=t.scene.text,
                                  audio_path=t.audio_path, segments=t.scene.segments,
                                  pause_after_s=t.pause_samples / tl.sample_rate))
    engine = ctx.projects.engine_for(p)
    cloning = engine.capabilities.get("voice_cloning", False)
    profile_name = None
    if cloning and p.default_profile_id:
        try:
            profile_name = ctx.profiles.get(p.default_profile_id).name
        except Exception:  # noqa: BLE001
            profile_name = None
    params = p.params.model_dump(mode="json") if cloning else ctx.projects.settings_for(p, engine)
    src = ExportSource(name=p.name, script="\n\n".join(s.text for s in p.scenes if s.text.strip()), scenes=scenes,
                       params=params, profile_name=profile_name, engine=engine.id,
                       model_id=MODEL_IDS.get(engine.id, engine.id),
                       manual_cues=p.subtitle_cues_manual, default_fps=p.fps)
    return ctx.exports.export(src, body)
