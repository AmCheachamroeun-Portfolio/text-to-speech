// Types mirror backend/app/schemas.py. Only fields the UI relies on are declared strictly.

export type GenerationMode = "standard" | "voice_design" | "clone" | "clone_hifi";
export type TimingAccuracy = "measured-segment" | "measured-scene" | "estimated" | "manual";
export type Language = "km" | "en" | "mixed" | "other";
export type JobStatus =
  | "queued" | "preparing" | "loading_model" | "generating" | "processing_audio"
  | "completed" | "failed" | "cancelled" | "interrupted";
export type JobKind = "tts" | "scenes" | "narration" | "model_download" | "model_test";

export type EngineId = "voxcpm2" | "edge-tts";
export type AvailabilityState = "available" | "disabled" | "deps_missing" | "model_missing" | "init_failed" | "offline" | "service_unavailable";
export interface EngineAvailability {
  state: AvailabilityState; message: string; hint: string | null;
  connection: "ok" | "offline" | "service_unavailable" | "unknown" | null; checked_at: string | null;
}
export interface EngineInfo {
  id: EngineId; label: string; summary: string; traits: string[]; availability: EngineAvailability;
  capabilities: { voice_cloning: boolean; builtin_voices: boolean; rate_pitch_volume: boolean; needs_internet: boolean; needs_model: boolean; voice_preview: boolean };
}
export interface EnginesInfo { mode: "lite" | "full" | "auto"; items: EngineInfo[] }
export interface EdgeSettings { voice: string; rate: number; pitch: number; volume: number }
export interface EdgeVoice { id: string; name: string; gender: string; locale: string }
export interface EdgeVoiceList {
  voices: EdgeVoice[]; source: "online" | "cache" | "builtin"; fetched_at: string | null;
  error: { code: string; message: string; hint: string | null } | null;
}

export interface ApiErrorBody { code: string; message: string; hint?: string | null; details?: Record<string, unknown> }

export interface GenerationParams {
  mode: GenerationMode;
  profile_id: string | null;
  reference_id: string | null;
  voice_description: string;
  style_instruction: string;
  cfg_value: number;
  inference_timesteps: number;
  seed: number | null;
  normalize_text: boolean;
  denoise_reference: boolean;
  retry_badcase: boolean;
  lock_voice: boolean;
  use_pronunciation: boolean;
  pause_sentence_ms: number;
  pause_clause_ms: number;
  pause_paragraph_ms: number;
  post_speed: number;
  output_format: "wav" | "mp3";
  lora_checkpoint: string | null;
}

export interface SegmentRecord {
  index: number; text: string; spoken_text: string; audio_file: string | null;
  start_s: number; end_s: number; pause_after_s: number; kind: string;
}
export interface SubtitleCue { index: number; start_s: number; end_s: number; text: string; accuracy: TimingAccuracy }

export interface GenerationMeta {
  id: string; title: string; kind: "tts" | "scenes" | "sample";
  status: "pending" | "completed" | "failed" | "cancelled" | "interrupted";
  script: string; language: Language; params: GenerationParams;
  profile_id: string | null; profile_name: string | null;
  runtime: Record<string, unknown>; duration_s: number | null; sample_rate: number | null;
  elapsed_s: number | null; realtime_factor: number | null;
  segments: SegmentRecord[]; subtitles: SubtitleCue[]; subtitle_accuracy: TimingAccuracy | null;
  error: string | null; job_id: string | null; created_at: string; updated_at: string;
  audio_available: boolean; mp3_file: string | null;
  engine?: EngineId; voice_label?: string | null; synthetic?: boolean;
}

export interface JobSummary {
  id: string; kind: JobKind; title: string; status: JobStatus; stage_label: string;
  progress: number | null; determinate: boolean; created_at: string;
  started_at: string | null; finished_at: string | null; elapsed_s: number | null;
  audio_duration_s: number | null; realtime_factor: number | null;
  error: string | null; error_hint: string | null; result: Record<string, unknown>;
  cancel_requested?: boolean;
}
export interface JobDetail extends JobSummary { logs: string[] }
export const ACTIVE_STATUSES: JobStatus[] = ["queued", "preparing", "loading_model", "generating", "processing_audio"];

export interface ReferenceTake {
  id: string; filename: string; original_filename: string; source_name: string;
  duration_s: number; sample_rate: number; channels: number; transcript: string; created_at: string;
}
export interface VoiceProfile {
  id: string; name: string; description: string; language: Language;
  references: ReferenceTake[]; active_reference_id: string | null;
  consent_confirmed: boolean; consent_confirmed_at: string | null;
  sample_generation_id: string | null; created_at: string; updated_at: string;
  active_reference: ReferenceTake | null; has_transcript: boolean; warnings?: string[];
}

export type PhraseState = "empty" | "pending" | "queued" | "generating" | "ready" | "outdated" | "failed";
export interface PronunciationHint { term: string; spoken: string; case_sensitive: boolean; whole_word: boolean }
export interface Phrase {
  id: string; text: string; caption_text: string | null; engine_text: string | null; pronunciation: PronunciationHint[];
  pause_after_ms: number | null; profile_id: string | null; style_instruction: string; seed: number | null;
  trim_start_ms: number; trim_end_ms: number; audio_file: string | null; sample_rate: number | null; frames: number | null;
  engine_name: string | null; synthetic: boolean; generated_at: string | null; generation_seconds: number | null;
  peak_dbfs: number | null; error: string | null; state: PhraseState;
  voice_id?: string | null; voice_label?: string | null; voice_changed?: boolean;
}
export interface Scene {
  id: string; order: number; text: string; title: string; profile_id: string | null;
  style_instruction: string; audio_file: string | null; duration_s: number | null;
  status: "empty" | "stale" | "ready" | "failed"; error: string | null;
  pause_after_ms: number | null; segments: SegmentRecord[];
  scene_key: string; phrases: Phrase[];
  voice_label?: string | null; voice_changed?: boolean; synthetic?: boolean;
}
export type NarrationLanguage = "km" | "en" | "mixed";
export interface AudioEnhancement {
  engine: "ffmpeg" | "deepfilternet" | "rnnoise";
  preset: "off" | "gentle" | "balanced" | "strong";
  voice_eq: boolean;
}

export interface NarrationSettings {
  enhancement?: AudioEnhancement;
  language: NarrationLanguage; export_id: string; phrase_pause_ms: number; lead_silence_ms: number; trail_silence_ms: number;
  loudness_target_lufs: number | null; bit_depth: 16 | 24; audio_format: "wav" | "mp3"; mp3_bitrate_kbps: number;
  include_segment_files: boolean; single_take_phrases?: boolean; peak_limiter?: boolean;
  gentle_voice_limits?: boolean;
}
export interface Project {
  /** Absent on data from before engines were selectable, which means VoxCPM2. */
  engine?: EngineId; engine_settings?: Partial<Record<EngineId, Record<string, unknown>>>;
  id: string; name: string; kind: "scenes" | "narration"; default_profile_id: string | null; params: GenerationParams;
  scene_pause_ms: number; fps: number; scenes: Scene[];
  narration_file: string | null; narration_duration_s: number | null;
  narration_outdated: boolean; running: boolean; subtitle_cues_manual: SubtitleCue[] | null;
  narration: NarrationSettings; phrase_stats?: Record<string, number>; id_map?: Record<string, string>;
  created_at: string; updated_at: string;
}
export interface ProjectListItem {
  id: string; name: string; kind: "scenes" | "narration"; scenes: number; phrases?: number; ready: number; updated_at: string;
  narration_duration_s: number | null;
}
export interface TimelineScene {
  id: string; order: number; title: string; start_s: number; end_s: number; duration_s: number; pause_after_s: number;
  start_frame: number; end_frame: number; duration_frames: number;
}
export interface Timeline { fps: number; sample_rate: number; total_s: number; total_frames: number; scenes: TimelineScene[]; timing_accuracy: TimingAccuracy }

export interface EditorVersion { id: string; label: string; duration_s: number; sample_rate: number; channels: number; created_at: string; ops?: unknown[] }
export interface EditorItem { id: string; name: string; versions: EditorVersion[]; original_version_id: string; created_at: string; updated_at: string }

export interface HistoryItem {
  id: string; type: "tts" | "sample" | "scenes"; title: string; status: string; language: Language | null;
  profile_name: string | null; mode: string | null; duration_s: number | null; created_at: string; updated_at: string;
  preview: string; has_audio: boolean; has_mp3: boolean; error: string | null; realtime_factor: number | null;
  engine?: EngineId | null; voice_label?: string | null;
}
export interface ExportItem { name: string; kind: "folder" | "zip" | string; files: number; size_bytes: number; modified: string }

export interface PronunciationEntry { written: string; spoken: string; case_sensitive: boolean; whole_word: boolean; enabled: boolean }

export interface AppSettings {
  schema_version: number; app_language: "en" | "km"; theme: "system" | "light" | "dark";
  default_profile_id: string | null; default_audio_format: "wav" | "mp3"; default_quality: "standard" | "high";
  generation: {
    mode: GenerationMode; cfg_value: number; inference_timesteps: number; seed: number | null;
    normalize_text: boolean; denoise_reference: boolean; retry_badcase: boolean; lock_voice: boolean;
    pause_sentence_ms: number; pause_clause_ms: number; pause_paragraph_ms: number; scene_pause_ms: number; post_speed: number;
  };
  directories: Record<"models_dir" | "profiles_dir" | "datasets_dir" | "generated_dir" | "projects_dir" | "exports_dir" | "temp_dir", string | null>;
  runtime: { device: "auto" | "cuda" | "mps" | "cpu"; load_denoiser: boolean; optimize_cuda: boolean; idle_unload_minutes: number; min_free_disk_gb: number; allow_unverified_training: boolean };
  temp_cleanup_hours: number; remotion_fps: number;
}

export interface Acceleration {
  recommended_device: "cuda" | "mps" | "cpu"; selected_device: string; verified: boolean; note: string;
  cuda: { available: boolean; version: string | null; devices: { name: string; total_memory_bytes: number }[] };
  mps: { built: boolean; available: boolean }; cpu: { available: boolean };
}
export interface HardwareInfo {
  os: { system: string; release: string; python: string };
  cpu: { architecture: string; model: string; apple_silicon: boolean; physical_cores: number | null; logical_cores: number | null };
  memory: { total_bytes: number; available_bytes: number };
  disk: { free_bytes: number; total_bytes: number; used_bytes: number };
  acceleration: Acceleration; warnings: string[];
  runtime: { torch: { installed: boolean; version: string | null; error: string | null }; voxcpm_version: string | null; tools: { ffmpeg: string | null; ffprobe: string | null } };
  estimated_model_memory_gb: Record<"cuda" | "mps" | "cpu", number>;
  training_supported: boolean; training_note: string | null; training: TrainingCapability;
}
export interface TrainingCapability {
  supported: boolean; experimental: boolean; reasons: string[]; script_found: boolean; pinned_tag: string;
  cuda_available: boolean; official_vram_note: string; note: string; running?: boolean;
}

export interface ModelVerification { verified: boolean; device: string; dtype: string; audio_seconds: number; generation_seconds: number; realtime_factor: number; verified_at: string }
export interface ModelsInfo {
  available: { id: string; name: string; parameters: string; license: string; license_url: string; usage_restrictions: string; languages: string[]; capabilities: Record<string, unknown> | string[]; official_requirements: Record<string, unknown> | string[]; sample_rate_out: number };
  installed: { installed: boolean; path: string; size_bytes: number; revision: string | null; downloaded_at: string | null; size_verified: boolean; architecture: string | null; voxcpm_package_version: string | null };
  remote: { total_bytes?: number; files?: number; error?: string } | null;
  download: { job_id: string; status: JobStatus; progress: number | null } | null;
  runtime: { state: string; loaded: boolean; device: string | null; dtype: string | null; load_seconds: number | null; lora: string | null; error: { message: string; hint: string } | null };
  verification: ModelVerification | null;
}
export interface HealthCheck { name: string; ok: boolean; detail: string; severity: string }

export interface DatasetSample { id: string; audio_file: string; transcript: string; duration_s: number; sample_rate: number; ref_sample_id: string | null; issues: string[] }
export interface Dataset { id: string; name: string; description: string; consent_confirmed: boolean; samples: DatasetSample[]; created_at: string; updated_at: string }
export interface DatasetListItem { id: string; name: string; description: string; samples: number; total_seconds: number; updated_at: string; issues: number }
export interface DatasetValidation { valid: boolean; sample_count: number; usable_samples: number; total_seconds: number; errors: string[]; warnings: string[] }
export interface TrainingRun {
  id: string; name: string; status: string; dataset_id: string; created_at: string; started_at?: string; finished_at?: string;
  step?: number; total_steps?: number; loss?: number | null; error?: string | null; checkpoints: { name: string; step?: number }[]; config?: Record<string, unknown>;
}
export interface TrainingConfig {
  dataset_id: string; name: string; method: "lora"; learning_rate: number; num_iters: number; batch_size: number;
  grad_accum_steps: number; warmup_steps: number; save_interval: number; log_interval: number;
  lora_rank: number; lora_alpha: number; lora_dropout: number; val_fraction: number; resume_from: string | null;
}

export interface DashboardData {
  model: { installed: boolean; runtime: ModelsInfo["runtime"]; verification: ModelVerification | null; runtime_ready: boolean };
  hardware: Pick<HardwareInfo, "os" | "cpu" | "memory" | "acceleration" | "warnings"> & { tools: { ffmpeg: string | null; ffprobe: string | null } };
  recent_generations: HistoryItem[];
  profiles: { id: string; name: string; language: Language; has_reference: boolean }[];
  profile_count: number; default_profile_id: string | null;
  storage_bytes: Record<string, number>; disk: HardwareInfo["disk"];
  active_jobs: JobSummary[]; recent_exports: ExportItem[];
}

// ---- narration production
export interface NarrationEntry {
  id: string; index: number; scene_id: string; scene_key: string; state: PhraseState; text: string; caption_text: string | null;
  start_ms: number; end_ms: number; start_sample: number; end_sample: number; samples: number; duration_ms: number;
  pause_after_ms: number; pause_kind: "phrase" | "scene"; trim_start_ms: number; trim_end_ms: number; clip_ms: number;
  synthetic: boolean; speech_start_ms: number | null; speech_end_ms: number | null;
}
export interface NarrationTimeline {
  sample_rate: number | null; total_ms: number; total_samples: number; complete: boolean; lead_ms?: number; trail_ms?: number;
  entries: NarrationEntry[]; missing: { id: string; state: PhraseState; scene_id: string }[];
  scenes: { id: string; key: string; title: string; phrase_ids: string[]; start_ms: number | null; end_ms: number | null }[];
  signature: string | null; synthetic: boolean; accuracy: Record<string, string>; states: Record<string, number>; can_export: boolean;
}
export interface ValidationIssue { severity: "error" | "warning"; code: string; path: string; message: string }
export interface ValidationReport {
  ok: boolean; errors: ValidationIssue[]; warnings: ValidationIssue[]; checks: { name: string; ok: boolean; detail: string }[];
  contract?: { schema_version: string; schema_sha256: string; source_commit: string };
}
export interface NarrationExportResult {
  folder: string | null; path: string; zip: string | null; files: string[]; duration_ms: number; segments: number;
  sample_rate: number; audio_file: string; synthetic: boolean; loudness: Record<string, unknown> | null;
  validation: ValidationReport; contract: { schema_version: string; schema_sha256: string; source_commit: string };
  import_command: string; import_note: string;
}
export interface PhraseText {
  id: string; text: string; caption_text: string; spoken_text: string; spoken_source: string;
  applied: { term: string; spoken: string; source: string }[]; unresolved_terms: string[];
}
