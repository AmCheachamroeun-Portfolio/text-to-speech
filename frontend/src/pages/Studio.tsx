import { useMutation, useQuery } from "@tanstack/react-query";
import { AudioLines } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api, errorMessage } from "@/api/client";
import { useProfiles } from "@/api/queries";
import type { GenerationMeta, GenerationParams, JobSummary } from "@/api/types";
import { GenerationResult } from "@/components/GenerationResult";
import { ModelGate } from "@/components/ModelGate";
import { defaultParams, ParamsPanel } from "@/components/ParamsPanel";
import { Button, Card, ErrorNotice, Field, PageHeader, TextArea, TextInput } from "@/components/ui";
import { formatDuration, hasKhmer } from "@/lib/format";
import { useJobs } from "@/store/jobs";
import { useUi } from "@/store/ui";

const DRAFT_KEY = "vcs-studio-draft";
const SAMPLES = [
  { label: "Khmer", text: "សួស្តី! ស្វាគមន៍មកកាន់ការបង្ហាញនេះ។ ថ្ងៃនេះយើងនឹងរៀនអំពីការបង្កើតកម្មវិធីតាមរយៈ React និង TypeScript។" },
  { label: "English", text: "Welcome to this walkthrough. Today we will build a small app with React and TypeScript, step by step." },
  { label: "Mixed", text: "ថ្ងៃនេះយើងប្រើ Next.js និង TypeScript ដើម្បីបង្កើត API មួយ។ It is simple, and it works well." },
];

function loadDraft(): string {
  try { return localStorage.getItem(DRAFT_KEY) ?? ""; } catch { return ""; }
}

export function StudioPage() {
  const [text, setText] = useState(loadDraft);
  const [title, setTitle] = useState("");
  const [params, setParams] = useState<GenerationParams>(() => defaultParams());
  const [generationId, setGenerationId] = useState<string | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const profiles = useProfiles();
  const toast = useUi((s) => s.toast);
  const job = useJobs((s) => s.jobs.find((j) => j.id === jobId));

  useEffect(() => {
    const t = setTimeout(() => { try { localStorage.setItem(DRAFT_KEY, text); } catch { /* storage unavailable */ } }, 400);
    return () => clearTimeout(t);
  }, [text]);

  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api.get<{ settings: { generation: Partial<GenerationParams>; default_profile_id: string | null } }>("/settings") });
  useEffect(() => {
    const s = settings.data?.settings;
    if (!s) return;
    setParams((p) => ({ ...p, ...(s.generation as Partial<GenerationParams>), profile_id: p.profile_id ?? s.default_profile_id }));
    // Apply stored defaults only once, when they first arrive.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settings.isSuccess]);

  const checkpoints = useQuery({ queryKey: ["checkpoints"], queryFn: () => api.get<{ items: { name: string }[] }>("/training/checkpoints") });

  const [estimate, setEstimate] = useState<number | null>(null);
  const [segCount, setSegCount] = useState(0);
  useEffect(() => {
    if (!text.trim()) { setEstimate(null); setSegCount(0); return; }
    const t = setTimeout(() => {
      api.post<{ estimated_seconds: number }>("/tts/estimate", { text }).then((r) => setEstimate(r.estimated_seconds)).catch(() => setEstimate(null));
      api.post<{ count: number }>("/tts/segments", { text }).then((r) => setSegCount(r.count)).catch(() => setSegCount(0));
    }, 500);
    return () => clearTimeout(t);
  }, [text]);

  const generate = useMutation({
    mutationFn: () => api.post<{ generation: GenerationMeta; job: JobSummary }>("/tts", { text, title: title.trim(), params }),
    onSuccess: (r) => { setGenerationId(r.generation.id); setJobId(r.job.id); },
    onError: (e) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); },
  });

  const running = !!job && ["queued", "preparing", "loading_model", "generating", "processing_audio"].includes(job.status);
  const khmer = useMemo(() => hasKhmer(text), [text]);
  const needsProfile = (params.mode === "clone" || params.mode === "clone_hifi") && !params.profile_id;
  const chars = [...text].length;

  return (
    <>
      <PageHeader title="Text to Speech" description="Type or paste Khmer, English or a mix. Your text is shown exactly as you wrote it; only the audio is adjusted." />
      <div className="mb-5"><ModelGate /></div>
      <div className="grid grid-cols-5 gap-6">
        <div className="col-span-3 space-y-4">
          <Card>
            <div className="space-y-4">
              <Field label="Title (optional)" htmlFor="s-title"><TextInput id="s-title" value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} placeholder="Untitled narration" /></Field>
              <Field label="Script" htmlFor="s-text">
                <TextArea id="s-text" rows={12} value={text} onChange={(e) => setText(e.target.value)} className={khmer ? "khmer text-[16px]" : "text-[15px]"} placeholder="Type or paste your script…" spellCheck={false} />
              </Field>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
                  <span>{chars.toLocaleString()} characters</span>
                  {segCount > 0 && <span>{segCount} segment{segCount > 1 ? "s" : ""}</span>}
                  {estimate != null && <span title="A rough guess until you have generated some audio on this computer.">about {formatDuration(estimate)} of audio (estimate)</span>}
                </div>
                <div className="flex items-center gap-2">
                  {SAMPLES.map((s) => <Button key={s.label} size="sm" variant="ghost" onClick={() => setText(s.text)}>{s.label} sample</Button>)}
                </div>
              </div>
              <div className="flex items-center gap-3">
                <Button variant="primary" busy={generate.isPending || running} disabled={!text.trim() || needsProfile} onClick={() => generate.mutate()}>
                  <AudioLines className="h-4 w-4" /> {running ? "Generating…" : "Generate speech"}
                </Button>
                {needsProfile && <span className="text-xs text-muted">Choose a voice profile first.</span>}
                {running && job && <span className="text-xs text-muted">{job.stage_label}</span>}
              </div>
              <ErrorNotice error={generate.error} />
            </div>
          </Card>
          {generationId && <GenerationResult id={generationId} onRegenerated={(id) => setGenerationId(id)} />}
        </div>
        <div className="col-span-2">
          <Card title="Voice and style">
            <ParamsPanel params={params} onChange={setParams} profiles={profiles.data?.items ?? []} checkpoints={(checkpoints.data?.items ?? []).map((c) => c.name)} />
          </Card>
        </div>
      </div>
    </>
  );
}
