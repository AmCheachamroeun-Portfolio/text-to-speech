"""System endpoints: health, hardware, dashboard, settings, models, pronunciation, exports."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .. import __version__
from ..api_common import dir_size, get_ctx, require_confirm
from ..context import AppContext, cleanup_temp
from ..core.settings import AppSettings, validate_directories
from ..schemas import PronunciationDictionary
from ..services import audio, hardware
from ..services.model_manager import MODEL_FACTS

router = APIRouter()


@router.get("/health")
def health(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    tools = audio.tool_versions()
    return {"status": "ok", "version": __version__, "ffmpeg": tools.get("ffmpeg"), "ffprobe": tools.get("ffprobe"),
            "settings_problem": ctx.settings_problem}


@router.get("/hardware")
def get_hardware(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    hw = hardware.detect(ctx.paths.models, ctx.settings.runtime.device)
    ver = ctx.models.verification()
    if ver and ver.get("verified"):
        hw["acceleration"]["verified"] = True
        hw["acceleration"]["verified_device"] = ver.get("device")
        hw["acceleration"]["note"] = (f"Verified by a real test inference on {ver.get('device')} "
                                       f"(RTF {ver.get('realtime_factor')}) at {ver.get('verified_at')}.")
    hw["training"] = ctx.training.capability()
    return hw


@router.get("/resources")
def resources(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return hardware.live_usage(ctx.engine.runtime_info().get("device"))


@router.get("/dashboard")
def dashboard(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    profiles, _ = ctx.profiles.list()
    jobs = ctx.jobs.list(active_only=True)
    p = ctx.paths
    hw = hardware.detect(p.models, ctx.settings.runtime.device)
    ver = ctx.models.verification()
    storage = {name: dir_size(path) for name, path in
               {"models": p.models, "voice_profiles": p.profiles, "datasets": p.datasets, "generated": p.generated,
                "projects": p.projects, "exports": p.exports, "temporary": p.temp}.items()}
    return {
        "model": {"installed": ctx.models.installed(), "runtime": ctx.models.status(), "verification": ver,
                  "runtime_ready": hw["runtime"]["torch"]["installed"] and hw["runtime"]["voxcpm_version"] is not None},
        "hardware": {"os": hw["os"], "cpu": hw["cpu"], "memory": hw["memory"], "acceleration": hw["acceleration"],
                     "warnings": hw["warnings"], "tools": hw["runtime"]["tools"]},
        "recent_generations": ctx.history.recent(6),
        "profiles": [{"id": pr.id, "name": pr.name, "language": pr.language,
                      "has_reference": bool(pr.references)} for pr in profiles][:8],
        "profile_count": len(profiles),
        "default_profile_id": ctx.settings.default_profile_id,
        "storage_bytes": storage,
        "disk": hw["disk"],
        "active_jobs": [j.model_dump(mode="json") for j in jobs],
        "recent_exports": ctx.exports.list_exports(5),
    }


# ----------------------------------------------------------------------------- settings
@router.get("/settings")
def get_settings(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return {"settings": ctx.settings.model_dump(mode="json"), "resolved_directories": {
        "models": str(ctx.paths.models), "voice_profiles": str(ctx.paths.profiles), "datasets": str(ctx.paths.datasets),
        "generated": str(ctx.paths.generated), "projects": str(ctx.paths.projects), "exports": str(ctx.paths.exports),
        "temporary": str(ctx.paths.temp)}, "problem": ctx.settings_problem}


@router.put("/settings")
def put_settings(new: AppSettings, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    validate_directories(new.directories)
    dirs_changed = new.directories != ctx.settings.directories
    if new.default_profile_id:
        ctx.profiles.get(new.default_profile_id)   # raises NotFound if it does not exist
    ctx.update_settings(new)
    return {"settings": new.model_dump(mode="json"), "restart_required": dirs_changed,
            "message": "Directory changes take effect after restarting the app. Existing files are not moved."
            if dirs_changed else "Saved."}


@router.post("/settings/reset")
def reset_settings(confirm: bool = Query(False), ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    require_confirm(confirm, "reset all settings")
    new = AppSettings()
    ctx.update_settings(new)
    return {"settings": new.model_dump(mode="json"), "restart_required": True}


class CleanupResult(BaseModel):
    removed_files: int


@router.post("/system/cleanup-temp")
def cleanup(ctx: AppContext = Depends(get_ctx)) -> CleanupResult:
    # explicit user action: remove every temporary file older than one hour (never touches other folders)
    return CleanupResult(removed_files=cleanup_temp(ctx.paths.temp, 1))


# ----------------------------------------------------------------------------- pronunciation
@router.get("/pronunciation")
def get_pronunciation(ctx: AppContext = Depends(get_ctx)) -> PronunciationDictionary:
    return ctx.pronunciation.load()


@router.put("/pronunciation")
def put_pronunciation(data: PronunciationDictionary, ctx: AppContext = Depends(get_ctx)) -> PronunciationDictionary:
    return ctx.pronunciation.save(data)


# ----------------------------------------------------------------------------- models
@router.get("/models")
def models_info(remote: bool = False, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    info = ctx.models.info(include_remote=remote)
    info["capabilities"] = MODEL_FACTS["capabilities"]
    info["device_preference"] = ctx.settings.runtime.device
    return info


@router.get("/models/health")
def models_health(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.models.health_check()


@router.post("/models/download")
def models_download(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.models.start_download()


@router.post("/models/load")
def models_load(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.models.start_load_async()


@router.post("/models/unload")
def models_unload(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.models.unload()


@router.post("/models/test")
def models_test(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.models.start_test()


@router.delete("/models/installation")
def models_delete(confirm: bool = Query(False), ctx: AppContext = Depends(get_ctx)) -> dict[str, str]:
    require_confirm(confirm, "delete the downloaded model")
    ctx.models.delete_installation()
    return {"status": "deleted"}


# ----------------------------------------------------------------------------- exports
@router.get("/exports")
def list_exports(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return {"items": ctx.exports.list_exports(100)}


@router.get("/exports/{name}/download")
def download_export(name: str, ctx: AppContext = Depends(get_ctx)) -> FileResponse:
    path = ctx.exports.zip_of(name)
    return FileResponse(path, filename=path.name, media_type="application/zip")


class OpenFolder(BaseModel):
    name: str | None = None


@router.post("/exports/open")
def open_exports(body: OpenFolder, ctx: AppContext = Depends(get_ctx)) -> dict[str, str]:
    return {"opened": ctx.exports.open_folder(body.name)}

