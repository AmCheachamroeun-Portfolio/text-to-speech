import type { GenerationMode, GenerationParams, VoiceProfile } from "@/api/types";
import { Notice, Select, Slider, TextInput, Toggle } from "./ui";

export const MODES: { id: GenerationMode; label: string; help: string }[] = [
  { id: "standard", label: "Standard voice", help: "No reference. VoxCPM2 picks a voice each time, so it will differ between runs." },
  { id: "voice_design", label: "Voice design", help: "Describe the voice in words, e.g. “warm middle-aged woman, calm”. Native VoxCPM2 feature; results vary." },
  { id: "clone", label: "Controllable cloning", help: "Uses your reference recording for the timbre. Style instructions still work." },
  { id: "clone_hifi", label: "High-fidelity cloning", help: "Continues from your reference and its exact transcript for the closest match. Style instructions are ignored." },
];

export function defaultParams(partial?: Partial<GenerationParams>): GenerationParams {
  return {
    mode: "standard", profile_id: null, reference_id: null, voice_description: "", style_instruction: "",
    cfg_value: 2.0, inference_timesteps: 10, seed: null, normalize_text: false, denoise_reference: false,
    retry_badcase: true, lock_voice: true, use_pronunciation: true, pause_sentence_ms: 250, pause_clause_ms: 120,
    pause_paragraph_ms: 450, post_speed: 1.0, output_format: "wav", lora_checkpoint: null, ...partial,
  };
}

interface Props {
  params: GenerationParams;
  onChange: (p: GenerationParams) => void;
  profiles: VoiceProfile[];
  checkpoints?: string[];
  showAdvanced?: boolean;
}

export function ParamsPanel({ params, onChange, profiles, checkpoints = [], showAdvanced = true }: Props) {
  const set = <K extends keyof GenerationParams>(k: K, v: GenerationParams[K]) => onChange({ ...params, [k]: v });
  const needsProfile = params.mode === "clone" || params.mode === "clone_hifi";
  const profile = profiles.find((p) => p.id === params.profile_id);
  const mode = MODES.find((m) => m.id === params.mode);

  return (
    <div className="space-y-5">
      <div className="space-y-1.5">
        <label htmlFor="p-mode" className="block text-[13px] font-medium">Voice mode</label>
        <Select id="p-mode" value={params.mode} onChange={(e) => set("mode", e.target.value as GenerationMode)}>
          {MODES.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
        </Select>
        {mode && <p className="text-xs text-muted">{mode.help}</p>}
      </div>

      {needsProfile && (
        <div className="space-y-1.5">
          <label htmlFor="p-profile" className="block text-[13px] font-medium">Voice profile</label>
          <Select id="p-profile" value={params.profile_id ?? ""} onChange={(e) => onChange({ ...params, profile_id: e.target.value || null, reference_id: null })}>
            <option value="">Choose a profile…</option>
            {profiles.map((p) => <option key={p.id} value={p.id} disabled={!p.consent_confirmed || p.references.length === 0}>
              {p.name}{!p.references.length ? " (no recording)" : !p.consent_confirmed ? " (rights not confirmed)" : ""}
            </option>)}
          </Select>
          {profile && profile.references.length > 1 && (
            <Select aria-label="Reference recording" value={params.reference_id ?? profile.active_reference_id ?? ""} onChange={(e) => set("reference_id", e.target.value)}>
              {profile.references.map((r, i) => <option key={r.id} value={r.id}>Recording {i + 1} · {r.duration_s.toFixed(1)} s{r.transcript ? "" : " · no transcript"}</option>)}
            </Select>
          )}
          {params.mode === "clone_hifi" && profile && !profile.has_transcript && (
            <Notice tone="warn" title="This profile has no transcript">High-fidelity cloning needs the exact words spoken in the reference. Add it in Voice Profiles.</Notice>
          )}
        </div>
      )}

      {params.mode === "voice_design" && (
        <div className="space-y-1.5">
          <label htmlFor="p-desc" className="block text-[13px] font-medium">Describe the voice</label>
          <TextInput id="p-desc" maxLength={300} value={params.voice_description} onChange={(e) => set("voice_description", e.target.value)} placeholder="Calm young woman, clear and friendly" />
        </div>
      )}

      {params.mode !== "clone_hifi" && (
        <div className="space-y-1.5">
          <label htmlFor="p-style" className="block text-[13px] font-medium">Style instruction <span className="font-normal text-muted">(optional)</span></label>
          <TextInput id="p-style" maxLength={300} value={params.style_instruction} onChange={(e) => set("style_instruction", e.target.value)} placeholder="slower, warm, slightly smiling" />
          <p className="text-xs text-muted">Sent to VoxCPM2 as a natural-language hint. It is guidance, not a guarantee.</p>
        </div>
      )}

      {showAdvanced && (
        <details className="group rounded-xl border border-line bg-raised px-4 py-3">
          <summary className="cursor-pointer select-none text-[13px] font-medium">Advanced settings</summary>
          <div className="mt-4 space-y-5">
            <Slider label="Guidance (CFG)" value={params.cfg_value} min={0.5} max={5} step={0.1} onChange={(v) => set("cfg_value", v)} format={(v) => v.toFixed(1)}
              hint="Higher follows the text and reference more strictly; too high can sound strained. Default 2.0." />
            <Slider label="Inference steps" value={params.inference_timesteps} min={4} max={30} step={1} onChange={(v) => set("inference_timesteps", v)}
              hint="More steps can improve quality but take longer. Default 10." />
            <Slider label="Playback speed (post-processing)" value={params.post_speed} min={0.5} max={2} step={0.05} onChange={(v) => set("post_speed", v)} format={(v) => `${v.toFixed(2)}×`}
              hint="Applied afterwards with FFmpeg. VoxCPM2 has no native speed control, so large changes can sound unnatural." />
            <PauseFields params={params} onChange={onChange} />
            <div className="space-y-1.5">
              <label htmlFor="p-seed" className="block text-[13px] font-medium">Seed <span className="font-normal text-muted">(optional)</span></label>
              <TextInput id="p-seed" inputMode="numeric" value={params.seed ?? ""} placeholder="random"
                onChange={(e) => { const n = e.target.value.trim() === "" ? null : Number(e.target.value); set("seed", n != null && Number.isInteger(n) && n >= 0 ? n : null); }} />
              <p className="text-xs text-muted">Best-effort: VoxCPM2 has no official seed option, so identical output is not guaranteed.</p>
            </div>
            <Toggle checked={params.lock_voice} onChange={(v) => set("lock_voice", v)} label="Keep the voice consistent across sentences"
              hint="Experimental. Without a reference, the first sentence becomes the voice reference for the rest, so a long text doesn't change voice midway." />
            <PronunciationToggle params={params} onChange={onChange} />
            <Toggle checked={params.normalize_text} onChange={(v) => set("normalize_text", v)} label="Let the model normalise text" hint="Numbers, dates and symbols are read out. Can change how Khmer text is spoken." />
            <Toggle checked={params.retry_badcase} onChange={(v) => set("retry_badcase", v)} label="Retry bad outputs automatically" hint="VoxCPM2 retries if the audio looks cut off or too long." />
            {needsProfile && <Toggle checked={params.denoise_reference} onChange={(v) => set("denoise_reference", v)} label="Clean the reference first" hint="Needs the optional denoiser model (Settings → Runtime). May slightly change the voice." />}
            {checkpoints.length > 0 && (
              <div className="space-y-1.5">
                <label htmlFor="p-lora" className="block text-[13px] font-medium">Fine-tuned LoRA</label>
                <Select id="p-lora" value={params.lora_checkpoint ?? ""} onChange={(e) => set("lora_checkpoint", e.target.value || null)}>
                  <option value="">None (base model)</option>
                  {checkpoints.map((c) => <option key={c} value={c}>{c}</option>)}
                </Select>
              </div>
            )}
            <OutputFormatField params={params} onChange={onChange} />
          </div>
        </details>
      )}
    </div>
  );
}

/* Options that mean the same for every engine. VoxCPM2 shows them under "Advanced settings"; Edge TTS shows only these. */
type SharedProps = { params: GenerationParams; onChange: (p: GenerationParams) => void };

function PauseFields({ params, onChange }: SharedProps) {
  return (
    <div className="grid grid-cols-3 gap-3">
      <PauseField label="Sentence pause" value={params.pause_sentence_ms} onChange={(v) => onChange({ ...params, pause_sentence_ms: v })} />
      <PauseField label="Clause pause" value={params.pause_clause_ms} onChange={(v) => onChange({ ...params, pause_clause_ms: v })} />
      <PauseField label="Paragraph pause" value={params.pause_paragraph_ms} onChange={(v) => onChange({ ...params, pause_paragraph_ms: v })} />
    </div>
  );
}

function PronunciationToggle({ params, onChange }: SharedProps) {
  return <Toggle checked={params.use_pronunciation} onChange={(v) => onChange({ ...params, use_pronunciation: v })} label="Use pronunciation dictionary" hint="Changes only what is spoken, never the text shown or exported." />;
}

function OutputFormatField({ params, onChange }: SharedProps) {
  return (
    <div className="space-y-1.5">
      <label htmlFor="p-fmt" className="block text-[13px] font-medium">Also save as</label>
      <Select id="p-fmt" value={params.output_format} onChange={(e) => onChange({ ...params, output_format: e.target.value as "wav" | "mp3" })}>
        <option value="wav">WAV only</option><option value="mp3">WAV and MP3</option>
      </Select>
    </div>
  );
}

export function SharedOptions({ params, onChange }: SharedProps) {
  return (
    <details className="rounded-xl border border-line bg-raised px-4 py-3">
      <summary className="cursor-pointer select-none text-[13px] font-medium">Pauses, pronunciation and output</summary>
      <div className="mt-4 space-y-5">
        <PauseFields params={params} onChange={onChange} />
        <PronunciationToggle params={params} onChange={onChange} />
        <OutputFormatField params={params} onChange={onChange} />
      </div>
    </details>
  );
}

function PauseField({ label, value, onChange }: { label: string; value: number; onChange: (v: number) => void }) {
  return (
    <div className="space-y-1.5">
      <label className="block text-xs font-medium">{label}</label>
      <div className="relative">
        <TextInput type="number" min={0} max={10000} step={50} value={value} onChange={(e) => onChange(Math.max(0, Math.min(10000, Number(e.target.value) || 0)))} />
        <span className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-xs text-muted">ms</span>
      </div>
    </div>
  );
}
