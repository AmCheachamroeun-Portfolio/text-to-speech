"""Datasets and optional fine-tuning endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..api_common import discard, get_ctx, require_confirm, save_upload
from ..context import AppContext
from ..schemas import DatasetCreate, SampleUpdate, TrainingConfig

router = APIRouter()


# ------------------------------------------------------------------ datasets
@router.get("/datasets")
def list_datasets(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    items, problems = ctx.datasets.list()
    return {"items": [{"id": d.id, "name": d.name, "description": d.description, "samples": len(d.samples),
                       "total_seconds": round(sum(s.duration_s for s in d.samples), 1), "updated_at": d.updated_at,
                       "issues": sum(1 for s in d.samples if s.issues)} for d in items], "problems": problems}


@router.post("/datasets")
def create_dataset(body: DatasetCreate, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.datasets.create(body).model_dump(mode="json")


@router.get("/datasets/{dataset_id}")
def get_dataset(dataset_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.datasets.get(dataset_id).model_dump(mode="json")


@router.delete("/datasets/{dataset_id}")
def delete_dataset(dataset_id: str, confirm: bool = Query(False), ctx: AppContext = Depends(get_ctx)) -> dict[str, str]:
    require_confirm(confirm, "delete this dataset and its recordings")
    ctx.datasets.delete(dataset_id)
    return {"status": "deleted"}


@router.post("/datasets/{dataset_id}/samples")
def add_sample(dataset_id: str, file: UploadFile = File(...), transcript: str = Form(""),
               ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    tmp, name = save_upload(ctx, file)
    try:
        sample = ctx.datasets.add_sample(dataset_id, tmp, original_name=name, transcript=transcript)
    finally:
        discard(tmp)
    return sample.model_dump(mode="json")


@router.patch("/datasets/{dataset_id}/samples/{sample_id}")
def update_sample(dataset_id: str, sample_id: str, body: SampleUpdate, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.datasets.update_sample(dataset_id, sample_id, body).model_dump(mode="json")


@router.delete("/datasets/{dataset_id}/samples/{sample_id}")
def delete_sample(dataset_id: str, sample_id: str, confirm: bool = Query(False),
                  ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    require_confirm(confirm, "delete this sample")
    return ctx.datasets.delete_sample(dataset_id, sample_id).model_dump(mode="json")


@router.get("/datasets/{dataset_id}/samples/{sample_id}/audio")
def sample_audio(dataset_id: str, sample_id: str, ctx: AppContext = Depends(get_ctx)) -> FileResponse:
    ds = ctx.datasets.get(dataset_id)
    return FileResponse(ctx.datasets.sample_path(ds, sample_id), media_type="audio/wav")


@router.post("/datasets/{dataset_id}/validate")
def validate_dataset(dataset_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.datasets.validate(dataset_id)


class PrepareBody(BaseModel):
    val_fraction: float = 0.0


@router.post("/datasets/{dataset_id}/manifests")
def prepare_manifests(dataset_id: str, body: PrepareBody, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.datasets.prepare_manifests(dataset_id, val_fraction=max(0.0, min(0.3, body.val_fraction)))


# ------------------------------------------------------------------ training
@router.get("/training/capability")
def capability(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    cap = ctx.training.capability()
    cap["running"] = ctx.training.is_running
    return cap


@router.get("/training/runs")
def list_runs(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return {"items": ctx.training.list_runs(), "running": ctx.training.is_running}


class StartBody(BaseModel):
    config: TrainingConfig
    unload_inference_model: bool = False


@router.post("/training/runs")
def start_training(body: StartBody, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.training.start(body.config, unload_inference_model=body.unload_inference_model)


@router.post("/training/stop")
def stop_training(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.training.stop()


@router.get("/training/runs/{run_id}")
def get_run(run_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.training.get_run(run_id)


@router.get("/training/runs/{run_id}/logs")
def run_logs(run_id: str, tail: int = Query(200, ge=10, le=2000), ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return ctx.training.logs(run_id, tail)


@router.delete("/training/runs/{run_id}")
def delete_run(run_id: str, confirm: bool = Query(False), ctx: AppContext = Depends(get_ctx)) -> dict[str, str]:
    require_confirm(confirm, "delete this training run and its checkpoints")
    ctx.training.delete_run(run_id)
    return {"status": "deleted"}


@router.get("/training/checkpoints")
def checkpoints(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return {"items": ctx.training.all_checkpoints()}
