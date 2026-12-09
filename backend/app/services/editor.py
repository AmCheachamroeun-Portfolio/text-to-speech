"""Audio editor workspace.

Each item keeps the untouched upload (``original.*``) plus a list of immutable *versions*. Every
processing step creates a new version, so the original recording is preserved by construction —
there is no code path that overwrites it.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from ..core import jsonio
from ..core.errors import NotFound, ValidationFailed
from ..core.safe import new_id, require_id, safe_join, sanitize_filename, sanitize_stem, unique_path, utcnow_iso
from . import audio


class EditorVersion(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    label: str
    file: str
    ops: list[dict[str, Any]] = Field(default_factory=list)
    base_version_id: str | None = None
    duration_s: float
    sample_rate: int
    channels: int
    created_at: str


class EditorItem(BaseModel):
    model_config = ConfigDict(extra="ignore")
    schema_version: int = 1
    id: str
    name: str
    source: dict[str, str] = Field(default_factory=dict)
    original_file: str
    original_version_id: str
    versions: list[EditorVersion] = Field(default_factory=list)
    created_at: str
    updated_at: str


class Op(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["trim", "trim_silence_edges", "remove_silence", "normalize", "fade", "insert_silence",
                  "speed", "mono", "resample"]
    start_s: float | None = Field(None, ge=0)
    end_s: float | None = Field(None, ge=0)
    threshold_db: float = Field(-45.0, ge=-90, le=-10)
    min_silence_ms: int = Field(400, ge=50, le=10_000)
    keep_ms: int = Field(150, ge=0, le=2000)
    mode: Literal["peak", "loudness"] = "peak"
    target_dbfs: float = Field(-1.0, ge=-30, le=0)
    target_lufs: float = Field(-16.0, ge=-40, le=-5)
    fade_in_s: float = Field(0.0, ge=0, le=30)
    fade_out_s: float = Field(0.0, ge=0, le=30)
    at_s: float = Field(0.0, ge=0)
    duration_s: float = Field(0.5, gt=0, le=60)
    factor: float = Field(1.0, ge=0.5, le=2.0)
    sample_rate: int = Field(48000, ge=8000, le=96000)


class ProcessRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    base_version_id: str | None = None
    ops: list[Op] = Field(min_length=1, max_length=20)
    label: str = Field("", max_length=80)


class ConcatPart(BaseModel):
    item_id: str
    version_id: str | None = None


class ConcatRequest(BaseModel):
    parts: list[ConcatPart] = Field(min_length=2, max_length=50)
    gap_ms: int = Field(0, ge=0, le=20_000)
    name: str = Field("Merged audio", max_length=80)


class EditorService:
    def __init__(self, root: Path, temp: Path) -> None:
        self.root = root
        self.temp = temp

    # -- storage -------------------------------------------------------------------------
    def _dir(self, item_id: str) -> Path:
        return safe_join(self.root, require_id(item_id))

    def _save(self, item: EditorItem) -> None:
        item.updated_at = utcnow_iso()
        jsonio.write_json_atomic(self._dir(item.id) / "item.json", item)

    def get(self, item_id: str) -> EditorItem:
        try:
            return jsonio.read_model(self._dir(item_id) / "item.json", EditorItem)
        except FileNotFoundError as exc:
            raise NotFound("Audio item not found.") from exc
        except jsonio.CorruptMetadata as exc:
            raise NotFound("This audio item's metadata is damaged.", hint=exc.reason) from exc

    def list(self) -> tuple[list[EditorItem], list[dict[str, str]]]:
        items, problems = jsonio.load_models_in(self.root, "item.json", EditorItem)
        items.sort(key=lambda i: i.updated_at, reverse=True)
        return items, problems

    def version(self, item: EditorItem, version_id: str | None) -> EditorVersion:
        vid = version_id or item.versions[-1].id
        for v in item.versions:
            if v.id == vid:
                return v
        raise NotFound("Version not found.")

    def version_path(self, item: EditorItem, version: EditorVersion) -> Path:
        return safe_join(self._dir(item.id), version.file)

    # -- create --------------------------------------------------------------------------
    def create_from_file(self, src: Path, *, name: str, original_name: str, source: dict[str, str]) -> EditorItem:
        """Import ``src`` (already validated). Keeps the original bytes and a decoded WAV version."""
        item_id = new_id("aud")
        d = self._dir(item_id)
        d.mkdir(parents=True)
        ext = Path(original_name).suffix.lower() or src.suffix.lower() or ".wav"
        original = d / f"original{ext}"
        shutil.copy2(src, original)
        v0 = d / "v0.wav"
        audio.convert_to_wav(original, v0)
        info = audio.probe(v0)
        now = utcnow_iso()
        item = EditorItem(
            id=item_id, name=sanitize_stem(name, default="Recording"), source=source, original_file=original.name,
            original_version_id="v0",
            versions=[EditorVersion(id="v0", label="Original", file="v0.wav", duration_s=info.duration_s,
                                    sample_rate=info.sample_rate, channels=info.channels, created_at=now)],
            created_at=now, updated_at=now)
        self._save(item)
        return item

    def delete(self, item_id: str) -> None:
        d = self._dir(item_id)
        if not d.exists():
            raise NotFound("Audio item not found.")
        shutil.rmtree(d)

    def rename(self, item_id: str, name: str) -> EditorItem:
        item = self.get(item_id)
        item.name = sanitize_stem(name, default=item.name)
        self._save(item)
        return item

    # -- processing ----------------------------------------------------------------------
    def process(self, item_id: str, req: ProcessRequest) -> EditorItem:
        item = self.get(item_id)
        base = self.version(item, req.base_version_id)
        data, sr = audio.read_audio(self.version_path(item, base))
        applied: list[dict[str, Any]] = []
        for op in req.ops:
            data, sr = self._apply(op, data, sr)
            applied.append(op.model_dump(exclude_defaults=True) | {"type": op.type})
            if data.shape[0] == 0:
                raise ValidationFailed("That operation left no audio.", hint="Check the trim range or silence threshold.")
        vid = f"v{len(item.versions)}"
        out = self._dir(item.id) / f"{vid}.wav"
        audio.write_wav(out, data, sr)
        info = audio.probe(out)
        item.versions.append(EditorVersion(
            id=vid, label=req.label.strip() or ", ".join(o["type"].replace("_", " ") for o in applied),
            file=out.name, ops=applied, base_version_id=base.id, duration_s=info.duration_s,
            sample_rate=info.sample_rate, channels=info.channels, created_at=utcnow_iso()))
        self._save(item)
        return item

    def _apply(self, op: Op, data: np.ndarray, sr: int) -> tuple[np.ndarray, int]:
        t = op.type
        if t == "trim":
            return audio.trim(data, sr, op.start_s, op.end_s), sr
        if t == "trim_silence_edges":
            mono = np.abs(audio.to_mono(data)[:, 0])
            thr = 10 ** (op.threshold_db / 20)
            idx = np.where(mono > thr)[0]
            if idx.size == 0:
                raise ValidationFailed("The whole recording is below the silence threshold.",
                                       hint="Lower the threshold (e.g. -55 dB) or check the recording level.")
            pad = int(sr * op.keep_ms / 1000)
            return data[max(0, idx[0] - pad): min(data.shape[0], idx[-1] + 1 + pad)].copy(), sr
        if t == "remove_silence":
            return audio.remove_silence(data, sr, threshold_db=op.threshold_db, min_silence_ms=op.min_silence_ms,
                                        keep_ms=op.keep_ms), sr
        if t == "fade":
            return audio.fade(data, sr, op.fade_in_s, op.fade_out_s), sr
        if t == "insert_silence":
            return audio.insert_silence(data, sr, op.at_s, op.duration_s), sr
        if t == "mono":
            return audio.to_mono(data), sr
        if t == "resample":
            return audio.resample(data, sr, op.sample_rate), op.sample_rate
        if t == "normalize" and op.mode == "peak":
            return audio.peak_normalize(data, op.target_dbfs), sr
        if t in ("normalize", "speed"):
            tmp_in = self.temp / f"{new_id('edit')}-in.wav"
            tmp_out = self.temp / f"{new_id('edit')}-out.wav"
            try:
                audio.write_wav(tmp_in, data, sr, subtype="PCM_24")
                if t == "speed":
                    audio.change_tempo(tmp_in, tmp_out, op.factor)
                else:
                    audio.loudness_normalize(tmp_in, tmp_out, op.target_lufs)
                out, out_sr = audio.read_audio(tmp_out)
                return out, out_sr
            finally:
                tmp_in.unlink(missing_ok=True)
                tmp_out.unlink(missing_ok=True)
        raise ValidationFailed(f"Unsupported operation: {t}")

    def concat(self, req: ConcatRequest) -> EditorItem:
        arrays: list[np.ndarray] = []
        target_sr: int | None = None
        for part in req.parts:
            item = self.get(part.item_id)
            data, sr = audio.read_audio(self.version_path(item, self.version(item, part.version_id)))
            target_sr = target_sr or sr
            arrays.append(audio.resample(data, sr, target_sr) if sr != target_sr else data)
        assert target_sr is not None
        merged = audio.concat(arrays, target_sr, req.gap_ms / 1000)
        tmp = self.temp / f"{new_id('concat')}.wav"
        try:
            audio.write_wav(tmp, merged, target_sr)
            return self.create_from_file(tmp, name=req.name, original_name="merged.wav", source={"type": "concat"})
        finally:
            tmp.unlink(missing_ok=True)

    # -- output ----------------------------------------------------------------------------
    def render(self, item_id: str, version_id: str | None, fmt: str, bitrate_kbps: int = 192) -> Path:
        """Return a file of the requested format in the temp directory (WAV is returned as-is)."""
        item = self.get(item_id)
        v = self.version(item, version_id)
        src = self.version_path(item, v)
        if fmt == "wav":
            return src
        if fmt != "mp3":
            raise ValidationFailed("Format must be wav or mp3.")
        out = self.temp / f"{item.id}-{v.id}-{bitrate_kbps}.mp3"
        audio.encode_mp3(src, out, bitrate_kbps)
        return out

    def export(self, item_id: str, version_id: str | None, fmt: str, exports_dir: Path, bitrate_kbps: int = 192) -> Path:
        item = self.get(item_id)
        v = self.version(item, version_id)
        rendered = self.render(item_id, version_id, fmt, bitrate_kbps)
        dest_dir = safe_join(exports_dir, "editor")
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = unique_path(dest_dir / sanitize_filename(f"{item.name}-{v.id}.{fmt}"))
        shutil.copy2(rendered, dest)
        return dest

    def describe(self, item_id: str, version_id: str | None) -> dict[str, Any]:
        item = self.get(item_id)
        v = self.version(item, version_id)
        path = self.version_path(item, v)
        info = audio.probe(path)
        data, _ = audio.read_audio(path)
        return {**info.to_dict(), "peak_dbfs": audio.peak_dbfs(data), "rms_dbfs": audio.rms_dbfs(data),
                "clipping": bool(np.max(np.abs(data)) >= 0.999) if data.size else False}
