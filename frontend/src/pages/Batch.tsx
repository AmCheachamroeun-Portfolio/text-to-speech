import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, FolderKanban, Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, errorMessage, url } from "@/api/client";
import { keys, useEdgeVoices, useProfiles } from "@/api/queries";
import type { JobSummary, Project, ProjectListItem, SubtitleCue, Timeline } from "@/api/types";
import { AccuracyBadge, CueTable } from "@/components/GenerationResult";
import { EngineGate } from "@/components/EngineGate";
import { EngineSelector } from "@/components/EngineSelector";
import { ExportForTvsButton } from "@/components/ConvertToNarration";
import { ProjectVoice, type VoicePatch } from "@/components/ProjectVoice";
import { DifferentVoiceNotice, OnlineNote, projectVoiceLine } from "@/components/VoiceNotes";
import { Waveform } from "@/components/Waveform";
import { NarrationWorkspace } from "./NarrationWorkspace";
import { Badge, Button, Card, ConfirmDialog, EmptyState, ErrorNotice, Field, Notice, PageHeader, Select, Spinner, Tabs, TextArea, TextInput } from "@/components/ui";
import { defaultEdgeVoice, EDGE, edgeVoiceLabel, languageOf, VOXCPM } from "@/lib/engines";
import { formatDuration, hasKhmer, relativeTime } from "@/lib/format";
import { useActiveEngine, useEnginePrefs } from "@/store/engine";
import { useJobs } from "@/store/jobs";
import { useUi } from "@/store/ui";

export function BatchPage() {
  const { projectId } = useParams();
  return projectId ? <ProjectSwitch projectId={projectId} /> : <ProjectList />;
}

/** Classic scene projects and phrase-level narration projects share the list but have different workspaces. */
function ProjectSwitch({ projectId }: { projectId: string }) {
  const q = useQuery({ queryKey: ["project", projectId], queryFn: () => api.get<Project>(`/projects/${projectId}`) });
  if (q.isLoading) return <Spinner />;
  if (q.error || !q.data) return <ErrorNotice error={q.error} />;
  return q.data.kind === "narration" ? <NarrationWorkspace projectId={projectId} /> : <ProjectWorkspace projectId={projectId} />;
}

// ---------------------------------------------------------------------------------------------- list
function ProjectList() {
  const navigate = useNavigate();
  const toast = useUi((s) => s.toast);
  const qc = useQueryClient();
  const list = useQuery({ queryKey: keys.projects, queryFn: () => api.get<{ items: ProjectListItem[]; problems: unknown[] }>("/projects") });
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [script, setScript] = useState("");
  const [split, setSplit] = useState<"paragraphs" | "lines" | "headings" | "none">("headings");
  const [kind, setKind] = useState<"scenes" | "narration">("narration");
  const [language, setLanguage] = useState<"km" | "en" | "mixed">("mixed");
  const [preview, setPreview] = useState<{ title: string; text: string }[]>([]);

  useEffect(() => {
    if (!script.trim()) { setPreview([]); return; }
    const t = setTimeout(() => {
      if (kind === "narration") {
        const group_by = split === "headings" ? "headings" : split === "none" ? "single" : "paragraphs";
        api.post<{ scenes: { title: string; phrases: string[] }[] }>("/narration/split", { script, group_by, max_phrase_chars: 160 })
          .then((r) => setPreview(r.scenes.map((s) => ({ title: s.title, text: s.phrases.join(" · ") })))).catch(() => setPreview([]));
      } else {
        api.post<{ scenes: { title: string; text: string }[] }>("/scripts/split", { script, mode: split }).then((r) => setPreview(r.scenes)).catch(() => setPreview([]));
      }
    }, 350);
    return () => clearTimeout(t);
  }, [script, split, kind]);

  const engine = useActiveEngine();
  const setEngine = useEnginePrefs((s) => s.setEngine);
  const edge = useEnginePrefs((s) => s.edge);
  const [voice, setVoice] = useState("");
  const narrationLanguage = kind === "narration" ? language : undefined;
  const fits = (id: string) => !narrationLanguage || (narrationLanguage === "en" ? languageOf(id) === "en" : ["km", "en"].includes(languageOf(id)));
  const chosenVoice = voice && fits(voice) ? voice : fits(edge.voice) ? edge.voice : defaultEdgeVoice(narrationLanguage);

  const create = useMutation({
    mutationFn: () => {
      const speech = engine === EDGE ? { engine, engine_settings: { ...edge, voice: chosenVoice } } : { engine };
      return api.post<Project>("/projects", kind === "narration"
        ? { name: name.trim(), script, kind, language, group_by: split === "headings" ? "headings" : split === "none" ? "single" : "paragraphs", ...speech }
        : { name: name.trim(), script, split, ...speech });
    },
    onSuccess: (p) => { void qc.invalidateQueries({ queryKey: keys.projects }); navigate(`/batch/${p.id}`); },
    onError: (e) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); },
  });

  return (
    <>
      <PageHeader title="Batch Studio" description="Split a longer script into scenes, generate each one, then merge, caption and export for video." actions={<Button variant="primary" onClick={() => setCreating(true)}><Plus className="h-4 w-4" /> New project</Button>} />
      {creating && (
        <Card title="New project" className="mb-6">
          <div className="grid grid-cols-5 gap-6">
            <div className="col-span-3 space-y-4">
              <EngineSelector value={engine} onChange={setEngine} />
              {engine === EDGE && <NewProjectVoice value={chosenVoice} onChange={setVoice} fits={fits} />}
              <Field label="Project type" htmlFor="b-kind" hint={kind === "narration" ? "Phrase-by-phrase narration with exact timing, ready for Tech Video Studio." : "Whole scenes, merged into one narration with a Remotion package."}>
                <Select id="b-kind" value={kind} onChange={(e) => setKind(e.target.value as typeof kind)}><option value="narration">Narration for video (phrases + Tech Video Studio export)</option><option value="scenes">Scene project (classic)</option></Select>
              </Field>
              {kind === "narration" && <Field label="Narration language" htmlFor="b-lang"><Select id="b-lang" value={language} onChange={(e) => setLanguage(e.target.value as typeof language)}><option value="mixed">Mixed Khmer + English</option><option value="km">Khmer</option><option value="en">English</option></Select></Field>}
              <Field label="Project name" htmlFor="b-name"><TextInput id="b-name" value={name} maxLength={100} onChange={(e) => setName(e.target.value)} placeholder="Episode 12 narration" /></Field>
              <Field label="Script" htmlFor="b-script" hint="Optional now. You can add or edit scenes later.">
                <TextArea id="b-script" rows={9} value={script} onChange={(e) => setScript(e.target.value)} className={hasKhmer(script) ? "khmer" : ""} placeholder={"# Intro\nWelcome to the video…\n\n# Part one\n…"} />
              </Field>
              <Field label="Split into scenes by" htmlFor="b-split" hint={kind === "narration" ? "Each scene is then split into phrases, one per sentence." : undefined}>
                <Select id="b-split" value={split} onChange={(e) => setSplit(e.target.value as typeof split)}>
                  <option value="paragraphs">Blank lines (paragraphs)</option><option value="headings">Headings (# Title)</option><option value="lines">Every line</option><option value="none">One scene</option>
                </Select>
              </Field>
              <div className="flex gap-2"><Button variant="primary" disabled={!name.trim()} busy={create.isPending} onClick={() => create.mutate()}>Create project</Button><Button variant="ghost" onClick={() => setCreating(false)}>Cancel</Button></div>
            </div>
            <div className="col-span-2">
              <p className="mb-2 text-[13px] font-medium">Preview · {preview.length} scene{preview.length === 1 ? "" : "s"}</p>
              <ol className="max-h-72 space-y-2 overflow-auto scroll-thin">{preview.map((s, i) => <li key={i} className="rounded-xl border border-line p-2.5 text-[13px]"><p className="font-medium">{i + 1}. {s.title || "Scene"}</p><p className={`line-clamp-2 text-muted ${hasKhmer(s.text) ? "khmer" : ""}`}>{s.text}</p></li>)}</ol>
            </div>
          </div>
        </Card>
      )}
      {list.isLoading ? <Spinner /> : list.error ? <ErrorNotice error={list.error} /> : list.data && list.data.items.length === 0 && !creating ? (
        <EmptyState icon={<FolderKanban className="h-8 w-8" />} title="No projects yet" action={<Button variant="primary" onClick={() => setCreating(true)}>Create your first project</Button>}>A project holds the scenes of a video script and everything generated from them.</EmptyState>
      ) : (
        <ul className="grid grid-cols-3 gap-4">
          {list.data?.items.map((p) => (
            <li key={p.id}><Link to={`/batch/${p.id}`} className="block rounded-2xl border border-line bg-surface p-4 shadow-card transition-colors hover:bg-raised">
              <p className="truncate text-[14px] font-semibold">{p.name}</p>
              <p className="mt-1 text-xs text-muted">{p.kind === "narration" ? <><Badge tone="accent">Narration</Badge> {p.ready}/{p.phrases ?? 0} phrases ready</> : <>{p.ready}/{p.scenes} scenes ready</>}{p.narration_duration_s ? ` · ${formatDuration(p.narration_duration_s)}` : ""}</p>
              <p className="mt-0.5 text-xs text-faint">{relativeTime(p.updated_at)}</p>
            </Link></li>
          ))}
        </ul>
      )}
    </>
  );
}

// ---------------------------------------------------------------------------------------------- workspace
interface DraftScene { id: string | null; title: string; text: string; pause_after_ms: number | null }
type Tab = "scenes" | "voice" | "timeline" | "subtitles" | "export";

function ProjectWorkspace({ projectId }: { projectId: string }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const toast = useUi((s) => s.toast);
  const profiles = useProfiles();
  const [tab, setTab] = useState<Tab>("scenes");
  const [drafts, setDrafts] = useState<DraftScene[] | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const job = useJobs((s) => s.jobs.find((j) => j.id === jobId));
  const jobRunning = !!job && !["completed", "failed", "cancelled", "interrupted"].includes(job.status);

  const q = useQuery({ queryKey: ["project", projectId], queryFn: () => api.get<Project>(`/projects/${projectId}`), refetchInterval: (s) => (s.state.data?.running ? 2000 : false) });
  const project = q.data;
  const fail = (e: unknown) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); };
  const refresh = () => qc.invalidateQueries({ queryKey: ["project", projectId] });

  useEffect(() => {
    if (project && drafts === null) setDrafts(project.scenes.map((s) => ({ id: s.id, title: s.title, text: s.text, pause_after_ms: s.pause_after_ms })));
  }, [project, drafts]);

  const dirty = !!project && !!drafts && JSON.stringify(drafts.map((d) => [d.id, d.title, d.text, d.pause_after_ms])) !== JSON.stringify(project.scenes.map((s) => [s.id, s.title, s.text, s.pause_after_ms]));

  const saveScenes = useMutation({
    mutationFn: () => api.put<Project>(`/projects/${projectId}/scenes`, { scenes: (drafts ?? []).map((d) => ({ id: d.id, title: d.title, text: d.text, pause_after_ms: d.pause_after_ms })) }),
    onSuccess: (p) => { qc.setQueryData(["project", projectId], p); setDrafts(p.scenes.map((s) => ({ id: s.id, title: s.title, text: s.text, pause_after_ms: s.pause_after_ms }))); },
    onError: fail,
  });
  const generate = useMutation({
    mutationFn: async (force: boolean) => {
      if (dirty) await saveScenes.mutateAsync();
      return api.post<JobSummary>(`/projects/${projectId}/generate`, { force, merge: true });
    },
    onSuccess: (j) => { setJobId(j.id); void refresh(); },
    onError: fail,
  });
  const merge = useMutation({ mutationFn: () => api.post<Project>(`/projects/${projectId}/merge`), onSuccess: (p) => { qc.setQueryData(["project", projectId], p); void qc.invalidateQueries({ queryKey: ["timeline", projectId] }); toast({ kind: "success", title: "Narration merged" }); }, onError: fail });
  const update = useMutation({ mutationFn: (patch: VoicePatch & { name?: string; fps?: number }) => api.patch<Project>(`/projects/${projectId}`, patch), onSuccess: (p) => { qc.setQueryData(["project", projectId], p); void qc.invalidateQueries({ queryKey: ["timeline", projectId] }); }, onError: fail });
  const del = useMutation({ mutationFn: () => api.del(`/projects/${projectId}`), onSuccess: () => { void qc.invalidateQueries({ queryKey: keys.projects }); navigate("/batch"); }, onError: fail });

  if (q.isLoading || !drafts) return <Spinner />;
  if (q.error || !project) return <ErrorNotice error={q.error} />;

  const ready = project.scenes.filter((s) => s.status === "ready").length;
  const needWork = project.scenes.filter((s) => s.text.trim() && s.status !== "ready").length;
  const setDraft = (i: number, patch: Partial<DraftScene>) => setDrafts(drafts.map((d, k) => (k === i ? { ...d, ...patch } : d)));
  const move = (i: number, dir: -1 | 1) => { const j = i + dir; if (j < 0 || j >= drafts.length) return; const next = [...drafts]; [next[i], next[j]] = [next[j]!, next[i]!]; setDrafts(next); };

  return (
    <>
      <PageHeader title={project.name} description={<><Link to="/batch" className="text-accent hover:underline">All projects</Link> · {ready}/{project.scenes.length} scenes ready{project.narration_duration_s ? ` · narration ${formatDuration(project.narration_duration_s)}` : ""}</>}
        actions={<><ExportForTvsButton project={project} variant="secondary" /><Button variant="danger" onClick={() => setConfirmDelete(true)}><Trash2 className="h-4 w-4" /> Delete</Button></>} />
      <EngineGate engine={project.engine ?? VOXCPM} className="mb-5 empty:hidden" />
      <p className="mb-3 text-[13px] text-muted">Voice: <strong className="text-ink">{projectVoiceLine(project)}</strong><OnlineNote project={project} />{" "}
        <button type="button" className="font-medium text-accent hover:underline" onClick={() => setTab("voice")}>Change</button></p>
      <div className="mb-4 empty:hidden"><DifferentVoiceNotice count={project.scenes.filter((s) => s.voice_changed).length} unit="scene" /></div>

      <div className="mb-5 flex flex-wrap items-center gap-3">
        <Tabs value={tab} onChange={setTab} items={[{ id: "scenes", label: "Scenes" }, { id: "voice", label: "Voice" }, { id: "timeline", label: "Timeline" }, { id: "subtitles", label: "Subtitles" }, { id: "export", label: "Export" }]} />
        <div className="ml-auto flex items-center gap-2">
          {jobRunning && job && <span className="text-xs text-muted">{job.stage_label}</span>}
          <Button variant="primary" disabled={project.scenes.length === 0 || jobRunning} busy={generate.isPending} onClick={() => generate.mutate(false)}>
            {needWork > 0 ? `Generate ${needWork} scene${needWork > 1 ? "s" : ""}` : "Everything is up to date"}
          </Button>
          <Button disabled={jobRunning || project.scenes.length === 0} onClick={() => generate.mutate(true)}>Regenerate all</Button>
        </div>
      </div>
      <ErrorNotice error={generate.error} />
      {project.narration_outdated && project.narration_file && <div className="mb-4"><Notice tone="warn" title="The merged narration is out of date">Scenes changed since the last merge. Generate the changed scenes — they merge automatically — or press Merge now.</Notice></div>}

      {tab === "scenes" && (
        <div className="space-y-3">
          {drafts.map((d, i) => {
            const sc = project.scenes.find((s) => s.id === d.id);
            return (
              <Card key={d.id ?? `new-${i}`} pad={false}>
                <div className="space-y-3 p-4">
                  <div className="flex items-center gap-2">
                    <span className="w-6 text-sm tabular-nums text-muted">{i + 1}</span>
                    <TextInput aria-label={`Scene ${i + 1} title`} value={d.title} onChange={(e) => setDraft(i, { title: e.target.value })} placeholder="Scene title" className="!h-9" />
                    {sc && <SceneBadge status={d.id && dirty && sc.text !== d.text ? "stale" : sc.status} />}
                    {sc?.voice_changed && <Badge tone="warn" title="This recording was made with another voice than the project uses now">Voice: {sc.voice_label ?? "earlier"}</Badge>}
                    <button aria-label="Move up" className="rounded p-1.5 text-muted hover:bg-raised disabled:opacity-30" disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp className="h-4 w-4" /></button>
                    <button aria-label="Move down" className="rounded p-1.5 text-muted hover:bg-raised disabled:opacity-30" disabled={i === drafts.length - 1} onClick={() => move(i, 1)}><ArrowDown className="h-4 w-4" /></button>
                    <button aria-label="Delete scene" className="rounded p-1.5 text-muted hover:bg-raised hover:text-bad" onClick={() => setDrafts(drafts.filter((_, k) => k !== i))}><Trash2 className="h-4 w-4" /></button>
                  </div>
                  <TextArea aria-label={`Scene ${i + 1} text`} rows={3} value={d.text} onChange={(e) => setDraft(i, { text: e.target.value })} className={hasKhmer(d.text) ? "khmer" : ""} />
                  <div className="flex items-center justify-between gap-3">
                    <label className="flex items-center gap-2 text-xs text-muted">Pause after
                      <input type="number" min={0} max={20000} step={100} className="h-8 w-24 rounded-lg border border-line bg-surface px-2 text-[13px] text-ink" placeholder={String(project.scene_pause_ms)} value={d.pause_after_ms ?? ""}
                        onChange={(e) => setDraft(i, { pause_after_ms: e.target.value === "" ? null : Math.max(0, Number(e.target.value)) })} /> ms
                    </label>
                    {sc?.duration_s != null && <span className="text-xs tabular-nums text-muted">{formatDuration(sc.duration_s)}</span>}
                  </div>
                  {sc?.error && <Notice tone="bad" title="This scene failed">{sc.error}</Notice>}
                  {sc?.audio_file && sc.status !== "empty" && !dirty && <Waveform audioUrl={url(`/projects/${projectId}/scenes/${sc.id}/audio`)} height={40} />}
                </div>
              </Card>
            );
          })}
          <div className="flex items-center gap-2">
            <Button onClick={() => setDrafts([...drafts, { id: null, title: `Scene ${drafts.length + 1}`, text: "", pause_after_ms: null }])}><Plus className="h-4 w-4" /> Add scene</Button>
            <Button variant="primary" disabled={!dirty} busy={saveScenes.isPending} onClick={() => saveScenes.mutate()}>Save scenes</Button>
            {dirty && <Button variant="ghost" onClick={() => setDrafts(null)}>Discard changes</Button>}
            {dirty && <span className="text-xs text-warn">Unsaved changes</span>}
          </div>
        </div>
      )}

      {tab === "voice" && <ProjectVoice project={project} profiles={profiles.data?.items ?? []} saving={update.isPending} locked={jobRunning || project.running} onSave={(patch) => update.mutate(patch)} />}
      {tab === "timeline" && <TimelineView project={project} onMerge={() => merge.mutate()} merging={merge.isPending} onFps={(fps) => update.mutate({ fps })} />}
      {tab === "subtitles" && <SubtitlesView project={project} onChanged={() => void refresh()} />}
      {tab === "export" && <ExportView project={project} />}

      <ConfirmDialog open={confirmDelete} title="Delete this project?" confirmLabel="Delete project" busy={del.isPending} onCancel={() => setConfirmDelete(false)} onConfirm={() => del.mutate()}
        body={<>“{project.name}”, its scenes and all generated scene audio will be permanently deleted. Exports you already made are not affected.</>} />
    </>
  );
}

function NewProjectVoice({ value, onChange, fits }: { value: string; onChange: (v: string) => void; fits: (id: string) => boolean }) {
  const voices = useEdgeVoices();
  const options = (voices.data?.voices ?? []).filter((v) => fits(v.id));
  return (
    <Field label="Neural voice" htmlFor="b-voice" hint="Preview, filters, rate and pitch are in the project's Voice tab. The script is sent to Microsoft when you generate.">
      <Select id="b-voice" value={value} onChange={(e) => onChange(e.target.value)}>
        {!options.some((v) => v.id === value) && <option value={value}>{edgeVoiceLabel(value)}</option>}
        {options.map((v) => <option key={v.id} value={v.id}>{v.name} · {v.gender} · {v.locale}</option>)}
      </Select>
    </Field>
  );
}

function SceneBadge({ status }: { status: "empty" | "stale" | "ready" | "failed" }) {
  const map = { ready: ["ok", "Ready"], stale: ["warn", "Needs update"], failed: ["bad", "Failed"], empty: ["neutral", "Not generated"] } as const;
  const [tone, label] = map[status];
  return <Badge tone={tone}>{label}</Badge>;
}

function TimelineView({ project, onMerge, merging, onFps }: { project: Project; onMerge: () => void; merging: boolean; onFps: (fps: number) => void }) {
  const ready = project.scenes.length > 0 && project.scenes.every((s) => !s.text.trim() || s.status === "ready");
  const tl = useQuery({ queryKey: ["timeline", project.id, project.fps, project.updated_at], enabled: ready, queryFn: () => api.get<Timeline>(`/projects/${project.id}/timeline`) });
  if (!ready) return <Notice tone="info" title="Generate every scene first">The timeline is measured from the real scene audio, so it appears once all scenes are ready.</Notice>;
  return (
    <div className="space-y-4">
      <Card title="Narration" action={<Button size="sm" onClick={onMerge} busy={merging}>{project.narration_file ? "Merge again" : "Merge scenes"}</Button>}>
        {project.narration_file ? <Waveform audioUrl={`${url(`/projects/${project.id}/narration`)}?v=${encodeURIComponent(project.updated_at)}`} /> : <p className="text-sm text-muted">Merge the scenes to get one narration file.</p>}
      </Card>
      <Card title="Scene timing" subtitle="Measured from the real scene audio. Frame numbers are computed from exact positions, so they never drift."
        action={<label className="flex items-center gap-2 text-[13px]">Frame rate
          <Select aria-label="Frame rate" value={project.fps} className="!h-8 !w-24" onChange={(e) => onFps(Number(e.target.value))}>{[24, 25, 30, 50, 60].map((f) => <option key={f} value={f}>{f} fps</option>)}</Select></label>}>
        {tl.isLoading ? <Spinner /> : tl.error ? <ErrorNotice error={tl.error} /> : tl.data && (
          <>
            <table className="w-full text-left text-[13px]"><thead className="text-xs text-muted"><tr>{["#", "Scene", "Start", "End", "Pause", "Start frame", "End frame", "Frames"].map((h) => <th key={h} className="pb-2 pr-3 font-medium">{h}</th>)}</tr></thead>
              <tbody>{tl.data.scenes.map((s) => <tr key={s.id} className="border-t border-line tabular-nums"><td className="py-2 pr-3 text-muted">{s.order}</td><td className="pr-3 font-sans">{s.title || "Scene"}</td><td className="pr-3">{s.start_s.toFixed(3)}</td><td className="pr-3">{s.end_s.toFixed(3)}</td><td className="pr-3">{s.pause_after_s.toFixed(2)}</td><td className="pr-3">{s.start_frame}</td><td className="pr-3">{s.end_frame}</td><td>{s.duration_frames}</td></tr>)}</tbody></table>
            <p className="mt-3 text-xs text-muted">Total {formatDuration(tl.data.total_s)} · {tl.data.total_frames} frames at {tl.data.fps} fps · <AccuracyBadge value={tl.data.timing_accuracy} /></p>
          </>
        )}
      </Card>
    </div>
  );
}

function SubtitlesView({ project, onChanged }: { project: Project; onChanged: () => void }) {
  const toast = useUi((s) => s.toast);
  const qc = useQueryClient();
  const ready = !!project.narration_file && !project.narration_outdated;
  const cues = useQuery({ queryKey: ["cues", project.id, project.updated_at], enabled: ready, queryFn: () => api.get<{ cues: SubtitleCue[]; accuracy: import("@/api/types").TimingAccuracy; duration_s: number }>(`/projects/${project.id}/subtitles`) });
  const [edit, setEdit] = useState<SubtitleCue[] | null>(null);
  const fail = (e: unknown) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); };
  const save = useMutation({ mutationFn: (c: SubtitleCue[]) => api.put(`/projects/${project.id}/subtitles`, { cues: c }), onSuccess: () => { setEdit(null); void qc.invalidateQueries({ queryKey: ["cues", project.id] }); onChanged(); toast({ kind: "success", title: "Subtitles saved as edited by you" }); }, onError: fail });
  const reset = useMutation({ mutationFn: () => api.del(`/projects/${project.id}/subtitles`, false), onSuccess: () => { setEdit(null); void qc.invalidateQueries({ queryKey: ["cues", project.id] }); onChanged(); }, onError: fail });
  if (!ready) return <Notice tone="info" title="Merge the narration first">Subtitle timing comes from the merged, up-to-date narration.</Notice>;
  if (cues.isLoading) return <Spinner />;
  if (cues.error || !cues.data) return <ErrorNotice error={cues.error} />;
  const rows = edit ?? cues.data.cues;
  return (
    <Card title="Subtitles" subtitle="One cue per generated segment. Times are measured; there is no word-level timing."
      action={<div className="flex items-center gap-2"><AccuracyBadge value={cues.data.accuracy} />
        {(["srt", "vtt", "json"] as const).map((f) => <a key={f} href={url(`/projects/${project.id}/subtitles.${f}`)} download><Button size="sm">{f.toUpperCase()}</Button></a>)}</div>}>
      {edit ? (
        <div className="space-y-2">
          {edit.map((c, i) => (
            <div key={c.index} className="grid grid-cols-[70px_70px_1fr] gap-2">
              <TextInput aria-label={`Cue ${c.index} start`} type="number" step={0.01} value={c.start_s} onChange={(e) => setEdit(edit.map((x, k) => (k === i ? { ...x, start_s: Number(e.target.value) } : x)))} className="!h-9 !px-2" />
              <TextInput aria-label={`Cue ${c.index} end`} type="number" step={0.01} value={c.end_s} onChange={(e) => setEdit(edit.map((x, k) => (k === i ? { ...x, end_s: Number(e.target.value) } : x)))} className="!h-9 !px-2" />
              <TextInput aria-label={`Cue ${c.index} text`} value={c.text} className={`!h-9 ${hasKhmer(c.text) ? "khmer" : ""}`} onChange={(e) => setEdit(edit.map((x, k) => (k === i ? { ...x, text: e.target.value } : x)))} />
            </div>
          ))}
          <div className="flex gap-2 pt-2"><Button variant="primary" busy={save.isPending} onClick={() => save.mutate(edit)}>Save edits</Button><Button variant="ghost" onClick={() => setEdit(null)}>Cancel</Button></div>
        </div>
      ) : (
        <div className="space-y-3">
          <CueTable cues={rows} />
          <div className="flex gap-2"><Button onClick={() => setEdit(rows.map((c) => ({ ...c })))}>Edit cues</Button>{project.subtitle_cues_manual && <Button variant="ghost" onClick={() => reset.mutate()} busy={reset.isPending}>Reset to measured cues</Button>}</div>
        </div>
      )}
    </Card>
  );
}

function ExportView({ project }: { project: Project }) {
  const toast = useUi((s) => s.toast);
  const [folder, setFolder] = useState(project.name);
  const [fps, setFps] = useState(project.fps);
  const [wav, setWav] = useState(true);
  const [mp3, setMp3] = useState(true);
  const [zip, setZip] = useState(false);
  const ready = project.scenes.length > 0 && project.scenes.every((s) => !s.text.trim() || s.status === "ready");
  const run = useMutation({
    mutationFn: () => api.post<{ folder: string; path: string; files: string[]; zip: string | null }>(`/projects/${project.id}/export`, { folder_name: folder, fps, formats: [wav && "wav", mp3 && "mp3"].filter(Boolean), zip_package: zip }),
    onSuccess: (r) => toast({ kind: "success", title: "Package exported", body: r.path }),
  });
  const tvs = (
    <Card title="Tech Video Studio" className="col-span-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <p className="max-w-2xl text-[13px] text-muted">Need the Tech Video Studio narration package (<code>timing.json</code>, <code>narration.wav</code>, captions, <code>script.txt</code>)? It reuses this project’s existing audio without regenerating anything, and the Remotion package below stays available.</p>
        <ExportForTvsButton project={project} />
      </div>
    </Card>
  );
  if (!ready) return <div className="space-y-5">{tvs}<Notice tone="info" title="Generate every scene first">The Remotion package uses the real scene audio and timing.</Notice></div>;
  return (
    <div className="grid grid-cols-5 gap-6">
      {tvs}
      <Card title="Remotion package" className="col-span-3">
        <div className="space-y-4">
          <p className="text-[13px] text-muted">Creates a folder with the narration, one audio file per scene, subtitles, <code>scene-manifest.json</code>, <code>timing.json</code>, metadata and a README for Remotion. Existing exports are never overwritten.</p>
          <div className="grid grid-cols-2 gap-4">
            <Field label="Folder name" htmlFor="e-f"><TextInput id="e-f" value={folder} onChange={(e) => setFolder(e.target.value)} maxLength={80} /></Field>
            <Field label="Frame rate" htmlFor="e-fps"><Select id="e-fps" value={fps} onChange={(e) => setFps(Number(e.target.value))}>{[24, 25, 30, 50, 60].map((f) => <option key={f} value={f}>{f} fps</option>)}</Select></Field>
          </div>
          <div className="flex gap-5 text-[13px]">
            {[["WAV", wav, setWav], ["MP3", mp3, setMp3], ["Also make a ZIP", zip, setZip]].map(([l, v, set]) => (
              <label key={l as string} className="flex items-center gap-2"><input type="checkbox" className="accent-[rgb(var(--accent))]" checked={v as boolean} onChange={(e) => (set as (b: boolean) => void)(e.target.checked)} />{l as string}</label>
            ))}
          </div>
          <ErrorNotice error={run.error} />
          <Button variant="primary" busy={run.isPending} disabled={!wav && !mp3} onClick={() => run.mutate()}>Export package</Button>
          {run.data && <Notice tone="ok" title="Exported">{run.data.path} · {run.data.files.length} files</Notice>}
        </div>
      </Card>
      <Card title="About the timing" className="col-span-2">
        <ul className="list-disc space-y-1.5 pl-4 text-[13px] text-muted">
          <li>Scene and subtitle times are measured from the real audio, not guessed.</li>
          <li>Frames are rounded from exact positions, so a long video does not slowly drift.</li>
          <li>Word-level timing is not measured by this app, so it isn't provided.</li>
          <li>The package notes that the audio is AI-generated.</li>
        </ul>
      </Card>
    </div>
  );
}
