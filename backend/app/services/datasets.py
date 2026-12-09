"""Dataset management for optional fine-tuning: samples, validation and training manifests."""

from __future__ import annotations

import json
import random
import shutil
from pathlib import Path
from typing import Any

from ..core import jsonio
from ..core.errors import NotFound, ValidationFailed
from ..core.safe import new_id, require_id, safe_join, sanitize_filename, utcnow_iso
from ..schemas import Dataset, DatasetCreate, DatasetSample, SampleUpdate
from . import audio
from .text import count_graphemes

RECOMMENDED_MIN_MINUTES = 5.0   # official docs: "5–10 minutes of audio can be enough"
MIN_CLIP_S = 1.0                # docs mention ~1 s as the training minimum
LONG_CLIP_S = 30.0


class DatasetService:
    def __init__(self, root: Path) -> None:
        self.root = root

    def dir(self, dataset_id: str) -> Path:
        return safe_join(self.root, require_id(dataset_id))

    def save(self, d: Dataset) -> Dataset:
        d.updated_at = utcnow_iso()
        jsonio.write_json_atomic(self.dir(d.id) / "dataset.json", d)
        return d

    def get(self, dataset_id: str) -> Dataset:
        try:
            return jsonio.read_model(self.dir(dataset_id) / "dataset.json", Dataset)
        except FileNotFoundError as exc:
            raise NotFound("Dataset not found.") from exc
        except jsonio.CorruptMetadata as exc:
            raise NotFound("This dataset's metadata is damaged.", hint=exc.reason) from exc

    def list(self) -> tuple[list[Dataset], list[dict[str, str]]]:
        items, problems = jsonio.load_models_in(self.root, "dataset.json", Dataset)
        items.sort(key=lambda d: d.updated_at, reverse=True)
        return items, problems

    def create(self, data: DatasetCreate) -> Dataset:
        if not data.consent_confirmed:
            raise ValidationFailed("Please confirm that every recording in this dataset is your own voice or used with permission.")
        now = utcnow_iso()
        d = Dataset(id=new_id("data"), name=data.name.strip(), description=data.description, consent_confirmed=True,
                    created_at=now, updated_at=now)
        (self.dir(d.id) / "audio").mkdir(parents=True)
        (self.dir(d.id) / "original").mkdir()
        return self.save(d)

    def delete(self, dataset_id: str) -> None:
        p = self.dir(dataset_id)
        if not p.exists():
            raise NotFound("Dataset not found.")
        shutil.rmtree(p)

    # ------------------------------------------------------------------ samples
    def add_sample(self, dataset_id: str, src: Path, *, original_name: str, transcript: str = "") -> DatasetSample:
        ds = self.get(dataset_id)
        ext = audio.check_extension(original_name)
        audio.validate_audio_file(src, min_seconds=0.5)
        sid = new_id("smp")
        d = self.dir(ds.id)
        original = d / "original" / f"{sid}{ext}"
        shutil.copy2(src, original)                      # the personal recording is preserved untouched
        wav = d / "audio" / f"{sid}.wav"
        sr_in = audio.probe(original).sample_rate or 48000
        try:
            audio.convert_to_wav(original, wav, sample_rate=min(sr_in, 48000), mono=True)
            info = audio.verify_output(wav, min_seconds=0.3)
        except Exception:
            original.unlink(missing_ok=True)
            wav.unlink(missing_ok=True)
            raise
        sample = DatasetSample(id=sid, audio_file=f"audio/{wav.name}", original_file=f"original/{original.name}",
                               transcript=transcript.strip(), duration_s=round(info.duration_s, 3),
                               sample_rate=info.sample_rate)
        sample.issues = self._sample_issues(d, sample)
        ds.samples.append(sample)
        self.save(ds)
        return sample

    def update_sample(self, dataset_id: str, sample_id: str, data: SampleUpdate) -> Dataset:
        ds = self.get(dataset_id)
        s = next((x for x in ds.samples if x.id == sample_id), None)
        if s is None:
            raise NotFound("Sample not found.")
        if data.ref_sample_id and not any(x.id == data.ref_sample_id and x.id != sample_id for x in ds.samples):
            raise ValidationFailed("The reference sample must be another sample in this dataset.")
        s.transcript = data.transcript.strip()
        s.ref_sample_id = data.ref_sample_id
        s.issues = self._sample_issues(self.dir(ds.id), s)
        return self.save(ds)

    def delete_sample(self, dataset_id: str, sample_id: str) -> Dataset:
        ds = self.get(dataset_id)
        s = next((x for x in ds.samples if x.id == sample_id), None)
        if s is None:
            raise NotFound("Sample not found.")
        for rel in (s.audio_file, s.original_file):
            safe_join(self.dir(ds.id), rel).unlink(missing_ok=True)
        ds.samples = [x for x in ds.samples if x.id != sample_id]
        for x in ds.samples:
            if x.ref_sample_id == sample_id:
                x.ref_sample_id = None
        return self.save(ds)

    def sample_path(self, ds: Dataset, sample_id: str) -> Path:
        s = next((x for x in ds.samples if x.id == sample_id), None)
        if s is None:
            raise NotFound("Sample not found.")
        p = safe_join(self.dir(ds.id), s.audio_file)
        if not p.exists():
            raise NotFound("The sample's audio file is missing.")
        return p

    # ------------------------------------------------------------------ validation
    def _sample_issues(self, d: Path, s: DatasetSample) -> list[str]:
        issues: list[str] = []
        if not (d / s.audio_file).exists():
            return ["audio file is missing"]
        if not s.transcript.strip():
            issues.append("missing transcript")
        if s.duration_s < MIN_CLIP_S:
            issues.append("shorter than 1 second")
        if s.duration_s > LONG_CLIP_S:
            issues.append("longer than 30 seconds (consider splitting)")
        if s.transcript.strip():
            rate = count_graphemes(s.transcript) / max(s.duration_s, 0.1)
            if rate < 2.0:
                issues.append("transcript looks too short for this clip (possible misalignment)")
            elif rate > 30.0:
                issues.append("transcript looks too long for this clip (possible misalignment)")
        return issues

    def validate(self, dataset_id: str) -> dict[str, Any]:
        ds = self.get(dataset_id)
        d = self.dir(ds.id)
        errors: list[str] = []
        warnings: list[str] = []
        missing: list[str] = []
        total = 0.0
        usable = 0
        seen: dict[str, str] = {}
        for s in ds.samples:
            s.issues = self._sample_issues(d, s)
            total += s.duration_s
            if "audio file is missing" in s.issues:
                missing.append(s.id)
            if s.transcript.strip():
                key = s.transcript.strip().lower()
                if key in seen:
                    warnings.append(f"Samples {seen[key]} and {s.id} have identical transcripts.")
                seen[key] = s.id
            if not any(i in ("audio file is missing", "missing transcript") for i in s.issues):
                usable += 1
        if not ds.samples:
            errors.append("The dataset has no samples.")
        if missing:
            errors.append(f"{len(missing)} sample(s) have missing audio files.")
        no_tx = [s.id for s in ds.samples if not s.transcript.strip()]
        if no_tx:
            errors.append(f"{len(no_tx)} sample(s) have no transcript.")
        if usable and total / 60 < RECOMMENDED_MIN_MINUTES:
            warnings.append(f"Only {total / 60:.1f} minutes of audio. The official guide says 5–10 minutes can be enough to adapt a voice.")
        for s in ds.samples:
            for i in s.issues:
                if i not in ("audio file is missing", "missing transcript"):
                    warnings.append(f"{s.id}: {i}")
        self.save(ds)
        return {"valid": not errors and usable > 0, "sample_count": len(ds.samples), "usable_samples": usable,
                "total_seconds": round(total, 2), "errors": errors, "warnings": warnings[:50],
                "dataset": ds.model_dump(mode="json")}

    # ------------------------------------------------------------------ manifests
    def prepare_manifests(self, dataset_id: str, *, val_fraction: float = 0.0, ref_fraction: float = 0.4,
                          seed: int = 1234) -> dict[str, Any]:
        """Write JSONL manifests for the official VoxCPM trainer.

        Audio paths are written as absolute paths so they resolve no matter which working directory the trainer runs in.
        Manifests are rebuilt before every training run, so moving the project folder never leaves stale paths behind.
        """
        report = self.validate(dataset_id)
        if not report["valid"]:
            raise ValidationFailed("The dataset is not ready for training.", hint="; ".join(report["errors"]) or None)
        ds = self.get(dataset_id)
        d = self.dir(ds.id)
        usable = [s for s in ds.samples if s.transcript.strip() and (d / s.audio_file).exists()]
        rng = random.Random(seed)
        shuffled = usable[:]
        rng.shuffle(shuffled)
        n_val = int(round(len(shuffled) * val_fraction)) if len(shuffled) >= 10 else 0
        val, train = shuffled[:n_val], shuffled[n_val:]
        by_id = {s.id: s for s in usable}

        def row(s: DatasetSample, pool: list[DatasetSample]) -> dict[str, Any]:
            item: dict[str, Any] = {"audio": str((d / s.audio_file).resolve()), "text": s.transcript.strip(), "duration": s.duration_s,
                                    "dataset_id": 0}
            ref = by_id.get(s.ref_sample_id or "")
            if ref is None and len(pool) > 1 and rng.random() < ref_fraction:
                ref = rng.choice([x for x in pool if x.id != s.id])
            if ref is not None:
                item["ref_audio"] = str((d / ref.audio_file).resolve())
                item["ref_duration"] = ref.duration_s
            return item

        def write(name: str, rows: list[dict[str, Any]]) -> None:
            tmp = d / f".{name}.tmp"
            tmp.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
            tmp.replace(d / name)

        write("manifest-train.jsonl", [row(s, train) for s in train])
        if val:
            write("manifest-val.jsonl", [row(s, val) for s in val])
        else:
            (d / "manifest-val.jsonl").unlink(missing_ok=True)
        return {"train_samples": len(train), "val_samples": len(val), "train_manifest": "manifest-train.jsonl",
                "val_manifest": "manifest-val.jsonl" if val else None,
                "train_seconds": round(sum(s.duration_s for s in train), 1)}

    def export_name(self, ds: Dataset) -> str:
        return sanitize_filename(ds.name, default="dataset")
