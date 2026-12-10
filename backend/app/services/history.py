"""History: one searchable list over single generations and batch projects (JSON files only)."""

from __future__ import annotations

from typing import Any

from ..core.errors import NotFound
from .generation import GenerationService
from .projects import ProjectService


class HistoryService:
    def __init__(self, generation: GenerationService, projects: ProjectService) -> None:
        self.generation = generation
        self.projects = projects

    def _items(self) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
        gens, problems = self.generation.list_all()
        items: list[dict[str, Any]] = []
        for g in gens:
            items.append({
                "id": g.id, "type": g.kind, "title": g.title, "status": g.status, "language": g.language,
                "profile_id": g.profile_id, "profile_name": g.profile_name, "mode": g.params.mode,
                "engine": g.engine, "voice_label": g.voice_label,
                "duration_s": g.duration_s, "created_at": g.created_at, "updated_at": g.updated_at,
                "preview": g.script[:160], "has_audio": bool(g.audio_file), "has_mp3": bool(g.mp3_file),
                "error": g.error, "realtime_factor": g.realtime_factor, "_text": g.script.lower()})
        projs, p_problems = self.projects.list()
        problems += [{"id": p["id"], "problem": p["problem"]} for p in p_problems]
        for p in projs:
            text = "\n".join(s.text for s in p.scenes)
            ready = sum(1 for s in p.scenes if s.audio_file)
            items.append({
                "id": p.id, "type": "scenes", "title": p.name,
                "status": "completed" if p.narration_file else "draft", "language": _lang(text),
                "profile_id": p.default_profile_id, "profile_name": None, "mode": p.params.mode,
                "engine": p.engine, "voice_label": None,
                "duration_s": p.narration_duration_s, "created_at": p.created_at, "updated_at": p.updated_at,
                "preview": text[:160], "has_audio": bool(p.narration_file), "has_mp3": False, "error": None,
                "realtime_factor": None, "scene_count": len(p.scenes), "scenes_ready": ready, "_text": text.lower()})
        return items, problems

    def query(self, *, q: str = "", profile_id: str = "", language: str = "", kind: str = "", status: str = "",
              date_from: str = "", date_to: str = "", offset: int = 0, limit: int = 30,
              sort: str = "newest") -> dict[str, Any]:
        items, problems = self._items()
        ql = q.strip().lower()
        out = []
        for it in items:
            if ql and ql not in it["title"].lower() and ql not in it["_text"]:
                continue
            if profile_id and it["profile_id"] != profile_id:
                continue
            if language and it["language"] != language:
                continue
            if kind and it["type"] != kind:
                continue
            if status and it["status"] != status:
                continue
            day = it["created_at"][:10]
            if date_from and day < date_from:
                continue
            if date_to and day > date_to:
                continue
            out.append(it)
        out.sort(key=lambda it: it["created_at"], reverse=(sort != "oldest"))
        total = len(out)
        page = [{k: v for k, v in it.items() if not k.startswith("_")} for it in out[offset: offset + limit]]
        return {"items": page, "total": total, "offset": offset, "limit": limit, "problems": problems}

    def recent(self, n: int = 6) -> list[dict[str, Any]]:
        return self.query(limit=n)["items"]

    def require(self, kind_id: str) -> None:
        items, _ = self._items()
        if not any(i["id"] == kind_id for i in items):
            raise NotFound("History item not found.")


def _lang(text: str) -> str:
    from .text import detect_language
    return detect_language(text)
