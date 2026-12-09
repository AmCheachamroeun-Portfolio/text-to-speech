"""Voice profiles: one folder per profile with reference audio + JSON metadata."""

from __future__ import annotations

import io
import json
import shutil
import zipfile
from pathlib import Path
from typing import Any

from ..core import jsonio
from ..core.errors import Conflict, InvalidAudio, NotFound, ValidationFailed
from ..core.safe import new_id, require_id, safe_join, sanitize_filename, utcnow_iso
from ..schemas import ProfileCreate, ProfileUpdate, ReferenceTake, VoiceProfile
from . import audio

MAX_IMPORT_BYTES = 500 * 1024 * 1024


class ProfileService:
    def __init__(self, root: Path, temp: Path) -> None:
        self.root = root
        self.temp = temp

    # -- paths -----------------------------------------------------------------------------
    def dir(self, profile_id: str) -> Path:
        return safe_join(self.root, require_id(profile_id))

    def _save(self, p: VoiceProfile) -> VoiceProfile:
        p.updated_at = utcnow_iso()
        jsonio.write_json_atomic(self.dir(p.id) / "profile.json", p)
        return p

    # -- read ------------------------------------------------------------------------------
    def get(self, profile_id: str) -> VoiceProfile:
        try:
            return jsonio.read_model(self.dir(profile_id) / "profile.json", VoiceProfile)
        except FileNotFoundError as exc:
            raise NotFound("Voice profile not found.") from exc
        except jsonio.CorruptMetadata as exc:
            raise NotFound("This voice profile's metadata is damaged.",
                           hint=f"{exc.reason}. Its audio files are still in the profile folder.") from exc

    def list(self, query: str = "") -> tuple[list[VoiceProfile], list[dict[str, str]]]:
        items, problems = jsonio.load_models_in(self.root, "profile.json", VoiceProfile)
        q = query.strip().lower()
        if q:
            items = [p for p in items if q in p.name.lower() or q in p.description.lower()]
        items.sort(key=lambda p: p.name.lower())
        return items, problems

    def reference_path(self, profile: VoiceProfile, reference_id: str | None = None) -> Path | None:
        take = self.take(profile, reference_id)
        return None if take is None else safe_join(self.dir(profile.id), "references", take.filename)

    def take(self, profile: VoiceProfile, reference_id: str | None = None) -> ReferenceTake | None:
        rid = reference_id or profile.active_reference_id
        for t in profile.references:
            if t.id == rid:
                return t
        return profile.references[0] if profile.references and reference_id is None else None

    def original_path(self, profile: VoiceProfile, take: ReferenceTake) -> Path:
        return safe_join(self.dir(profile.id), "original", take.original_filename)

    # -- create / update -------------------------------------------------------------------
    def create(self, data: ProfileCreate) -> VoiceProfile:
        if not data.consent_confirmed:
            raise ValidationFailed(
                "Please confirm that you own this voice or have permission to clone it.",
                hint="Voice Cloning Studio only creates profiles from voices you are allowed to use.")
        now = utcnow_iso()
        profile = VoiceProfile(id=new_id("voice"), name=data.name, description=data.description,
                               language=data.language, consent_confirmed=True, consent_confirmed_at=now,
                               created_at=now, updated_at=now)
        (self.dir(profile.id) / "references").mkdir(parents=True)
        (self.dir(profile.id) / "original").mkdir()
        return self._save(profile)

    def update(self, profile_id: str, data: ProfileUpdate) -> VoiceProfile:
        p = self.get(profile_id)
        if data.name is not None:
            p.name = data.name.strip() or p.name
        if data.description is not None:
            p.description = data.description
        if data.language is not None:
            p.language = data.language
        if data.active_reference_id is not None:
            if not any(t.id == data.active_reference_id for t in p.references):
                raise ValidationFailed("That reference recording does not belong to this profile.")
            p.active_reference_id = data.active_reference_id
        return self._save(p)

    def confirm_consent(self, profile_id: str) -> VoiceProfile:
        """Record that the user states they own this voice or have permission to use it (needed after an import)."""
        p = self.get(profile_id)
        p.consent_confirmed = True
        p.consent_confirmed_at = utcnow_iso()
        return self._save(p)

    def set_transcript(self, profile_id: str, reference_id: str, transcript: str) -> VoiceProfile:
        p = self.get(profile_id)
        for t in p.references:
            if t.id == reference_id:
                t.transcript = transcript.strip()
                return self._save(p)
        raise NotFound("Reference recording not found.")

    def duplicate(self, profile_id: str, new_name: str | None = None) -> VoiceProfile:
        src = self.get(profile_id)
        now = utcnow_iso()
        clone = src.model_copy(deep=True)
        clone.id = new_id("voice")
        clone.name = (new_name or f"{src.name} copy")[:80]
        clone.sample_generation_id = None
        clone.created_at = clone.updated_at = now
        shutil.copytree(self.dir(src.id), self.dir(clone.id), ignore=shutil.ignore_patterns("profile.json", ".*"))
        return self._save(clone)

    def delete(self, profile_id: str) -> None:
        d = self.dir(profile_id)
        if not d.exists():
            raise NotFound("Voice profile not found.")
        if safe_join(self.root, profile_id) != d:
            raise ValidationFailed("Refusing to delete outside the profile directory.")
        shutil.rmtree(d)

    # -- references ------------------------------------------------------------------------
    def add_reference(self, profile_id: str, src: Path, *, original_name: str, transcript: str = "",
                      make_active: bool = True, original_src: Path | None = None) -> tuple[VoiceProfile, list[str]]:
        """Ingest a recording as a new take. The original upload is preserved untouched in ``original/``.

        ``original_src`` is used when ``src`` is an already-edited version (from the Voice Cloning editor): the
        untouched original is stored, and ``src`` becomes the processed reference.
        """
        profile = self.get(profile_id)
        ext = audio.check_extension(original_name)
        audio.validate_audio_file(src)
        take_id = new_id("take")
        d = self.dir(profile.id)
        original = d / "original" / f"{take_id}{ext}"
        original.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(original_src or src, original)
        processed = d / "references" / f"{take_id}.wav"
        sr_src = audio.probe(src).sample_rate or 48000
        try:
            # model reads any rate; keep up to 48 kHz, downmix to mono (what the model uses)
            audio.convert_to_wav(src, processed, sample_rate=min(sr_src, 48000), mono=True)
            info = audio.verify_output(processed, min_seconds=audio.MIN_AUDIO_SECONDS)
        except InvalidAudio:
            original.unlink(missing_ok=True)
            processed.unlink(missing_ok=True)
            raise
        take = ReferenceTake(id=take_id, filename=processed.name, original_filename=original.name,
                             source_name=sanitize_filename(original_name), duration_s=round(info.duration_s, 3),
                             sample_rate=info.sample_rate, channels=info.channels, transcript=transcript.strip(),
                             created_at=utcnow_iso())
        profile.references.append(take)
        if make_active or profile.active_reference_id is None:
            profile.active_reference_id = take.id
        self._save(profile)
        return profile, reference_warnings(processed, info.duration_s, bool(transcript.strip()))

    def delete_reference(self, profile_id: str, reference_id: str) -> VoiceProfile:
        p = self.get(profile_id)
        take = next((t for t in p.references if t.id == reference_id), None)
        if take is None:
            raise NotFound("Reference recording not found.")
        (self.dir(p.id) / "references" / take.filename).unlink(missing_ok=True)
        (self.dir(p.id) / "original" / take.original_filename).unlink(missing_ok=True)
        p.references = [t for t in p.references if t.id != reference_id]
        if p.active_reference_id == reference_id:
            p.active_reference_id = p.references[0].id if p.references else None
        return self._save(p)

    # -- import / export -------------------------------------------------------------------
    def export_zip(self, profile_id: str) -> Path:
        p = self.get(profile_id)
        out = self.temp / f"{sanitize_filename(p.name)}-{p.id}.vcsprofile.zip"
        d = self.dir(p.id)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(d / "profile.json", "profile.json")
            for t in p.references:
                for sub, fn in (("references", t.filename), ("original", t.original_filename)):
                    f = d / sub / fn
                    if f.exists():
                        zf.write(f, f"{sub}/{fn}")
        return out

    def import_zip(self, data: bytes) -> VoiceProfile:
        if len(data) > MAX_IMPORT_BYTES:
            raise ValidationFailed("That archive is too large to import.")
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as exc:
            raise ValidationFailed("That file is not a valid profile archive.") from exc
        with zf:
            names = zf.namelist()
            for n in names:  # zip-slip / unexpected entries
                parts = Path(n).parts
                if n.startswith("/") or ".." in parts or (len(parts) > 1 and parts[0] not in ("references", "original")):
                    raise ValidationFailed("The archive contains unexpected paths and was rejected.")
            if "profile.json" not in names:
                raise ValidationFailed("The archive has no profile.json.")
            try:
                raw = json.loads(zf.read("profile.json").decode("utf-8"))
            except (ValueError, UnicodeDecodeError) as exc:
                raise ValidationFailed("profile.json in the archive is not valid.") from exc
            try:
                incoming = VoiceProfile.model_validate(raw)
            except Exception as exc:
                raise ValidationFailed("profile.json in the archive does not match the expected format.") from exc
            new = incoming.model_copy(deep=True)
            new.id = new_id("voice")
            now = utcnow_iso()
            new.created_at = new.updated_at = now
            new.sample_generation_id = None
            new.consent_confirmed = False   # the importer must re-confirm rights to this voice
            new.consent_confirmed_at = None
            d = self.dir(new.id)
            (d / "references").mkdir(parents=True)
            (d / "original").mkdir()
            kept: list[ReferenceTake] = []
            for t in new.references:
                ok = True
                for sub, fn in (("references", t.filename), ("original", t.original_filename)):
                    arc = f"{sub}/{fn}"
                    if arc not in names:
                        ok = sub == "original"
                        if not ok:
                            break
                        continue
                    target = safe_join(d / sub, sanitize_filename(fn))
                    target.write_bytes(zf.read(arc))
                if ok:
                    try:
                        audio.validate_audio_file(d / "references" / t.filename)
                        kept.append(t)
                    except InvalidAudio:
                        (d / "references" / t.filename).unlink(missing_ok=True)
            new.references = kept
            if not any(t.id == new.active_reference_id for t in kept):
                new.active_reference_id = kept[0].id if kept else None
            return self._save(new)

    def require_usable(self, profile_id: str, *, need_transcript: bool) -> tuple[VoiceProfile, ReferenceTake, Path]:
        p = self.get(profile_id)
        if not p.consent_confirmed:
            raise Conflict("Rights to this voice have not been confirmed.",
                           hint="Open the profile and confirm that you own the voice or have permission to use it.")
        take = self.take(p)
        if take is None:
            raise ValidationFailed("This profile has no reference recording.", hint="Add a recording in Voice Profiles.")
        path = safe_join(self.dir(p.id), "references", take.filename)
        if not path.exists():
            raise NotFound("The reference audio file is missing from the profile folder.",
                           hint="Re-upload the recording to this profile.")
        if need_transcript and not take.transcript.strip():
            raise ValidationFailed("High-fidelity cloning needs the exact transcript of the reference recording.",
                                   hint="Add the transcript to the reference, or switch to reference-only cloning.")
        return p, take, path


def reference_warnings(path: Path, duration_s: float, has_transcript: bool) -> list[str]:
    """Advisory checks. The official docs call 5–30 s of clean speech practical for cloning."""
    warns: list[str] = []
    if duration_s < 3:
        warns.append("Very short reference (<3 s). Use 5–30 seconds of clear speech for better similarity.")
    elif duration_s < 5:
        warns.append("Short reference. 5–30 seconds usually gives better results.")
    if duration_s > 60:
        warns.append("Long reference (>60 s). 5–30 seconds is the practical range; consider trimming.")
    try:
        data, _ = audio.read_audio(path)
        pk, rms = audio.peak_dbfs(data), audio.rms_dbfs(data)
        if pk is not None and pk >= -0.1:
            warns.append("The recording clips (peak at 0 dBFS). Re-record a little quieter.")
        if rms is not None and rms < -38:
            warns.append("The recording is very quiet. Normalise it or record closer to the microphone.")
    except Exception:  # noqa: BLE001 - advisory only
        pass
    if not has_transcript:
        warns.append("No transcript yet. Add one to enable high-fidelity cloning.")
    return warns


def profile_summary(p: VoiceProfile) -> dict[str, Any]:
    take = next((t for t in p.references if t.id == p.active_reference_id), None)
    return {**p.model_dump(mode="json"), "active_reference": None if take is None else take.model_dump(mode="json"),
            "has_transcript": bool(take and take.transcript.strip())}
