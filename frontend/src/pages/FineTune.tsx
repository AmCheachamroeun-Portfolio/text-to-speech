import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { api, errorMessage, url } from "@/api/client";
import { keys, useHardware } from "@/api/queries";
import type { Dataset, DatasetListItem, DatasetValidation, TrainingConfig, TrainingRun } from "@/api/types";
import { Badge, Button, Card, ConfirmDialog, EmptyState, ErrorNotice, Field, Notice, PageHeader, Progress, Select, Spinner, Tabs, TextArea, TextInput } from "@/components/ui";
import { Recorder } from "@/components/Recorder";
import { formatDuration, hasKhmer, relativeTime } from "@/lib/format";
import { useUi } from "@/store/ui";

type Tab = "info" | "datasets" | "train";

export function FineTunePage() {
  const hw = useHardware();
  const [tab, setTab] = useState<Tab>("info");
  const cap = hw.data?.training;
  return (
    <>
      <PageHeader title="Fine-tuning" description="Optional. LoRA fine-tuning adapts VoxCPM2 to one voice using the official training script. Most people do not need it: cloning from a reference already works without training." />
      <div className="mb-5"><Tabs value={tab} onChange={setTab} items={[{ id: "info", label: "Overview" }, { id: "datasets", label: "Datasets" }, { id: "train", label: "Training" }]} /></div>
      {tab === "info" && <Overview supported={cap?.supported} />}
      {tab === "datasets" && <Datasets />}
      {tab === "train" && <Training />}
    </>
  );
}

function Overview({ supported }: { supported?: boolean }) {
  const hw = useHardware();
  const cap = hw.data?.training;
  return (
    <div className="grid grid-cols-2 gap-6">
      <Card title="Cloning vs. fine-tuning">
        <dl className="space-y-3 text-[13px]">
          <div><dt className="font-medium">Cloning from a reference</dt><dd className="text-muted">Needs 5–30 seconds. Works immediately on any supported computer. Copies the sound of the voice.</dd></div>
          <div><dt className="font-medium">LoRA fine-tuning</dt><dd className="text-muted">Needs a prepared dataset (the official guide suggests minutes to hours of clean, transcribed speech) and a CUDA GPU. Can capture a speaker or style more deeply; takes hours.</dd></div>
          <div><dt className="font-medium">Training from scratch</dt><dd className="text-muted">Not offered. It needs enormous data and compute.</dd></div>
        </dl>
      </Card>
      <Card title="This computer">
        {!cap ? <Spinner /> : (
          <div className="space-y-3">
            <Badge tone={supported ? "ok" : "warn"}>{supported ? "Training available" : "Training unavailable"}</Badge>
            {cap.reasons.map((r) => <Notice key={r} tone="warn">{r}</Notice>)}
            <p className="text-[13px] text-muted">{cap.official_vram_note}. {cap.note}</p>
            {!supported && <p className="text-[13px] text-muted">You can still prepare and validate datasets here, then train on a CUDA machine.</p>}
          </div>
        )}
      </Card>
    </div>
  );
}

function Datasets() {
  const qc = useQueryClient();
  const toast = useUi((s) => s.toast);
  const list = useQuery({ queryKey: keys.datasets, queryFn: () => api.get<{ items: DatasetListItem[] }>("/datasets") });
  const [openId, setOpenId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [consent, setConsent] = useState(false);
  const fail = (e: unknown) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); };
  const create = useMutation({ mutationFn: () => api.post<Dataset>("/datasets", { name: name.trim(), consent_confirmed: consent }), onSuccess: (d) => { setName(""); setConsent(false); setOpenId(d.id); void qc.invalidateQueries({ queryKey: keys.datasets }); }, onError: fail });
  return (
    <div className="grid grid-cols-3 gap-6">
      <div className="col-span-1 space-y-4">
        <Card title="New dataset">
          <div className="space-y-3">
            <Field label="Name" htmlFor="d-name"><TextInput id="d-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} /></Field>
            <label className="flex items-start gap-2 text-[13px]"><input type="checkbox" className="mt-0.5 accent-[rgb(var(--accent))]" checked={consent} onChange={(e) => setConsent(e.target.checked)} />Every recording is my own voice or used with the speaker's permission.</label>
            <Button variant="primary" disabled={!name.trim() || !consent} busy={create.isPending} onClick={() => create.mutate()}>Create dataset</Button>
          </div>
        </Card>
        {list.isLoading ? <Spinner /> : (
          <ul className="space-y-2">{list.data?.items.map((d) => (
            <li key={d.id}><button onClick={() => setOpenId(d.id)} className={`w-full rounded-2xl border p-3 text-left shadow-card ${openId === d.id ? "border-accent bg-surface" : "border-line bg-surface hover:bg-raised"}`}>
              <p className="truncate text-[13.5px] font-medium">{d.name}</p><p className="text-xs text-muted">{d.samples} clips · {(d.total_seconds / 60).toFixed(1)} min{d.issues ? ` · ${d.issues} with issues` : ""}</p></button></li>
          ))}</ul>
        )}
      </div>
      <div className="col-span-2">{openId ? <DatasetEditor key={openId} id={openId} onDeleted={() => { setOpenId(null); void qc.invalidateQueries({ queryKey: keys.datasets }); }} /> : <EmptyState title="Choose or create a dataset">A dataset is a set of short clips of one voice, each with its exact transcript.</EmptyState>}</div>
    </div>
  );
}

function DatasetEditor({ id, onDeleted }: { id: string; onDeleted: () => void }) {
  const qc = useQueryClient();
  const toast = useUi((s) => s.toast);
  const picker = useRef<HTMLInputElement>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [report, setReport] = useState<DatasetValidation | null>(null);
  const ds = useQuery({ queryKey: ["dataset", id], queryFn: () => api.get<Dataset>(`/datasets/${id}`) });
  const refresh = () => { void qc.invalidateQueries({ queryKey: ["dataset", id] }); void qc.invalidateQueries({ queryKey: keys.datasets }); setReport(null); };
  const fail = (e: unknown) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); };
  const add = useMutation({ mutationFn: (f: File) => { const form = new FormData(); form.append("file", f); return api.upload(`/datasets/${id}/samples`, form); }, onSuccess: refresh, onError: fail });
  const validate = useMutation({ mutationFn: () => api.post<DatasetValidation>(`/datasets/${id}/validate`), onSuccess: (r) => { setReport(r); void qc.invalidateQueries({ queryKey: ["dataset", id] }); }, onError: fail });
  const del = useMutation({ mutationFn: () => api.del(`/datasets/${id}`), onSuccess: onDeleted, onError: fail });
  if (ds.isLoading) return <Spinner />;
  if (ds.error || !ds.data) return <ErrorNotice error={ds.error} />;
  const d = ds.data;
  const total = d.samples.reduce((a, s) => a + s.duration_s, 0);
  return (
    <div className="space-y-4">
      <Card title={d.name} subtitle={`${d.samples.length} clips · ${(total / 60).toFixed(1)} min total`}
        action={<div className="flex gap-2">
          <input ref={picker} type="file" multiple accept="audio/*,.m4a,.wav,.mp3,.flac,.ogg,.opus,.webm,.aac" className="hidden" onChange={(e) => { Array.from(e.target.files ?? []).forEach((f) => add.mutate(f)); e.target.value = ""; }} />
          <Button size="sm" busy={add.isPending} onClick={() => picker.current?.click()}><Upload className="h-3.5 w-3.5" /> Add clips</Button>
          <Button size="sm" variant="primary" busy={validate.isPending} onClick={() => validate.mutate()}>Validate</Button>
          <Button size="sm" variant="danger" onClick={() => setConfirmDelete(true)}><Trash2 className="h-3.5 w-3.5" /></Button></div>}>
        <div className="space-y-3">
          <Recorder onRecorded={(f) => add.mutate(f)} />
          {report && (
            <div className="space-y-2">
              <Notice tone={report.valid ? "ok" : "bad"} title={report.valid ? `Ready for training: ${report.usable_samples} usable clips` : "Not ready for training yet"} />
              {report.errors.map((e) => <Notice key={e} tone="bad">{e}</Notice>)}
              {report.warnings.map((w) => <Notice key={w} tone="warn">{w}</Notice>)}
            </div>
          )}
          {d.samples.length === 0 ? <p className="text-sm text-muted">No clips yet. Add recordings of 3–15 seconds each and type exactly what is said in every one.</p> :
            <ul className="space-y-3">{d.samples.map((s) => <SampleRow key={s.id} datasetId={id} sample={s} onChanged={refresh} />)}</ul>}
        </div>
      </Card>
      <ConfirmDialog open={confirmDelete} title="Delete this dataset?" confirmLabel="Delete dataset" busy={del.isPending} onCancel={() => setConfirmDelete(false)} onConfirm={() => del.mutate()} body="All clips in this dataset will be permanently deleted from this computer. Trained checkpoints are not affected." />
    </div>
  );
}

function SampleRow({ datasetId, sample, onChanged }: { datasetId: string; sample: Dataset["samples"][number]; onChanged: () => void }) {
  const toast = useUi((s) => s.toast);
  const [text, setText] = useState(sample.transcript);
  const fail = (e: unknown) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); };
  const save = useMutation({ mutationFn: () => api.patch(`/datasets/${datasetId}/samples/${sample.id}`, { transcript: text }), onSuccess: onChanged, onError: fail });
  const del = useMutation({ mutationFn: () => api.del(`/datasets/${datasetId}/samples/${sample.id}`), onSuccess: onChanged, onError: fail });
  return (
    <li className="space-y-2 rounded-xl border border-line p-3">
      <div className="flex items-center justify-between gap-3">
        <audio controls preload="none" src={url(`/datasets/${datasetId}/samples/${sample.id}/audio`)} className="h-9 w-72" />
        <div className="flex items-center gap-2"><span className="text-xs tabular-nums text-muted">{formatDuration(sample.duration_s)}</span>{!sample.transcript.trim() && <Badge tone="bad">no transcript</Badge>}
          <button aria-label="Delete clip" className="rounded p-1 text-muted hover:text-bad" onClick={() => del.mutate()}><Trash2 className="h-4 w-4" /></button></div>
      </div>
      <TextArea aria-label="Transcript" rows={2} value={text} onChange={(e) => setText(e.target.value)} className={hasKhmer(text) ? "khmer" : ""} />
      {sample.issues.map((i) => <p key={i} className="text-xs text-warn">{i}</p>)}
      <Button size="sm" disabled={text === sample.transcript} busy={save.isPending} onClick={() => save.mutate()}>Save transcript</Button>
    </li>
  );
}

const DEFAULT_CFG: Omit<TrainingConfig, "dataset_id"> = { name: "my-voice", method: "lora", learning_rate: 1e-4, num_iters: 1000, batch_size: 2, grad_accum_steps: 8, warmup_steps: 100, save_interval: 500, log_interval: 10, lora_rank: 32, lora_alpha: 32, lora_dropout: 0, val_fraction: 0, resume_from: null };

function Training() {
  const hw = useHardware();
  const qc = useQueryClient();
  const toast = useUi((s) => s.toast);
  const datasets = useQuery({ queryKey: keys.datasets, queryFn: () => api.get<{ items: DatasetListItem[] }>("/datasets") });
  const runs = useQuery({ queryKey: keys.training, queryFn: () => api.get<{ items: TrainingRun[]; running: boolean }>("/training/runs"), refetchInterval: (q) => (q.state.data?.running ? 3000 : 15000) });
  const [cfg, setCfg] = useState<Omit<TrainingConfig, "dataset_id">>(DEFAULT_CFG);
  const [datasetId, setDatasetId] = useState("");
  const [logsFor, setLogsFor] = useState<string | null>(null);
  const cap = hw.data?.training;
  const fail = (e: unknown) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); };
  const refresh = () => void qc.invalidateQueries({ queryKey: keys.training });
  const start = useMutation({ mutationFn: () => api.post("/training/runs", { config: { ...cfg, dataset_id: datasetId }, unload_inference_model: true }), onSuccess: refresh, onError: fail });
  const stop = useMutation({ mutationFn: () => api.post("/training/stop"), onSuccess: refresh, onError: fail });
  const set = <K extends keyof typeof cfg>(k: K, v: (typeof cfg)[K]) => setCfg({ ...cfg, [k]: v });
  const num = (k: keyof typeof cfg, step = 1) => <TextInput type="number" step={step} value={cfg[k] as number} onChange={(e) => set(k, Number(e.target.value) as never)} />;

  return (
    <div className="grid grid-cols-5 gap-6">
      <div className="col-span-2 space-y-4">
        <Card title="Start a LoRA run">
          {cap && !cap.supported ? (
            <div className="space-y-2"><Notice tone="warn" title="Training is not available on this computer">{cap.reasons.join(" ")}</Notice></div>
          ) : (
            <div className="space-y-3">
              {cap?.experimental && <Notice tone="warn" title="Experimental">Training without CUDA is not covered by the official guide and may be very slow or fail.</Notice>}
              <Field label="Dataset" htmlFor="t-ds"><Select id="t-ds" value={datasetId} onChange={(e) => setDatasetId(e.target.value)}><option value="">Choose…</option>{datasets.data?.items.map((d) => <option key={d.id} value={d.id}>{d.name} ({(d.total_seconds / 60).toFixed(1)} min)</option>)}</Select></Field>
              <Field label="Run name"><TextInput value={cfg.name} onChange={(e) => set("name", e.target.value)} maxLength={60} /></Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Steps">{num("num_iters", 100)}</Field><Field label="Learning rate">{num("learning_rate", 0.00001)}</Field>
                <Field label="Batch size">{num("batch_size")}</Field><Field label="Grad. accumulation">{num("grad_accum_steps")}</Field>
                <Field label="LoRA rank">{num("lora_rank", 4)}</Field><Field label="Save every (steps)">{num("save_interval", 50)}</Field>
              </div>
              <Button variant="primary" disabled={!datasetId || runs.data?.running} busy={start.isPending} onClick={() => start.mutate()}>Start training</Button>
              <p className="text-xs text-muted">The speech model is unloaded while training so the GPU is free. Generation is unavailable until training stops.</p>
            </div>
          )}
        </Card>
      </div>
      <div className="col-span-3">
        <Card title="Runs" action={runs.data?.running ? <Button size="sm" variant="danger" busy={stop.isPending} onClick={() => stop.mutate()}>Stop</Button> : undefined}>
          {runs.isLoading ? <Spinner /> : !runs.data || runs.data.items.length === 0 ? <p className="text-sm text-muted">No training runs yet.</p> : (
            <ul className="space-y-4">{runs.data.items.map((r) => (
              <li key={r.id} className="space-y-2 rounded-xl border border-line p-3">
                <div className="flex items-center justify-between"><p className="text-[14px] font-medium">{r.name}</p><Badge tone={r.status === "completed" ? "ok" : r.status === "running" ? "accent" : r.status === "failed" ? "bad" : "warn"}>{r.status}</Badge></div>
                {r.status === "running" && r.total_steps ? <Progress value={(r.step ?? 0) / r.total_steps} label="Training progress" /> : null}
                <p className="text-xs text-muted">{r.step != null && r.total_steps ? `Step ${r.step} of ${r.total_steps}` : ""}{r.loss != null ? ` · loss ${r.loss.toFixed(3)}` : ""} · started {relativeTime(r.started_at ?? r.created_at)} · {r.checkpoints.length} checkpoint{r.checkpoints.length === 1 ? "" : "s"}</p>
                {r.error && <p className="text-xs text-bad">{r.error}</p>}
                <Button size="sm" variant="ghost" onClick={() => setLogsFor(logsFor === r.id ? null : r.id)}>{logsFor === r.id ? "Hide log" : "Show log"}</Button>
                {logsFor === r.id && <Logs id={r.id} />}
              </li>
            ))}</ul>
          )}
        </Card>
      </div>
    </div>
  );
}

function Logs({ id }: { id: string }) {
  const logs = useQuery({ queryKey: ["train-logs", id], queryFn: () => api.get<{ lines: string[] }>(`/training/runs/${id}/logs?tail=200`), refetchInterval: 4000 });
  return <pre className="max-h-56 overflow-auto rounded-lg bg-raised p-3 font-mono text-[11px] leading-relaxed text-muted scroll-thin">{logs.data?.lines.join("\n") || "No output yet."}</pre>;
}
