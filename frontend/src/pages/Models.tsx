import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, ExternalLink, XCircle } from "lucide-react";
import { useState } from "react";
import { api, errorMessage } from "@/api/client";
import { keys, useEngines, useHardware, useModels } from "@/api/queries";
import type { HealthCheck, JobSummary } from "@/api/types";
import { Badge, Button, Card, ConfirmDialog, ErrorNotice, Notice, PageHeader, Progress, Spinner, Stat } from "@/components/ui";
import { formatBytes, relativeTime } from "@/lib/format";
import { isActive, useJobs } from "@/store/jobs";
import { useUi } from "@/store/ui";

export function ModelsPage() {
  const models = useModels();
  const hardware = useHardware();
  const qc = useQueryClient();
  const toast = useUi((s) => s.toast);
  const jobs = useJobs((s) => s.jobs);
  const lite = useEngines().data?.mode === "lite";
  const [confirmDelete, setConfirmDelete] = useState(false);
  const fail = (e: unknown) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); };
  const refresh = () => { void qc.invalidateQueries({ queryKey: keys.models }); void qc.invalidateQueries({ queryKey: keys.hardware }); };

  const resources = useQuery({ queryKey: ["resources"], queryFn: () => api.get<{ cpu_percent: number; ram_used_bytes: number; ram_total_bytes: number; process_rss_bytes: number; gpu: { available: boolean; reason?: string; used_bytes?: number; total_bytes?: number } }>("/resources"), refetchInterval: 3000 });
  const health = useQuery({ queryKey: ["models-health"], enabled: false, queryFn: () => api.get<{ healthy: boolean; checks: HealthCheck[]; checked_at: string }>("/models/health") });

  const download = useMutation({ mutationFn: () => api.post<JobSummary>("/models/download"), onSuccess: refresh, onError: fail });
  const load = useMutation({ mutationFn: () => api.post("/models/load"), onSuccess: () => setTimeout(refresh, 800), onError: fail });
  const unload = useMutation({ mutationFn: () => api.post("/models/unload"), onSuccess: refresh, onError: fail });
  const test = useMutation({ mutationFn: () => api.post<JobSummary>("/models/test"), onSuccess: refresh, onError: fail });
  const del = useMutation({ mutationFn: () => api.del("/models/installation"), onSuccess: () => { setConfirmDelete(false); refresh(); toast({ kind: "success", title: "Model files deleted" }); }, onError: fail });

  if (models.isLoading || hardware.isLoading) return <Spinner />;
  if (models.error || !models.data) return <ErrorNotice error={models.error} />;
  const m = models.data;
  const hw = hardware.data;
  const dlJob = jobs.find((j) => j.kind === "model_download" && isActive(j));
  const testJob = jobs.find((j) => j.kind === "model_test" && isActive(j));
  const lastDl = jobs.find((j) => j.kind === "model_download" && !isActive(j));
  const loading = m.runtime.state === "loading";
  const ramGb = hw ? hw.memory.total_bytes / 1024 ** 3 : 0;

  return (
    <>
      <PageHeader title="Models" description="Download VoxCPM2, check that it runs on this computer, and see exactly what hardware is used." />
      {lite && <div className="mb-5"><Notice tone="info" title="Lite mode">VoxCPM2 is turned off, so nothing is downloaded or loaded here. Model files already on this computer are untouched. Start with <code className="rounded bg-surface px-1">./start.sh --full</code> to use them.</Notice></div>}
      <div className="grid grid-cols-5 gap-6">
        <div className="col-span-3 space-y-4">
          <Card title={m.available.name} subtitle={`${m.available.parameters} parameters · ${m.available.license} license · outputs ${m.available.sample_rate_out / 1000} kHz audio`}
            action={<a className="inline-flex items-center gap-1 text-[13px] font-medium text-accent hover:underline" href={m.available.license_url} target="_blank" rel="noreferrer noopener">Model card <ExternalLink className="h-3 w-3" /></a>}>
            <div className="space-y-4">
              <div className="flex flex-wrap gap-1.5">
                <Badge tone={m.installed.installed ? "ok" : "warn"}>{m.installed.installed ? "Downloaded" : "Not downloaded"}</Badge>
                <Badge tone={m.runtime.loaded ? "ok" : "neutral"}>{loading ? "Loading…" : m.runtime.loaded ? `Loaded on ${m.runtime.device}` : "Not loaded"}</Badge>
                <Badge tone={m.verification ? "ok" : "neutral"}>{m.verification ? "Tested" : "Not tested"}</Badge>
              </div>
              {m.installed.installed && <div className="grid grid-cols-3 gap-4"><Stat label="Size on disk" value={formatBytes(m.installed.size_bytes)} /><Stat label="Revision" value={m.installed.revision ? m.installed.revision.slice(0, 8) : "–"} /><Stat label="Downloaded" value={m.installed.downloaded_at ? relativeTime(m.installed.downloaded_at) : "–"} /></div>}
              <Notice tone="info" title="Usage terms">{m.available.usage_restrictions}</Notice>
              {dlJob ? (
                <div className="space-y-2"><Progress value={dlJob.determinate ? dlJob.progress : null} label="Download progress" /><p className="text-[13px] text-muted">{dlJob.stage_label}. You can leave this page; a cancelled download resumes where it stopped.</p>
                  <Button onClick={() => void api.post(`/jobs/${dlJob.id}/cancel`).then(refresh)}>Cancel download</Button></div>
              ) : (
                <div className="flex flex-wrap gap-2">
                  {!lite && (!m.installed.installed || (lastDl && lastDl.status !== "completed")) ? <Button variant="primary" busy={download.isPending} onClick={() => download.mutate()}>{lastDl && lastDl.status !== "completed" ? "Resume download" : "Download model"}</Button> : null}
                  {!lite && m.installed.installed && !m.runtime.loaded && <Button busy={load.isPending || loading} onClick={() => load.mutate()}>Load into memory</Button>}
                  {m.runtime.loaded && <Button busy={unload.isPending} onClick={() => unload.mutate()}>Unload</Button>}
                  {!lite && m.installed.installed && <Button variant="primary" busy={test.isPending || !!testJob} onClick={() => test.mutate()}>{m.verification ? "Test again" : "Run a test generation"}</Button>}
                  {m.installed.installed && <Button variant="danger" onClick={() => setConfirmDelete(true)}>Delete files</Button>}
                </div>
              )}
              {lastDl?.status === "failed" && <Notice tone="bad" title={lastDl.error ?? "Download failed"}>{lastDl.error_hint}</Notice>}
              {m.runtime.error && <Notice tone="bad" title={m.runtime.error.message}>{m.runtime.error.hint}</Notice>}
              {m.verification && (
                <Notice tone="ok" title={`Verified by a real test on ${m.verification.device}`}>
                  Generated {m.verification.audio_seconds.toFixed(1)} s of audio in {m.verification.generation_seconds.toFixed(1)} s ({m.verification.realtime_factor.toFixed(2)}× real time, {m.verification.dtype}) {relativeTime(m.verification.verified_at)}.
                </Notice>
              )}
            </div>
          </Card>

          <Card title="Health check" subtitle="Looks at the runtime, tools, model files and disk space." action={<Button size="sm" busy={health.isFetching} onClick={() => void health.refetch()}>Run check</Button>}>
            {health.data ? (
              <ul className="space-y-2">{health.data.checks.map((c) => (
                <li key={c.name} className="flex items-start gap-2 text-[13px]">{c.ok ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-ok" /> : <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-bad" />}<span><strong>{c.name}</strong> <span className="text-muted">— {c.detail}</span></span></li>
              ))}</ul>
            ) : <p className="text-[13px] text-muted">Press “Run check” to inspect the installation.</p>}
          </Card>
        </div>

        <div className="col-span-2 space-y-4">
          <Card title="This computer">
            {hw && (
              <div className="space-y-4">
                <div className="grid grid-cols-2 gap-4">
                  <Stat label="Chip" value={hw.cpu.apple_silicon ? "Apple Silicon" : hw.cpu.architecture} sub={hw.cpu.model} />
                  <Stat label="Memory" value={`${ramGb.toFixed(0)} GB`} sub={`model needs roughly ${hw.estimated_model_memory_gb[hw.acceleration.recommended_device]} GB (estimate)`} />
                  <Stat label="Disk free" value={formatBytes(hw.disk.free_bytes)} />
                  <Stat label="Python" value={hw.os.python} />
                </div>
                <div className="space-y-1.5 text-[13px]">
                  <Row label="CUDA (NVIDIA)" value={hw.acceleration.cuda.available ? `Available · ${hw.acceleration.cuda.devices[0]?.name ?? ""}` : "Not available"} ok={hw.acceleration.cuda.available} />
                  <Row label="MPS (Apple GPU)" value={hw.acceleration.mps.available ? "Available" : hw.acceleration.mps.built ? "Built but unavailable" : "Not available"} ok={hw.acceleration.mps.available} />
                  <Row label="PyTorch" value={hw.runtime.torch.installed ? hw.runtime.torch.version ?? "installed" : "Not installed"} ok={hw.runtime.torch.installed} />
                  <Row label="voxcpm package" value={hw.runtime.voxcpm_version ?? "Not installed"} ok={!!hw.runtime.voxcpm_version} />
                  <Row label="FFmpeg" value={hw.runtime.tools.ffmpeg ?? "Missing"} ok={!!hw.runtime.tools.ffmpeg} />
                </div>
                <Notice tone={hw.acceleration.verified ? "ok" : "info"} title={`Recommended device: ${hw.acceleration.recommended_device.toUpperCase()}`}>{hw.acceleration.note}</Notice>
                {hw.warnings.map((w) => <Notice key={w} tone="warn">{w}</Notice>)}
              </div>
            )}
          </Card>
          <Card title="Live usage">
            {resources.data ? (
              <div className="grid grid-cols-2 gap-4">
                <Stat label="CPU" value={`${resources.data.cpu_percent.toFixed(0)}%`} />
                <Stat label="Memory" value={formatBytes(resources.data.ram_used_bytes)} sub={`of ${formatBytes(resources.data.ram_total_bytes)}`} />
                <Stat label="This app" value={formatBytes(resources.data.process_rss_bytes)} />
                <Stat label="GPU memory" value={resources.data.gpu.available && resources.data.gpu.used_bytes != null ? formatBytes(resources.data.gpu.used_bytes) : "n/a"} sub={resources.data.gpu.available ? undefined : resources.data.gpu.reason} />
              </div>
            ) : <Spinner />}
          </Card>
        </div>
      </div>
      <ConfirmDialog open={confirmDelete} title="Delete the downloaded model?" confirmLabel="Delete model files" busy={del.isPending} onCancel={() => setConfirmDelete(false)} onConfirm={() => del.mutate()}
        body={<>The model files ({formatBytes(m.installed.size_bytes)}) will be removed from this computer. You can download them again later. Your voices and generated audio are not affected.</>} />
    </>
  );
}

function Row({ label, value, ok }: { label: string; value: string; ok: boolean }) {
  return <div className="flex items-center justify-between gap-3"><span className="text-muted">{label}</span><span className={ok ? "text-ink" : "text-faint"}>{value}</span></div>;
}
