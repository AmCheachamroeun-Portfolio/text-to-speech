import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api, errorMessage } from "@/api/client";
import { keys, useProfiles, useSettings } from "@/api/queries";
import type { AppSettings, PronunciationEntry } from "@/api/types";
import { Button, Card, ConfirmDialog, ErrorNotice, Field, Notice, PageHeader, Select, Spinner, Tabs, TextInput, Toggle } from "@/components/ui";
import { useUi } from "@/store/ui";

type Tab = "general" | "generation" | "folders" | "runtime" | "pronunciation" | "maintenance";
const DIR_LABELS: Record<keyof AppSettings["directories"], string> = {
  models_dir: "Models", profiles_dir: "Voice profiles", datasets_dir: "Datasets", generated_dir: "Generated audio",
  projects_dir: "Batch projects", exports_dir: "Exports", temp_dir: "Temporary files",
};
const DIR_RESOLVED: Record<keyof AppSettings["directories"], string> = {
  models_dir: "models", profiles_dir: "voice_profiles", datasets_dir: "datasets", generated_dir: "generated",
  projects_dir: "projects", exports_dir: "exports", temp_dir: "temporary",
};

export function SettingsPage() {
  const q = useSettings();
  const [tab, setTab] = useState<Tab>("general");
  if (q.isLoading) return <Spinner />;
  if (q.error || !q.data) return <ErrorNotice error={q.error} />;
  return (
    <>
      <PageHeader title="Settings" description="Everything is stored in plain files on this computer. Nothing is sent anywhere." />
      {q.data.problem && <div className="mb-4"><Notice tone="warn" title="Settings file problem">{q.data.problem}</Notice></div>}
      <div className="mb-5"><Tabs value={tab} onChange={setTab} items={[
        { id: "general", label: "General" }, { id: "generation", label: "Generation defaults" }, { id: "folders", label: "Folders" },
        { id: "runtime", label: "Runtime" }, { id: "pronunciation", label: "Pronunciation" }, { id: "maintenance", label: "Maintenance" }]} /></div>
      {tab === "pronunciation" ? <Pronunciation /> : tab === "maintenance" ? <Maintenance /> : <SettingsForm tab={tab} initial={q.data.settings} resolved={q.data.resolved_directories} />}
    </>
  );
}

function SettingsForm({ tab, initial, resolved }: { tab: Exclude<Tab, "pronunciation" | "maintenance">; initial: AppSettings; resolved: Record<string, string> }) {
  const qc = useQueryClient();
  const toast = useUi((s) => s.toast);
  const setTheme = useUi((s) => s.setTheme);
  const profiles = useProfiles();
  const [s, setS] = useState<AppSettings>(initial);
  useEffect(() => setS(initial), [initial]);
  const dirty = JSON.stringify(s) !== JSON.stringify(initial);
  const save = useMutation({
    mutationFn: () => api.put<{ settings: AppSettings; restart_required: boolean; message: string }>("/settings", s),
    onSuccess: (r) => {
      setTheme(r.settings.theme);
      void qc.invalidateQueries({ queryKey: keys.settings }); void qc.invalidateQueries({ queryKey: keys.hardware });
      toast({ kind: "success", title: r.restart_required ? "Saved: restart needed" : "Settings saved", body: r.restart_required ? r.message : undefined });
    },
    onError: (e) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); },
  });
  const gen = (patch: Partial<AppSettings["generation"]>) => setS({ ...s, generation: { ...s.generation, ...patch } });
  const rt = (patch: Partial<AppSettings["runtime"]>) => setS({ ...s, runtime: { ...s.runtime, ...patch } });
  const numField = (label: string, value: number, on: (n: number) => void, hint?: string, step = 1) => (
    <Field label={label} hint={hint}><TextInput type="number" step={step} value={value} onChange={(e) => on(Number(e.target.value))} /></Field>
  );

  return (
    <div className="max-w-2xl space-y-4">
      {tab === "general" && (
        <Card title="General"><div className="space-y-4">
          <Field label="Appearance" htmlFor="s-theme"><Select id="s-theme" value={s.theme} onChange={(e) => setS({ ...s, theme: e.target.value as AppSettings["theme"] })}><option value="system">Match system</option><option value="light">Light</option><option value="dark">Dark</option></Select></Field>
          <Field label="Default voice" htmlFor="s-prof"><Select id="s-prof" value={s.default_profile_id ?? ""} onChange={(e) => setS({ ...s, default_profile_id: e.target.value || null })}><option value="">None</option>{profiles.data?.items.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select></Field>
          <Field label="Default download format" htmlFor="s-fmt"><Select id="s-fmt" value={s.default_audio_format} onChange={(e) => setS({ ...s, default_audio_format: e.target.value as "wav" | "mp3" })}><option value="wav">WAV (lossless)</option><option value="mp3">MP3 (smaller)</option></Select></Field>
          {numField("Remotion frame rate", s.remotion_fps, (n) => setS({ ...s, remotion_fps: n }), "Used when exporting frame timings for Remotion. Common values: 24, 25, 30, 60.")}
          <p className="text-xs text-muted">The interface is English only for now. Khmer text is fully supported in everything you type and generate.</p>
        </div></Card>
      )}
      {tab === "generation" && (
        <Card title="Generation defaults" subtitle="Starting values for new generations. You can still change them per generation."><div className="space-y-4">
          <div className="grid grid-cols-2 gap-4">
            {numField("Guidance (CFG)", s.generation.cfg_value, (n) => gen({ cfg_value: n }), "Higher follows the text and reference more strictly.", 0.1)}
            {numField("Inference steps", s.generation.inference_timesteps, (n) => gen({ inference_timesteps: n }), "More steps can improve quality but are slower.")}
            {numField("Pause after sentence (ms)", s.generation.pause_sentence_ms, (n) => gen({ pause_sentence_ms: n }), undefined, 10)}
            {numField("Pause after clause (ms)", s.generation.pause_clause_ms, (n) => gen({ pause_clause_ms: n }), undefined, 10)}
            {numField("Pause after paragraph (ms)", s.generation.pause_paragraph_ms, (n) => gen({ pause_paragraph_ms: n }), undefined, 10)}
            {numField("Pause between scenes (ms)", s.generation.scene_pause_ms, (n) => gen({ scene_pause_ms: n }), undefined, 10)}
          </div>
          <Toggle label="Normalize text" checked={s.generation.normalize_text} onChange={(v) => gen({ normalize_text: v })} hint="Lets the model read numbers and symbols naturally." />
          <Toggle label="Clean up reference audio (denoise)" checked={s.generation.denoise_reference} onChange={(v) => gen({ denoise_reference: v })} hint="Needs the optional denoiser to be loaded (Runtime tab)." />
          <Toggle label="Retry failed sentences automatically" checked={s.generation.retry_badcase} onChange={(v) => gen({ retry_badcase: v })} />
          <Toggle label="Keep voice consistent across segments (experimental)" checked={s.generation.lock_voice} onChange={(v) => gen({ lock_voice: v })} hint="Without a reference voice, each sentence can sound like a different person. This reuses the first sentence as a guide. Not an official model feature." />
        </div></Card>
      )}
      {tab === "folders" && (
        <Card title="Folders" subtitle="Leave a field empty to use the default location inside the app's data folder."><div className="space-y-4">
          {(Object.keys(DIR_LABELS) as (keyof AppSettings["directories"])[]).map((k) => (
            <Field key={k} label={DIR_LABELS[k]} hint={`Now using: ${resolved[DIR_RESOLVED[k]] ?? "–"}`}>
              <TextInput value={s.directories[k] ?? ""} placeholder="Default" onChange={(e) => setS({ ...s, directories: { ...s.directories, [k]: e.target.value.trim() || null } })} />
            </Field>
          ))}
          <Notice tone="info">Use absolute paths. Changes apply after you restart the app, and existing files are not moved.</Notice>
        </div></Card>
      )}
      {tab === "runtime" && (
        <Card title="Runtime" subtitle="Applied the next time the model is loaded."><div className="space-y-4">
          <Field label="Device" htmlFor="s-dev" hint="“Auto” picks CUDA, then Apple GPU (MPS), then CPU. A device only counts as working after a real test generation on the Models page."><Select id="s-dev" value={s.runtime.device} onChange={(e) => rt({ device: e.target.value as AppSettings["runtime"]["device"] })}><option value="auto">Auto</option><option value="cuda">CUDA (NVIDIA)</option><option value="mps">MPS (Apple GPU)</option><option value="cpu">CPU</option></Select></Field>
          <Toggle label="Load the optional denoiser" checked={s.runtime.load_denoiser} onChange={(v) => rt({ load_denoiser: v })} hint="Uses extra memory and is only needed to clean reference audio." />
          <Toggle label="Speed up on NVIDIA GPUs (torch.compile)" checked={s.runtime.optimize_cuda} onChange={(v) => rt({ optimize_cuda: v })} hint="CUDA only. Ignored elsewhere." />
          <Toggle label="Allow training without CUDA (unsupported)" checked={s.runtime.allow_unverified_training} onChange={(v) => rt({ allow_unverified_training: v })} hint="Not covered by the official guide. May be extremely slow or fail." />
          {numField("Unload the model after idle minutes", s.runtime.idle_unload_minutes, (n) => rt({ idle_unload_minutes: n }), "0 keeps it loaded.")}
          {numField("Minimum free disk space (GB)", s.runtime.min_free_disk_gb, (n) => rt({ min_free_disk_gb: n }), "Generation and downloads stop below this.")}
        </div></Card>
      )}
      <div className="flex gap-2"><Button variant="primary" disabled={!dirty} busy={save.isPending} onClick={() => save.mutate()}>Save changes</Button>{dirty && <Button variant="ghost" onClick={() => setS(initial)}>Discard</Button>}</div>
    </div>
  );
}

function Pronunciation() {
  const qc = useQueryClient();
  const toast = useUi((s) => s.toast);
  const dict = useQuery({ queryKey: ["pronunciation"], queryFn: () => api.get<{ entries: PronunciationEntry[] }>("/pronunciation") });
  const [rows, setRows] = useState<PronunciationEntry[]>([]);
  useEffect(() => { if (dict.data) setRows(dict.data.entries); }, [dict.data]);
  const save = useMutation({
    mutationFn: () => api.put("/pronunciation", { entries: rows.filter((r) => r.written.trim() && r.spoken.trim()) }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["pronunciation"] }); toast({ kind: "success", title: "Pronunciation dictionary saved" }); },
    onError: (e) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); },
  });
  if (dict.isLoading) return <Spinner />;
  if (dict.error) return <ErrorNotice error={dict.error} />;
  const update = (i: number, patch: Partial<PronunciationEntry>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const dirty = JSON.stringify(rows) !== JSON.stringify(dict.data?.entries ?? []);
  return (
    <Card title="Pronunciation dictionary" subtitle="Replace how a word is written with how it should be said, before the text reaches the model. Example: “Next.js” → “Next J S”."
      action={<Button size="sm" onClick={() => setRows([...rows, { written: "", spoken: "", case_sensitive: false, whole_word: true, enabled: true }])}><Plus className="h-3.5 w-3.5" /> Add word</Button>}>
      <div className="space-y-3">
        {rows.length === 0 && <p className="text-sm text-muted">No entries yet.</p>}
        {rows.map((r, i) => (
          <div key={i} className="grid grid-cols-[1fr_1fr_auto] items-center gap-3 rounded-xl border border-line p-3">
            <TextInput aria-label="Written as" placeholder="Written as" value={r.written} onChange={(e) => update(i, { written: e.target.value })} />
            <TextInput aria-label="Spoken as" placeholder="Spoken as" value={r.spoken} onChange={(e) => update(i, { spoken: e.target.value })} className={/[ក-៿]/.test(r.spoken) ? "khmer" : ""} />
            <button aria-label="Remove entry" className="rounded p-1.5 text-muted hover:text-bad" onClick={() => setRows(rows.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></button>
            <div className="col-span-3 flex flex-wrap gap-x-6 gap-y-1 text-[13px]">
              <label className="flex items-center gap-2"><input type="checkbox" checked={r.enabled} onChange={(e) => update(i, { enabled: e.target.checked })} />Enabled</label>
              <label className="flex items-center gap-2"><input type="checkbox" checked={r.whole_word} onChange={(e) => update(i, { whole_word: e.target.checked })} />Whole word only</label>
              <label className="flex items-center gap-2"><input type="checkbox" checked={r.case_sensitive} onChange={(e) => update(i, { case_sensitive: e.target.checked })} />Match case</label>
            </div>
          </div>
        ))}
        <Button variant="primary" disabled={!dirty} busy={save.isPending} onClick={() => save.mutate()}>Save dictionary</Button>
      </div>
    </Card>
  );
}

function Maintenance() {
  const qc = useQueryClient();
  const toast = useUi((s) => s.toast);
  const [confirmReset, setConfirmReset] = useState(false);
  const fail = (e: unknown) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); };
  const cleanup = useMutation({ mutationFn: () => api.post<{ removed_files: number }>("/system/cleanup-temp"), onSuccess: (r) => toast({ kind: "success", title: `Removed ${r.removed_files} temporary file${r.removed_files === 1 ? "" : "s"}` }), onError: fail });
  const reset = useMutation({ mutationFn: () => api.post("/settings/reset?confirm=true"), onSuccess: () => { setConfirmReset(false); void qc.invalidateQueries({ queryKey: keys.settings }); toast({ kind: "success", title: "Settings reset", body: "Restart the app for folder changes to apply." }); }, onError: fail });
  return (
    <div className="max-w-2xl space-y-4">
      <Card title="Temporary files" subtitle="Intermediate audio created while generating. Safe to remove; your voices, history and exports are untouched.">
        <Button busy={cleanup.isPending} onClick={() => cleanup.mutate()}>Clean temporary files</Button>
      </Card>
      <Card title="Reset settings" subtitle="Restores every setting on this page to its default. Voice profiles, history, exports and the pronunciation dictionary are not deleted.">
        <Button variant="danger" onClick={() => setConfirmReset(true)}>Reset settings…</Button>
      </Card>
      <ConfirmDialog open={confirmReset} title="Reset all settings?" confirmLabel="Reset settings" busy={reset.isPending} onCancel={() => setConfirmReset(false)} onConfirm={() => reset.mutate()} body="Folders, defaults and runtime options will return to their defaults. Your data stays where it is." />
    </div>
  );
}
