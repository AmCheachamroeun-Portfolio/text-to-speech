# Shared schema: copy, provenance and versioning

The narration format is defined by **Tech Video Studio** (TVS). This repository contains a copy so the app can validate
without needing TVS installed.

| File | What it is |
| --- | --- |
| `contracts/tech-video-studio/narration.schema.json` | **Byte-identical** copy of `schemas/narration.schema.json` in TVS. Never edit it. |
| `contracts/tech-video-studio/SOURCE.json` | Where it came from: repository, commit, schema version, SHA-256, import command |
| `contracts/tech-video-studio/reference/*.md` | Read-only snapshots of TVS's `NARRATION_FORMAT.md` and `VOICE_STUDIO_INTEGRATION.md` |

Current copy: schema **1.0.0**, TVS commit `5b412f6b60513aa3ed2712767f53c2f06bec172c`,
SHA-256 `87c9aeb41f97ecda34a740c043af2d574eefe44dc9c1a3b7439bfa686dcfe275`. A test fails if the file no longer matches the SHA
recorded in `SOURCE.json`, and the Export tab shows the version and commit in use (`GET /api/narration/contract`).

## When Tech Video Studio changes the contract

* **Patch / minor (1.x):** copy the new `schemas/narration.schema.json` over ours, update `SOURCE.json` (commit, version,
  SHA-256), port any new cross-field rule from TVS's `src/lib/narration/validate.ts` into
  `backend/app/services/narration_contract.py`, run the tests and `./scripts/verify-tvs-import.sh`.
* **Major (2.0):** the importer rejects it by design and so does this app (`unsupported-schema-version`). Plan a migration
  deliberately; do not just bump the number.

The JSON Schema covers structure only. The ordering/overlap/scene rules are written in TVS code, so they exist twice: in
TVS and in `narration_contract.py`. The cross-project test (`tests/test_tvs_importer.py`) is what catches them drifting
apart. Do not edit Tech Video Studio from this repository.
