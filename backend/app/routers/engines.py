"""Speech engine endpoints: what is available, Edge voices and voice preview."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..api_common import get_ctx
from ..context import AppContext
from ..core.errors import ValidationFailed
from ..core.settings import app_mode
from ..services.tts_engines.edge import EdgeSpeechEngine

router = APIRouter(prefix="/engines")


@router.get("")
def list_engines(ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    """Never contacts a service and never loads a model."""
    return {"mode": app_mode(), "items": [e.describe() for e in ctx.engines.all()]}


@router.post("/{engine_id}/check")
def check_engine(engine_id: str, ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    """Explicit "check again": an online engine is contacted (the request carries no user text)."""
    return ctx.engines.get(engine_id).describe(probe=True)


def _edge(ctx: AppContext, engine_id: str) -> EdgeSpeechEngine:
    engine = ctx.engines.get(engine_id)
    if not isinstance(engine, EdgeSpeechEngine):
        raise ValidationFailed(f"{engine.label} has no predefined voices.", hint="It uses your voice profiles.")
    return engine


@router.get("/{engine_id}/voices")
def voices(engine_id: str, refresh: bool = Query(False), ctx: AppContext = Depends(get_ctx)) -> dict[str, Any]:
    return _edge(ctx, engine_id).voices(refresh=refresh)


class PreviewRequest(BaseModel):
    engine_settings: dict[str, Any] = Field(default_factory=dict)
    text: str = Field("", max_length=200)      # empty → a short fixed sample sentence


@router.post("/{engine_id}/preview")
def preview(engine_id: str, body: PreviewRequest, ctx: AppContext = Depends(get_ctx)) -> Response:
    data = _edge(ctx, engine_id).preview(body.engine_settings, body.text)
    return Response(data, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})
