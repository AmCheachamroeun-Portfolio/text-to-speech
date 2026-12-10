# API reference

The backend exposes a JSON API under `/api` on `http://127.0.0.1:8000`. It is for this app's interface; it is not a public
service and has no authentication (it only listens on this computer). Interactive docs while the app runs:
**http://localhost:8000/api/docs**. This table was generated from the app's own OpenAPI schema (125 operations).

Errors always look like `{"error": {"code", "message", "hint", "details"}}`. Destructive calls need `?confirm=true`.
Live job updates: `GET /api/jobs/stream` (Server-Sent Events).

## Speech engines

* `GET /api/engines`: mode (`lite`, `full`, `auto`) and, per engine, capabilities and availability. Contacts nothing.
* `POST /api/engines/{id}/check`: checks availability now (for Edge this contacts Microsoft).
* `GET /api/engines/{id}/voices?refresh=`: voice list with its source (`online`, `cache`, `builtin`).
* `POST /api/engines/{id}/preview`: `{engine_settings, text?}` returns MP3.
* `POST /api/tts` and project create/update accept `engine` (default `voxcpm2`) and `engine_settings`. Engines reject
  settings that are not theirs.
* Generating part of a project that holds audio from another voice answers `409 mixed_voices`; send `allow_mixed: true`
  to accept.

| Method | Path | Handler |
| --- | --- | --- |
| GET | `/api/dashboard` | Dashboard |
| GET | `/api/datasets` | List Datasets |
| POST | `/api/datasets` | Create Dataset |
| GET | `/api/datasets/{dataset_id}` | Get Dataset |
| DELETE | `/api/datasets/{dataset_id}` | Delete Dataset |
| POST | `/api/datasets/{dataset_id}/manifests` | Prepare Manifests |
| POST | `/api/datasets/{dataset_id}/samples` | Add Sample |
| PATCH | `/api/datasets/{dataset_id}/samples/{sample_id}` | Update Sample |
| DELETE | `/api/datasets/{dataset_id}/samples/{sample_id}` | Delete Sample |
| GET | `/api/datasets/{dataset_id}/samples/{sample_id}/audio` | Sample Audio |
| POST | `/api/datasets/{dataset_id}/validate` | Validate Dataset |
| POST | `/api/editor/concat` | Editor Concat |
| POST | `/api/editor/import` | Editor Import |
| GET | `/api/editor/items` | Editor Items |
| POST | `/api/editor/items` | Editor Upload |
| GET | `/api/editor/items/{item_id}` | Editor Item |
| PATCH | `/api/editor/items/{item_id}` | Editor Rename |
| DELETE | `/api/editor/items/{item_id}` | Editor Delete |
| GET | `/api/editor/items/{item_id}/original` | Editor Original |
| POST | `/api/editor/items/{item_id}/process` | Editor Process |
| GET | `/api/editor/items/{item_id}/versions/{version_id}/audio` | Editor Audio |
| GET | `/api/editor/items/{item_id}/versions/{version_id}/download` | Editor Download |
| POST | `/api/editor/items/{item_id}/versions/{version_id}/export` | Editor Export |
| GET | `/api/editor/items/{item_id}/versions/{version_id}/info` | Editor Info |
| GET | `/api/editor/items/{item_id}/versions/{version_id}/peaks` | Editor Peaks |
| GET | `/api/engines` | List Engines |
| POST | `/api/engines/{engine_id}/check` | Check Engine |
| POST | `/api/engines/{engine_id}/preview` | Preview |
| GET | `/api/engines/{engine_id}/voices` | Voices |
| GET | `/api/exports` | List Exports |
| POST | `/api/exports/open` | Open Exports |
| GET | `/api/exports/{name}/download` | Download Export |
| GET | `/api/generations/{gen_id}` | Get Generation |
| PATCH | `/api/generations/{gen_id}` | Rename Generation |
| DELETE | `/api/generations/{gen_id}` | Delete Generation |
| GET | `/api/generations/{gen_id}/audio` | Generation Audio |
| GET | `/api/generations/{gen_id}/download` | Generation Download |
| POST | `/api/generations/{gen_id}/export` | Export Generation |
| GET | `/api/generations/{gen_id}/peaks` | Generation Peaks |
| POST | `/api/generations/{gen_id}/regenerate` | Regenerate |
| GET | `/api/generations/{gen_id}/subtitles` | Get Subtitles |
| PUT | `/api/generations/{gen_id}/subtitles` | Put Subtitles |
| GET | `/api/generations/{gen_id}/subtitles.{fmt}` | Subtitles File |
| GET | `/api/hardware` | Get Hardware |
| GET | `/api/health` | Health |
| GET | `/api/history` | History |
| GET | `/api/jobs` | List Jobs |
| GET | `/api/jobs/stream` | Jobs Stream |
| GET | `/api/jobs/{job_id}` | Get Job |
| DELETE | `/api/jobs/{job_id}` | Delete Job |
| POST | `/api/jobs/{job_id}/cancel` | Cancel Job |
| POST | `/api/jobs/{job_id}/retry` | Retry Job |
| GET | `/api/models` | Models Info |
| POST | `/api/models/download` | Models Download |
| GET | `/api/models/health` | Models Health |
| DELETE | `/api/models/installation` | Models Delete |
| POST | `/api/models/load` | Models Load |
| POST | `/api/models/test` | Models Test |
| POST | `/api/models/unload` | Models Unload |
| GET | `/api/narration/contract` | Contract Info |
| GET | `/api/narration/projects/{project_id}/audio` | Full Audio |
| GET | `/api/narration/projects/{project_id}/captions.{fmt}` | Captions |
| POST | `/api/narration/projects/{project_id}/convert` | Convert Classic |
| POST | `/api/narration/projects/{project_id}/export` | Export |
| POST | `/api/narration/projects/{project_id}/generate` | Generate |
| POST | `/api/narration/projects/{project_id}/import` | Import Script |
| GET | `/api/narration/projects/{project_id}/phrases/{phrase_id}/audio` | Phrase Audio |
| GET | `/api/narration/projects/{project_id}/pronunciation` | Pronunciation |
| PUT | `/api/narration/projects/{project_id}/settings` | Put Settings |
| PUT | `/api/narration/projects/{project_id}/structure` | Put Structure |
| GET | `/api/narration/projects/{project_id}/timeline` | Timeline |
| POST | `/api/narration/projects/{project_id}/validate` | Validate |
| GET | `/api/narration/projects/{project_id}/waveform` | Waveform |
| POST | `/api/narration/split` | Split |
| GET | `/api/profiles` | List Profiles |
| POST | `/api/profiles` | Create Profile |
| POST | `/api/profiles/from-editor` | Profile From Editor |
| POST | `/api/profiles/import` | Import Profile |
| GET | `/api/profiles/{profile_id}` | Get Profile |
| PATCH | `/api/profiles/{profile_id}` | Update Profile |
| DELETE | `/api/profiles/{profile_id}` | Delete Profile |
| POST | `/api/profiles/{profile_id}/confirm-consent` | Confirm Consent |
| POST | `/api/profiles/{profile_id}/default` | Set Default Profile |
| POST | `/api/profiles/{profile_id}/duplicate` | Duplicate Profile |
| GET | `/api/profiles/{profile_id}/export` | Export Profile |
| POST | `/api/profiles/{profile_id}/references` | Add Reference |
| PATCH | `/api/profiles/{profile_id}/references/{reference_id}` | Set Reference Transcript |
| DELETE | `/api/profiles/{profile_id}/references/{reference_id}` | Delete Reference |
| GET | `/api/profiles/{profile_id}/references/{reference_id}/audio` | Reference Audio |
| POST | `/api/profiles/{profile_id}/sample` | Profile Sample |
| GET | `/api/projects` | List Projects |
| POST | `/api/projects` | Create Project |
| GET | `/api/projects/{project_id}` | Get Project |
| PATCH | `/api/projects/{project_id}` | Update Project |
| DELETE | `/api/projects/{project_id}` | Delete Project |
| POST | `/api/projects/{project_id}/export` | Export Project |
| POST | `/api/projects/{project_id}/generate` | Generate Scenes |
| POST | `/api/projects/{project_id}/merge` | Merge Project |
| GET | `/api/projects/{project_id}/narration` | Narration Audio |
| PUT | `/api/projects/{project_id}/scenes` | Replace Scenes |
| GET | `/api/projects/{project_id}/scenes/{scene_id}/audio` | Scene Audio |
| GET | `/api/projects/{project_id}/subtitles` | Project Subtitles |
| PUT | `/api/projects/{project_id}/subtitles` | Put Project Subtitles |
| DELETE | `/api/projects/{project_id}/subtitles` | Reset Project Subtitles |
| GET | `/api/projects/{project_id}/subtitles.{fmt}` | Project Subtitles File |
| GET | `/api/projects/{project_id}/timeline` | Timeline |
| GET | `/api/pronunciation` | Get Pronunciation |
| PUT | `/api/pronunciation` | Put Pronunciation |
| GET | `/api/resources` | Resources |
| POST | `/api/scripts/split` | Split Script |
| GET | `/api/settings` | Get Settings |
| PUT | `/api/settings` | Put Settings |
| POST | `/api/settings/reset` | Reset Settings |
| POST | `/api/system/cleanup-temp` | Cleanup |
| GET | `/api/training/capability` | Capability |
| GET | `/api/training/checkpoints` | Checkpoints |
| GET | `/api/training/runs` | List Runs |
| POST | `/api/training/runs` | Start Training |
| GET | `/api/training/runs/{run_id}` | Get Run |
| DELETE | `/api/training/runs/{run_id}` | Delete Run |
| GET | `/api/training/runs/{run_id}/logs` | Run Logs |
| POST | `/api/training/stop` | Stop Training |
| POST | `/api/tts` | Tts |
| POST | `/api/tts/estimate` | Tts Estimate |
| POST | `/api/tts/segments` | Tts Segments |
