import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Copy, Play, Plus, RefreshCw, Square, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, errorMessage, url } from "@/api/client";
import { keys, useProfiles } from "@/api/queries";
import type { JobSummary, NarrationExportResult, NarrationSettings, PhraseText, Project, ValidationReport } from "@/api/types";
import { CompareAudioButton, ComparisonPlayers, EnhancementControls, enhancementEnabled, enhancementOff, useEnhancementComparison } from "@/components/AudioEnhancement";
import { EngineGate } from "@/components/EngineGate";
import { NarrationTimeline } from "@/components/NarrationTimeline";
import { ProjectVoice, type VoicePatch } from "@/components/ProjectVoice";
import { DifferentVoiceNotice, MixVoicesDialog, OnlineNote, projectVoiceLine } from "@/components/VoiceNotes";
import { Badge, Button, Card, ConfirmDialog, ErrorNotice, Field, Notice, PageHeader, Progress, Select, Spinner, Tabs, TextArea, TextInput, Toggle } from "@/components/ui";
import { EDGE, mixedVoices, VOXCPM } from "@/lib/engines";
import { formatDuration, hasKhmer } from "@/lib/format";
import {
  adoptIds, contentSignature, duplicateSceneKeys, moveItem, newKey, STATE_LABEL, STATE_TONE, suggestExportId, toDrafts, toPayload, validExportId,
  validSceneKey, type DraftPhrase, type DraftScene,
} from "@/lib/narration";
import { useJobs } from "@/store/jobs";
import { useUi } from "@/store/ui";

type Tab = "script" | "voice" | "pronunciation" | "timeline" | "export";
const DONE = ["completed", "failed", "cancelled", "interrupted"];
const blankPhrase = (text = ""): DraftPhrase => ({ id: null, key: newKey(), text, caption_text: "", engine_text: "", pronunciation: [], pause_after_ms: null, style_instruction: "", seed: null, trim_start_ms: 0, trim_end_ms: 0 });

export function NarrationWorkspace({ projectId }: { projectId: string }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const toast = useUi((s) => s.toast);
  const profiles = useProfiles();
  const [params] = useSearchParams();
  const wanted = params.get("tab");
  const [tab, setTab] = useState<Tab>(["script", "voice", "pronunciation", "timeline", "export"].includes(wanted ?? "") ? (wanted as Tab) : "script");
  const [drafts, setDrafts] = useState<DraftScene[] | null>(null);
  const [save, setSave] = useState<"saved" | "dirty" | "saving" | "error">("saved");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [jobId, setJobId] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [mix, setMix] = useState<{ phrase_ids?: string[]; force?: boolean; voices: string[] } | null>(null);
  const job = useJobs((s) => s.jobs.find((j) => j.id === jobId));
  const jobRunning = !!job && !DONE.includes(job.status);

  const q = useQuery({ queryKey: ["project", projectId], queryFn: () => api.get<Project>(`/projects/${projectId}`), refetchInterval: (s) => (s.state.data?.running ? 1500 : false) });
  const project = q.data;
  const fail = useCallback((e: unknown) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); }, [toast]);
  const refresh = useCallback(() => qc.invalidateQueries({ queryKey: ["project", projectId] }), [qc, projectId]);

  const lastSig = useRef<string>("");
  const inflight = useRef(false);
  useEffect(() => { if (project && drafts === null) { const d = toDrafts(project); lastSig.current = contentSignature(d); setDrafts(d); } }, [project, drafts]);
  useEffect(() => { if (job && DONE.includes(job.status)) { void refresh(); void qc.invalidateQueries({ queryKey: ["ntimeline", projectId] }); } }, [job?.status]); // eslint-disable-line react-hooks/exhaustive-deps

  const flush = useCallback(async (current: DraftScene[]): Promise<boolean> => {
    if (inflight.current) return false;
    inflight.current = true;
    const sig = contentSignature(current);
    setSave("saving");
    try {
      const p = await api.put<Project>(`/narration/projects/${projectId}/structure`, toPayload(current));
      lastSig.current = sig;
      qc.setQueryData(["project", projectId], p);
      if (p.id_map && Object.keys(p.id_map).length) setDrafts((d) => (d ? adoptIds(d, p.id_map ?? {}) : d));
      setSave("saved");
      return true;
    } catch (e) { setSave("error"); fail(e); return false; }
    finally { inflight.current = false; }
  }, [projectId, qc, fail]);

  // autosave 900 ms after the last edit
  useEffect(() => {
    if (!drafts) return;
    if (contentSignature(drafts) === lastSig.current) { if (save === "dirty") setSave("saved"); return; }
    if (save !== "saving") setSave("dirty");
    const t = setTimeout(() => { void flush(drafts); }, 900);
    return () => clearTimeout(t);
  }, [drafts, flush]); // eslint-disable-line react-hooks/exhaustive-deps

  const saveNow = async (): Promise<boolean> => {
    if (!drafts) return true;
    if (contentSignature(drafts) === lastSig.current) return true;
    for (let i = 0; i < 20 && inflight.current; i++) await new Promise((r) => setTimeout(r, 100));
    return flush(drafts);
  };

  const generate = useMutation({
    mutationFn: async (body: { phrase_ids?: string[]; force?: boolean; allow_mixed?: boolean }) => {
      if (!(await saveNow())) throw new Error("Your edits could not be saved, so nothing was generated.");
      return api.post<JobSummary | { status: "nothing_to_do"; message: string }>(`/narration/projects/${projectId}/generate`, body);
    },
    onSuccess: (j) => { if (j.status === "nothing_to_do") toast({ kind: "info", title: "Everything is already up to date" }); else setJobId((j as JobSummary).id); void refresh(); },
    onError: (e, body) => { const mixing = mixedVoices(e); if (mixing) setMix({ ...body, voices: mixing.voices }); else fail(e); },
  });
  const cancel = useMutation({ mutationFn: () => api.post(`/jobs/${jobId}/cancel`), onError: fail });
  const update = useMutation({
    mutationFn: (patch: VoicePatch & { name?: string }) => api.patch<Project>(`/projects/${projectId}`, patch),
    onSuccess: (p) => { qc.setQueryData(["project", projectId], p); void qc.invalidateQueries({ queryKey: ["ntimeline", projectId] }); }, onError: fail,
  });
  const del = useMutation({ mutationFn: () => api.del(`/projects/${projectId}`), onSuccess: () => { void qc.invalidateQueries({ queryKey: keys.projects }); navigate("/batch"); }, onError: fail });

  if (q.isLoading || !drafts) return <Spinner />;
  if (q.error || !project) return <ErrorNotice error={q.error} />;

  const stats = project.phrase_stats ?? {};
  const total = stats.total ?? 0;
  const needWork = (stats.pending ?? 0) + (stats.outdated ?? 0) + (stats.failed ?? 0);
  const busy = jobRunning || project.running;
  const selectedIds = [...selected];
  const engine = project.engine ?? VOXCPM;
  const otherVoice = project.scenes.flatMap((s) => s.phrases).filter((p) => p.voice_changed).length;

  return (
    <>
      <PageHeader title={project.name}
        description={<><Link to="/batch" className="text-accent hover:underline">All projects</Link> · Narration for video · {stats.ready ?? 0}/{total} phrases ready{project.narration.export_id ? ` · ${project.narration.export_id}` : ""}</>}
        actions={<Button variant="danger" onClick={() => setConfirmDelete(true)}><Trash2 className="h-4 w-4" /> Delete</Button>} />
      <EngineGate engine={engine} className="mb-5 empty:hidden" />
      <p className="mb-3 text-[13px] text-muted">Voice: <strong className="text-ink">{projectVoiceLine(project)}</strong><OnlineNote project={project} />{" "}
        <button type="button" className="font-medium text-accent hover:underline" onClick={() => setTab("voice")}>Change</button></p>
      {otherVoice > 0 && <div className="mb-4"><DifferentVoiceNotice count={otherVoice} unit="phrase" /></div>}
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <Tabs value={tab} onChange={setTab} items={[{ id: "script", label: "Script" }, { id: "voice", label: "Voice" }, { id: "pronunciation", label: "Pronunciation" }, { id: "timeline", label: "Timeline" }, { id: "export", label: "Export" }]} />
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <SaveState state={save} />
          {selectedIds.length > 0 && <Button disabled={busy} onClick={() => generate.mutate({ phrase_ids: selectedIds })}>Generate selected ({selectedIds.length})</Button>}
          <Button variant="primary" disabled={total === 0 || busy} busy={generate.isPending} onClick={() => generate.mutate({})}>{needWork > 0 ? `Generate ${needWork} phrase${needWork > 1 ? "s" : ""}` : "Everything is up to date"}</Button>
          <Button disabled={total === 0 || busy} onClick={() => generate.mutate({ force: true })}>Regenerate all</Button>
          {jobRunning && <Button variant="danger" onClick={() => cancel.mutate()}><Square className="h-3.5 w-3.5" /> Stop</Button>}
        </div>
      </div>
      {job && jobRunning && <div className="mb-4"><Progress value={job.progress} label={job.stage_label} /></div>}
      {job && job.status === "failed" && <div className="mb-4"><Notice tone="bad" title="Some phrases were not generated">{job.error ?? "See the failed phrases below."} The phrases that succeeded were kept.</Notice></div>}
      {job && job.status === "cancelled" && <div className="mb-4"><Notice tone="info" title="Stopped">Phrases finished before you stopped are kept.</Notice></div>}

      {tab === "script" && <ScriptTab project={project} drafts={drafts} setDrafts={setDrafts} selected={selected} setSelected={setSelected} busy={busy} onGenerate={(ids) => generate.mutate({ phrase_ids: ids })} onImported={() => setDrafts(null)} />}
      {tab === "voice" && <ProjectVoice project={project} profiles={profiles.data?.items ?? []} saving={update.isPending} locked={busy} onSave={(patch) => update.mutate(patch)} />}
      {tab === "pronunciation" && <PronunciationTab project={project} drafts={drafts} setDrafts={setDrafts} saved={save === "saved"} />}
      {tab === "timeline" && <NarrationTimeline project={project} />}
      {tab === "export" && <ExportTab project={project} beforeAction={saveNow} onSettings={(p) => qc.setQueryData(["project", projectId], p)} onSceneKeys={duplicateSceneKeys(drafts)} />}

      <MixVoicesDialog voices={mix?.voices ?? null} current={projectVoiceLine(project)} unit="phrase" onCancel={() => setMix(null)}
        onConfirm={() => { if (mix) generate.mutate({ phrase_ids: mix.phrase_ids, force: mix.force, allow_mixed: true }); setMix(null); }} />
      <ConfirmDialog open={confirmDelete} title="Delete this project?" confirmLabel="Delete project" busy={del.isPending} onCancel={() => setConfirmDelete(false)} onConfirm={() => del.mutate()}
        body={<>“{project.name}”, its phrases and all generated audio will be permanently deleted. Exports you already made are not affected.</>} />
    </>
  );
}

function SaveState({ state }: { state: "saved" | "dirty" | "saving" | "error" }) {
  const map = { saved: ["ok", "Saved"], dirty: ["warn", "Unsaved changes"], saving: ["accent", "Saving…"], error: ["bad", "Not saved"] } as const;
  return <Badge tone={map[state][0]}>{map[state][1]}</Badge>;
}

// ------------------------------------------------------------------------------------------------ script
function ScriptTab({ project, drafts, setDrafts, selected, setSelected, busy, onGenerate, onImported }: {
  project: Project; drafts: DraftScene[]; setDrafts: (d: DraftScene[] | ((p: DraftScene[] | null) => DraftScene[] | null)) => void; selected: Set<string>;
  setSelected: (s: Set<string>) => void; busy: boolean; onGenerate: (ids: string[]) => void; onImported: () => void;
}) {
  const qc = useQueryClient();
  const toast = useUi((s) => s.toast);
  const [paste, setPaste] = useState("");
  const [groupBy, setGroupBy] = useState<"headings" | "paragraphs" | "single">("headings");
  const [maxChars, setMaxChars] = useState(160);
  const [preview, setPreview] = useState<{ title: string; scene_key: string; phrases: string[] }[]>([]);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [playingId, setPlayingId] = useState<string | null>(null);

  useEffect(() => {
    if (!paste.trim()) { setPreview([]); return; }
    const t = setTimeout(() => { api.post<{ scenes: typeof preview }>("/narration/split", { script: paste, group_by: groupBy, max_phrase_chars: maxChars }).then((r) => setPreview(r.scenes)).catch(() => setPreview([])); }, 350);
    return () => clearTimeout(t);
  }, [paste, groupBy, maxChars]);
  useEffect(() => () => { audioRef.current?.pause(); }, []);

  const importScript = useMutation({
    mutationFn: (replace: boolean) => api.post<Project>(`/narration/projects/${project.id}/import?replace=${replace}`, { script: paste, group_by: groupBy, max_phrase_chars: maxChars }),
    onSuccess: (p) => { qc.setQueryData(["project", project.id], p); setPaste(""); onImported(); toast({ kind: "success", title: "Script split into phrases" }); },
    onError: (e) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); },
  });
  const phraseOf = useMemo(() => new Map(project.scenes.flatMap((s) => s.phrases).map((p) => [p.id, p])), [project]);

  const play = (id: string, trimmedVersion: string) => {
    audioRef.current?.pause();
    if (playingId === id) { setPlayingId(null); return; }
    const a = new Audio(`${url(`/narration/projects/${project.id}/phrases/${id}/audio`)}?v=${encodeURIComponent(trimmedVersion)}`);
    a.onended = () => setPlayingId(null);
    a.onerror = () => setPlayingId(null);
    audioRef.current = a;
    setPlayingId(id);
    void a.play().catch(() => setPlayingId(null));
  };

  const setScene = (si: number, patch: Partial<DraftScene>) => setDrafts((d) => d && d.map((s, i) => (i === si ? { ...s, ...patch } : s)));
  const setPhrase = (si: number, pi: number, patch: Partial<DraftPhrase>) => setDrafts((d) => d && d.map((s, i) => (i === si ? { ...s, phrases: s.phrases.map((p, k) => (k === pi ? { ...p, ...patch } : p)) } : s)));
  const dupKeys = duplicateSceneKeys(drafts);
  const hasPhrases = drafts.some((s) => s.phrases.length > 0);

  const pasteCard = (
    <Card title={hasPhrases ? "Add more script" : "Paste your script"} subtitle="It is split into scenes (by headings or blank lines) and phrases (one per sentence, Khmer ។ and Latin . ! ?).">
      <div className="grid grid-cols-5 gap-6">
        <div className="col-span-3 space-y-3">
          <TextArea aria-label="Script to split" rows={hasPhrases ? 5 : 10} value={paste} onChange={(e) => setPaste(e.target.value)} className={hasKhmer(paste) ? "khmer" : ""} placeholder={"# Hook\nWhy does the page feel slow? …\n\n# Request\n…"} />
          <div className="flex flex-wrap items-end gap-3">
            <Field label="Scenes from" htmlFor="n-gb"><Select id="n-gb" value={groupBy} onChange={(e) => setGroupBy(e.target.value as typeof groupBy)}><option value="headings">Headings (# Title, Scene 2:)</option><option value="paragraphs">Blank lines</option><option value="single">One scene</option></Select></Field>
            <Field label="Longest phrase (characters)" htmlFor="n-mc"><TextInput id="n-mc" type="number" min={40} max={400} step={10} value={maxChars} onChange={(e) => setMaxChars(Math.max(40, Math.min(400, Number(e.target.value) || 160)))} className="!w-28" /></Field>
            <Button variant="primary" disabled={!preview.length} busy={importScript.isPending} onClick={() => importScript.mutate(false)}>{hasPhrases ? "Append phrases" : "Create phrases"}</Button>
            {hasPhrases && <Button disabled={!preview.length || busy} onClick={() => importScript.mutate(true)}>Replace everything</Button>}
          </div>
        </div>
        <div className="col-span-2">
          <p className="mb-2 text-[13px] font-medium">Preview · {preview.length} scene{preview.length === 1 ? "" : "s"}, {preview.reduce((n, s) => n + s.phrases.length, 0)} phrases</p>
          <ol className="max-h-64 space-y-2 overflow-auto scroll-thin">{preview.map((s, i) => <li key={i} className="rounded-xl border border-line p-2.5 text-[13px]"><p className="font-medium">{s.title || `Scene ${i + 1}`}{s.scene_key && <span className="ml-2 font-mono text-xs text-muted">{s.scene_key}</span>}</p><ul className="mt-1 space-y-0.5 text-muted">{s.phrases.slice(0, 4).map((p, k) => <li key={k} className={`truncate ${hasKhmer(p) ? "khmer" : ""}`}>{p}</li>)}{s.phrases.length > 4 && <li className="text-faint">+{s.phrases.length - 4} more</li>}</ul></li>)}</ol>
        </div>
      </div>
    </Card>
  );
  if (!hasPhrases && drafts.length === 0) return pasteCard;

  return (
    <div className="space-y-4">
      {dupKeys.length > 0 && <Notice tone="warn" title="Scene ids must be unique">Used more than once: {dupKeys.join(", ")}. Export is blocked until they differ.</Notice>}
      {drafts.map((sc, si) => (
        <Card key={sc.key} pad={false}>
          <div className="space-y-3 p-4">
            <div className="flex flex-wrap items-center gap-2">
              <span className="w-6 text-sm tabular-nums text-muted">{si + 1}</span>
              <TextInput aria-label={`Scene ${si + 1} title`} value={sc.title} onChange={(e) => setScene(si, { title: e.target.value })} placeholder="Scene title" className="!h-9 flex-1" />
              <label className="flex items-center gap-1.5 text-xs text-muted">Scene id
                <TextInput aria-label={`Scene ${si + 1} id`} value={sc.scene_key} onChange={(e) => setScene(si, { scene_key: e.target.value })} placeholder="optional" aria-invalid={!validSceneKey(sc.scene_key.trim())} className={`!h-9 !w-36 font-mono ${validSceneKey(sc.scene_key.trim()) ? "" : "!border-bad"}`} /></label>
              <label className="flex items-center gap-1.5 text-xs text-muted">Pause after scene
                <input type="number" min={0} max={20000} step={100} aria-label={`Scene ${si + 1} pause`} className="h-9 w-20 rounded-lg border border-line bg-surface px-2 text-[13px] text-ink" placeholder={String(project.scene_pause_ms)} value={sc.pause_after_ms ?? ""}
                  onChange={(e) => setScene(si, { pause_after_ms: e.target.value === "" ? null : Math.max(0, Number(e.target.value)) })} /> ms</label>
              <IconBtn label="Move scene up" disabled={si === 0} onClick={() => setDrafts((d) => d && moveItem(d, si, si - 1))}><ArrowUp className="h-4 w-4" /></IconBtn>
              <IconBtn label="Move scene down" disabled={si === drafts.length - 1} onClick={() => setDrafts((d) => d && moveItem(d, si, si + 1))}><ArrowDown className="h-4 w-4" /></IconBtn>
              <IconBtn label="Delete scene" danger onClick={() => setDrafts((d) => d && d.filter((_, i) => i !== si))}><Trash2 className="h-4 w-4" /></IconBtn>
            </div>
            <ul className="space-y-2">
              {sc.phrases.map((p, pi) => {
                const saved = p.id ? phraseOf.get(p.id) : undefined;
                const state = !p.text.trim() ? "empty" : saved && saved.text === p.text ? saved.state : saved ? "outdated" : "pending";
                return (
                  <li key={p.key} className="rounded-xl border border-line p-3">
                    <div className="flex items-start gap-2">
                      <input type="checkbox" aria-label={`Select phrase ${pi + 1}`} className="mt-3 accent-[rgb(var(--accent))]" disabled={!p.id || !p.text.trim()} checked={!!p.id && selected.has(p.id)}
                        onChange={(e) => { const n = new Set(selected); if (p.id) { if (e.target.checked) n.add(p.id); else n.delete(p.id); } setSelected(n); }} />
                      <div className="min-w-0 flex-1 space-y-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-xs text-muted">{p.id ?? "new"}</span>
                          <Badge tone={STATE_TONE[state]}>{STATE_LABEL[state]}</Badge>
                          {saved?.synthetic && <Badge tone="warn" title="Produced by a test engine, not real speech">Test audio</Badge>}
                          {saved?.voice_changed && <Badge tone="warn" title="This recording was made with another voice than the project uses now">Voice: {saved.voice_label ?? "earlier"}</Badge>}
                          {saved?.frames && saved.sample_rate ? <span className="text-xs tabular-nums text-muted">{formatDuration(saved.frames / saved.sample_rate)}</span> : null}
                        </div>
                        <TextArea aria-label={`Phrase ${pi + 1} text`} rows={2} value={p.text} onChange={(e) => setPhrase(si, pi, { text: e.target.value })} className={hasKhmer(p.text) ? "khmer" : ""} />
                        <details className="text-[13px]" open={!!p.caption_text || p.pause_after_ms != null || p.trim_start_ms > 0 || p.trim_end_ms > 0}>
                          <summary className="cursor-pointer text-xs text-muted">Caption, pause and trim</summary>
                          <div className="mt-2 grid grid-cols-4 gap-3">
                            <div className="col-span-4"><Field label="Caption (shown in the video; leave empty to show the text)" htmlFor={`cap-${p.key}`}>
                              <TextInput id={`cap-${p.key}`} value={p.caption_text} onChange={(e) => setPhrase(si, pi, { caption_text: e.target.value })} className={hasKhmer(p.caption_text) ? "khmer" : ""} /></Field></div>
                            <NumField label="Pause after (ms)" value={p.pause_after_ms} placeholder={String(project.narration.phrase_pause_ms)} max={20000} onChange={(v) => setPhrase(si, pi, { pause_after_ms: v })} />
                            <NumField label="Trim start (ms)" value={p.trim_start_ms} max={600000} onChange={(v) => setPhrase(si, pi, { trim_start_ms: v ?? 0 })} />
                            <NumField label="Trim end (ms)" value={p.trim_end_ms} max={600000} onChange={(v) => setPhrase(si, pi, { trim_end_ms: v ?? 0 })} />
                            {project.engine !== EDGE && <NumField label="Seed (optional)" value={p.seed} max={2147483647} onChange={(v) => setPhrase(si, pi, { seed: v })} />}
                          </div>
                        </details>
                        {saved?.error && <Notice tone="bad" title="This phrase failed">{saved.error}</Notice>}
                      </div>
                      <div className="flex shrink-0 flex-col items-end gap-1">
                        <div className="flex">
                          <IconBtn label="Play phrase" disabled={!saved?.audio_file} onClick={() => p.id && play(p.id, `${saved?.generated_at ?? ""}-${p.trim_start_ms}-${p.trim_end_ms}`)}>{playingId === p.id ? <Square className="h-4 w-4" /> : <Play className="h-4 w-4" />}</IconBtn>
                          <IconBtn label={saved?.audio_file ? "Regenerate phrase" : "Generate phrase"} disabled={!p.id || !p.text.trim() || busy} onClick={() => p.id && onGenerate([p.id])}><RefreshCw className="h-4 w-4" /></IconBtn>
                          <IconBtn label="Duplicate phrase" onClick={() => setScene(si, { phrases: [...sc.phrases.slice(0, pi + 1), { ...p, id: null, key: newKey() }, ...sc.phrases.slice(pi + 1)] })}><Copy className="h-4 w-4" /></IconBtn>
                        </div>
                        <div className="flex">
                          <IconBtn label="Move phrase up" disabled={pi === 0} onClick={() => setScene(si, { phrases: moveItem(sc.phrases, pi, pi - 1) })}><ArrowUp className="h-4 w-4" /></IconBtn>
                          <IconBtn label="Move phrase down" disabled={pi === sc.phrases.length - 1} onClick={() => setScene(si, { phrases: moveItem(sc.phrases, pi, pi + 1) })}><ArrowDown className="h-4 w-4" /></IconBtn>
                          <IconBtn label="Delete phrase" danger onClick={() => setScene(si, { phrases: sc.phrases.filter((_, k) => k !== pi) })}><X className="h-4 w-4" /></IconBtn>
                        </div>
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
            <Button size="sm" onClick={() => setScene(si, { phrases: [...sc.phrases, blankPhrase()] })}><Plus className="h-4 w-4" /> Add phrase</Button>
          </div>
        </Card>
      ))}
      <Button onClick={() => setDrafts((d) => [...(d ?? []), { id: null, key: newKey(), title: `Scene ${(d?.length ?? 0) + 1}`, scene_key: "", pause_after_ms: null, phrases: [blankPhrase()] }])}><Plus className="h-4 w-4" /> Add scene</Button>
      {pasteCard}
    </div>
  );
}

function IconBtn({ label, onClick, disabled, danger, children }: { label: string; onClick: () => void; disabled?: boolean; danger?: boolean; children: React.ReactNode }) {
  return <button type="button" aria-label={label} title={label} disabled={disabled} onClick={onClick} className={`rounded p-1.5 text-muted hover:bg-raised disabled:opacity-30 ${danger ? "hover:text-bad" : "hover:text-ink"}`}>{children}</button>;
}

function NumField({ label, value, onChange, max, placeholder }: { label: string; value: number | null; onChange: (v: number | null) => void; max: number; placeholder?: string }) {
  return (
    <label className="block text-xs text-muted">{label}
      <input type="number" min={0} max={max} step={10} value={value ?? ""} placeholder={placeholder} aria-label={label}
        onChange={(e) => onChange(e.target.value === "" ? null : Math.max(0, Math.min(max, Number(e.target.value))))} className="mt-1 h-9 w-full rounded-lg border border-line bg-surface px-2 text-[13px] text-ink" />
    </label>
  );
}

// ------------------------------------------------------------------------------------------------ pronunciation
function PronunciationTab({ project, drafts, setDrafts, saved }: { project: Project; drafts: DraftScene[]; setDrafts: (d: DraftScene[] | ((p: DraftScene[] | null) => DraftScene[] | null)) => void; saved: boolean }) {
  const q = useQuery({ queryKey: ["npron", project.id, project.updated_at], enabled: saved, queryFn: () => api.get<{ phrases: PhraseText[]; note: string }>(`/narration/projects/${project.id}/pronunciation`) });
  const [adding, setAdding] = useState<Record<string, { term: string; spoken: string }>>({});
  const edit = (id: string, fn: (p: DraftPhrase) => DraftPhrase) => setDrafts((d) => d && d.map((s) => ({ ...s, phrases: s.phrases.map((p) => (p.id === id ? fn(p) : p)) })));
  const draftOf = (id: string) => drafts.flatMap((s) => s.phrases).find((p) => p.id === id);
  return (
    <div className="space-y-4">
      <Notice tone="info" title="Three versions of every phrase">The <strong>script</strong> is what you wrote, the <strong>caption</strong> is what the video shows, and the <strong>spoken text</strong> is what the voice engine receives. Only the spoken text changes how it sounds. The global dictionary is in Settings → Pronunciation.</Notice>
      {!saved && <Spinner label="Saving your edits…" />}
      {q.error && <ErrorNotice error={q.error} />}
      {q.data?.phrases.map((ph) => {
        const d = draftOf(ph.id);
        const add = adding[ph.id] ?? { term: "", spoken: "" };
        return (
          <Card key={ph.id} pad={false}>
            <div className="space-y-3 p-4">
              <div className="flex items-center gap-2"><span className="font-mono text-xs text-muted">{ph.id}</span>{ph.spoken_source === "engine_text" && <Badge tone="accent">Spoken text overridden</Badge>}</div>
              <div className="grid grid-cols-3 gap-3 text-[13px]">
                <Rep label="Script" text={ph.text} /><Rep label="Caption" text={ph.caption_text} /><Rep label="Spoken (to the engine)" text={ph.spoken_text} />
              </div>
              {ph.applied.length > 0 && <p className="text-xs text-muted">Applied: {ph.applied.map((a) => `${a.term} → ${a.spoken} (${a.source})`).join(" · ")}</p>}
              {ph.unresolved_terms.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted">Technical terms with no pronunciation set (suggestions only):
                  {ph.unresolved_terms.map((t) => <button key={t} className="rounded-full border border-line px-2 py-0.5 hover:bg-raised" onClick={() => setAdding({ ...adding, [ph.id]: { term: t, spoken: "" } })}>{t}</button>)}</div>
              )}
              {d && (
                <div className="space-y-2">
                  {d.pronunciation.map((h, i) => (
                    <div key={i} className="flex items-center gap-2 text-[13px]"><span className="font-mono">{h.term}</span> → <span className={hasKhmer(h.spoken) ? "khmer" : ""}>{h.spoken}</span>
                      <IconBtn label="Remove hint" danger onClick={() => edit(ph.id, (p) => ({ ...p, pronunciation: p.pronunciation.filter((_, k) => k !== i) }))}><X className="h-3.5 w-3.5" /></IconBtn></div>
                  ))}
                  <div className="flex items-end gap-2">
                    <Field label="Written term" htmlFor={`t-${ph.id}`}><TextInput id={`t-${ph.id}`} value={add.term} onChange={(e) => setAdding({ ...adding, [ph.id]: { ...add, term: e.target.value } })} className="!h-9" /></Field>
                    <Field label="How it is spoken" htmlFor={`s-${ph.id}`}><TextInput id={`s-${ph.id}`} value={add.spoken} onChange={(e) => setAdding({ ...adding, [ph.id]: { ...add, spoken: e.target.value } })} className={`!h-9 ${hasKhmer(add.spoken) ? "khmer" : ""}`} /></Field>
                    <Button size="sm" disabled={!add.term.trim() || !add.spoken.trim()} onClick={() => { edit(ph.id, (p) => ({ ...p, pronunciation: [...p.pronunciation, { term: add.term.trim(), spoken: add.spoken.trim(), case_sensitive: false, whole_word: true }] })); setAdding({ ...adding, [ph.id]: { term: "", spoken: "" } }); }}>Add hint for this phrase</Button>
                  </div>
                  <Field label="Replace the spoken text entirely (advanced)" htmlFor={`e-${ph.id}`} hint="Sent to the engine exactly as typed; dictionary and hints are not applied. The script and caption stay unchanged.">
                    <TextArea id={`e-${ph.id}`} rows={2} value={d.engine_text} onChange={(e) => edit(ph.id, (p) => ({ ...p, engine_text: e.target.value }))} className={hasKhmer(d.engine_text) ? "khmer" : ""} /></Field>
                </div>
              )}
            </div>
          </Card>
        );
      })}
      {q.data && q.data.phrases.length === 0 && <Notice tone="info" title="No phrases yet">Add a script first.</Notice>}
      {q.data && <p className="text-xs text-muted">{q.data.note}</p>}
    </div>
  );
}
const Rep = ({ label, text }: { label: string; text: string }) => (<div><p className="mb-1 text-xs text-muted">{label}</p><p className={`rounded-lg bg-raised px-2.5 py-2 ${hasKhmer(text) ? "khmer" : ""}`}>{text}</p></div>);

// ------------------------------------------------------------------------------------------------ export
function ReportView({ report }: { report: ValidationReport }) {
  return (
    <div className="space-y-2 text-[13px]">
      <ul className="space-y-1">{report.checks.map((c) => <li key={c.name} className="flex items-start gap-2"><span className={c.ok ? "text-ok" : "text-bad"} aria-hidden>{c.ok ? "✓" : "✗"}</span><span>{c.name}{c.detail && <span className="text-muted"> · {c.detail}</span>}</span></li>)}</ul>
      {report.errors.map((e, i) => <Notice key={`e${i}`} tone="bad" title={`${e.code} · ${e.path}`}>{e.message}</Notice>)}
      {report.warnings.map((e, i) => <Notice key={`w${i}`} tone="warn" title={`${e.code} · ${e.path}`}>{e.message}</Notice>)}
    </div>
  );
}

function ExportTab({ project, beforeAction, onSettings, onSceneKeys }: { project: Project; beforeAction: () => Promise<boolean>; onSettings: (p: Project) => void; onSceneKeys: string[] }) {
  const toast = useUi((s) => s.toast);
  const qc = useQueryClient();
  const [s, setS] = useState<NarrationSettings>(project.narration);
  const [scenePause, setScenePause] = useState(project.scene_pause_ms);
  const [loud, setLoud] = useState(project.narration.loudness_target_lufs != null);
  const [output, setOutput] = useState<"folder" | "zip" | "both">("folder");
  const [folder, setFolder] = useState("");
  const [report, setReport] = useState<ValidationReport | null>(null);
  const [result, setResult] = useState<NarrationExportResult | null>(null);
  const [copied, setCopied] = useState(false);
  const contract = useQuery({ queryKey: ["ncontract"], queryFn: () => api.get<{ schema_version: string; schema_sha256: string; source_commit: string; source_repository: string }>("/narration/contract") });
  const set = <K extends keyof NarrationSettings>(k: K, v: NarrationSettings[K]) => setS((x) => ({ ...x, [k]: v }));
  const enhancement = s.enhancement ?? enhancementOff;
  const comparisonPath = `/narration/projects/${project.id}/enhancement`;
  const comparison = useEnhancementComparison(comparisonPath, beforeAction);
  const loudnessTarget = loud ? (s.loudness_target_lufs ?? -16) : null;
  const comparisonSettings = { ...enhancement, loudness_target_lufs: loudnessTarget, peak_limiter: s.peak_limiter ?? false,
    gentle_voice_limits: s.gentle_voice_limits ?? false };
  const showComparison = comparison.data && JSON.stringify(comparison.variables) === JSON.stringify(comparisonSettings);
  const dirty = JSON.stringify(s) !== JSON.stringify(project.narration) || scenePause !== project.scene_pause_ms
    || loud !== (project.narration.loudness_target_lufs != null);
  const idOk = validExportId(s.export_id);
  const stats = project.phrase_stats ?? {};
  const notReady = (stats.total ?? 0) - (stats.ready ?? 0);

  const saveSettings = useMutation({
    mutationFn: async () => {
      let p = await api.put<Project>(`/narration/projects/${project.id}/settings`, { ...s, loudness_target_lufs: loudnessTarget });
      if (scenePause !== project.scene_pause_ms) p = await api.patch<Project>(`/projects/${project.id}`, { scene_pause_ms: scenePause });
      return p;
    },
    onSuccess: (p) => { setS(p.narration); onSettings(p); void qc.invalidateQueries({ queryKey: ["ntimeline", project.id] }); setReport(null); toast({ kind: "success", title: "Export settings saved" }); },
    onError: (e) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); },
  });
  const validate = useMutation({
    mutationFn: async () => { await beforeAction(); return api.post<ValidationReport>(`/narration/projects/${project.id}/validate`); },
    onSuccess: setReport,
  });
  const exp = useMutation({
    mutationFn: async () => { setResult(null); await beforeAction(); return api.post<NarrationExportResult>(`/narration/projects/${project.id}/export`, { folder_name: folder, output }); },
    onSuccess: (r) => { setResult(r); setReport(r.validation); void qc.invalidateQueries({ queryKey: ["exports"] }); toast({ kind: "success", title: "Verified package exported", body: r.path }); },
    onError: (e) => { const d = (e as { details?: { report?: ValidationReport } }).details?.report; if (d) setReport(d); },
  });
  const failReport = (exp.error as (Error & { details?: { report?: ValidationReport } }) | null)?.details?.report ?? null;

  return (
    <div className="grid grid-cols-5 gap-6">
      <div className="col-span-3 space-y-4">
        <Card title="Export settings" subtitle="Saved with the project. Changing audio levels or silence changes the assembled narration, not the generated phrases.">
          <div className="grid grid-cols-2 gap-4">
            <Field label="Tech Video Studio project id" htmlFor="x-id" hint="Lowercase letters, digits and single hyphens (e.g. csr-vs-ssr). It becomes the video folder name.">
              <div className="flex gap-2"><TextInput id="x-id" value={s.export_id} onChange={(e) => set("export_id", e.target.value)} aria-invalid={!idOk} className={idOk ? "" : "!border-bad"} /><Button size="sm" onClick={() => set("export_id", suggestExportId(project.name))}>Suggest</Button></div></Field>
            <Field label="Narration language" htmlFor="x-lang"><Select id="x-lang" value={s.language} onChange={(e) => set("language", e.target.value as NarrationSettings["language"])}><option value="km">Khmer</option><option value="en">English</option><option value="mixed">Mixed Khmer + English</option></Select></Field>
            <Field label="Pause between phrases (ms)" htmlFor="x-pp"><TextInput id="x-pp" type="number" min={0} max={20000} step={50} value={s.phrase_pause_ms} onChange={(e) => set("phrase_pause_ms", Math.max(0, Number(e.target.value) || 0))} /></Field>
            <Field label="Pause between scenes (ms)" htmlFor="x-sp"><TextInput id="x-sp" type="number" min={0} max={20000} step={50} value={scenePause} onChange={(e) => setScenePause(Math.max(0, Number(e.target.value) || 0))} /></Field>
            <Field label="Silence before the first phrase (ms)" htmlFor="x-ls"><TextInput id="x-ls" type="number" min={0} max={20000} step={50} value={s.lead_silence_ms} onChange={(e) => set("lead_silence_ms", Math.max(0, Number(e.target.value) || 0))} /></Field>
            <Field label="Silence after the last phrase (ms)" htmlFor="x-ts"><TextInput id="x-ts" type="number" min={0} max={20000} step={50} value={s.trail_silence_ms} onChange={(e) => set("trail_silence_ms", Math.max(0, Number(e.target.value) || 0))} /></Field>
            <Field label="Audio file" htmlFor="x-fmt"><Select id="x-fmt" value={s.audio_format} onChange={(e) => set("audio_format", e.target.value as "wav" | "mp3")}><option value="wav">WAV (exact timing, recommended)</option><option value="mp3">MP3 (smaller; timing within a few ms)</option></Select></Field>
            {s.audio_format === "wav" ? <Field label="WAV bit depth" htmlFor="x-bd"><Select id="x-bd" value={s.bit_depth} onChange={(e) => set("bit_depth", Number(e.target.value) as 16 | 24)}><option value={24}>24-bit</option><option value={16}>16-bit</option></Select></Field>
              : <Field label="MP3 bitrate (kbps)" htmlFor="x-br"><TextInput id="x-br" type="number" min={64} max={320} step={32} value={s.mp3_bitrate_kbps} onChange={(e) => set("mp3_bitrate_kbps", Math.max(64, Math.min(320, Number(e.target.value) || 192)))} /></Field>}
          </div>
          <div className="mt-4 space-y-3">
            <details className="rounded-xl border border-line p-3">
              <summary className="cursor-pointer text-sm font-medium">Audio Enhancement</summary>
              <div className="mt-3 space-y-3">
                <EnhancementControls narration value={enhancement} onChange={(value) => { set("enhancement", value); comparison.reset(); }} />
                <div className="flex flex-wrap items-center gap-2">
                  <CompareAudioButton comparison={comparison} value={comparisonSettings} disabled={!(stats.ready ?? 0)} />
                  {enhancementEnabled(enhancement) && <Button size="sm" onClick={() => { set("enhancement", enhancementOff); comparison.reset(); }}>Reset enhancement</Button>}
                  {enhancementEnabled(project.narration.enhancement ?? enhancementOff) && !enhancementEnabled(enhancement)
                    && <span className="text-xs text-muted">Save settings to restore original processing.</span>}
                </div>
                {showComparison && comparison.data && <ComparisonPlayers path={comparisonPath} comparison={comparison.data} />}
              </div>
            </details>
            <Toggle checked={loud} onChange={setLoud} label="Normalise loudness" hint="Measures the narration with FFmpeg and applies gain toward the target while respecting the selected peak limits." />
            {loud && <Field label="Target loudness (LUFS)" htmlFor="x-lufs"><TextInput id="x-lufs" type="number" min={-40} max={-6} step={1} value={s.loudness_target_lufs ?? -16} onChange={(e) => set("loudness_target_lufs", Number(e.target.value))} className="!w-28" /></Field>}
            {loud && <Toggle checked={s.peak_limiter ?? false} onChange={(v) => set("peak_limiter", v)} label="Gently limit peaks to reach the target" hint="The standard setting uses a −1 dBFS sample ceiling and up to 6 dB of peak reduction." />}
            {loud && s.peak_limiter && <Toggle checked={s.gentle_voice_limits ?? false} onChange={(v) => set("gentle_voice_limits", v)} label="Use gentle voice limits" hint="Caps gain at +12 dB, with a −1.5 dBFS sample ceiling and up to 1.5 dB of peak reduction." />}
            <Toggle checked={s.single_take_phrases ?? false} onChange={(v) => set("single_take_phrases", v)} label="Speak each phrase in one take" hint="For phrases that hold several related sentences. Smoother flow; changing it marks audio as needing an update." />
            <Toggle checked={s.include_segment_files} onChange={(v) => set("include_segment_files", v)} label="Include one audio file per phrase" hint="Adds segments/<id>.wav. Optional; the combined narration file is what the video uses." />
          </div>
          <div className="mt-4 flex items-center gap-3"><Button variant="primary" disabled={!dirty || !idOk} busy={saveSettings.isPending} onClick={() => saveSettings.mutate()}>Save settings</Button>{dirty && <span className="text-xs text-warn">Unsaved</span>}</div>
        </Card>

        <Card title="Export for Tech Video Studio" subtitle="Writes a package folder and/or ZIP, then checks it against the shared contract before reporting success.">
          <div className="space-y-4">
            {onSceneKeys.length > 0 && <Notice tone="warn" title="Duplicate scene ids">{onSceneKeys.join(", ")}: fix them in the Script tab.</Notice>}
            {notReady > 0 && <Notice tone="warn" title={`${notReady} phrase${notReady === 1 ? " is" : "s are"} not ready`}>Generate or update every phrase before exporting.</Notice>}
            {dirty && <Notice tone="info" title="Save the settings above first">The export uses the saved settings.</Notice>}
            <div className="grid grid-cols-2 gap-4">
              <Field label="Folder name (optional)" htmlFor="x-folder"><TextInput id="x-folder" value={folder} maxLength={80} placeholder={s.export_id} onChange={(e) => setFolder(e.target.value)} /></Field>
              <Field label="Output" htmlFor="x-out"><Select id="x-out" value={output} onChange={(e) => setOutput(e.target.value as typeof output)}><option value="folder">Folder</option><option value="zip">ZIP only</option><option value="both">Folder and ZIP</option></Select></Field>
            </div>
            <div className="flex gap-2">
              <Button disabled={dirty} busy={validate.isPending} onClick={() => validate.mutate()}>Check without exporting</Button>
              <Button variant="primary" disabled={dirty || !idOk || notReady > 0 || onSceneKeys.length > 0} busy={exp.isPending} onClick={() => exp.mutate()}>Export for Tech Video Studio</Button>
            </div>
            {exp.error && !failReport && <ErrorNotice error={exp.error} />}
            {exp.error && failReport && <Notice tone="bad" title="Export failed — nothing was kept">{errorMessage(exp.error).message}</Notice>}
            {result && (
              <Notice tone="ok" title={`Exported and verified · ${result.segments} phrases · ${formatDuration(result.duration_ms / 1000)}`}>
                <p>{result.path}{result.zip && result.folder ? ` (+ ${result.zip})` : ""}</p>
                {result.synthetic && <p className="mt-1 text-warn">Test audio: this package is marked synthetic and is not real speech.</p>}
              </Notice>
            )}
            {result && (
              <div>
                <p className="mb-1 text-[13px] font-medium">Import it into Tech Video Studio</p>
                <pre className="overflow-x-auto rounded-xl bg-raised p-3 text-xs">{result.import_command}</pre>
                <div className="mt-2 flex items-center gap-2"><Button size="sm" onClick={() => { void navigator.clipboard.writeText(result.import_command).then(() => setCopied(true)); }}>{copied ? "Copied" : "Copy command"}</Button><span className="text-xs text-muted">{result.import_note}</span></div>
              </div>
            )}
            {(report ?? failReport) && <div><p className="mb-2 text-[13px] font-medium">Validation</p><ReportView report={(failReport ?? report) as ValidationReport} /></div>}
          </div>
        </Card>
      </div>
      <Card title="About this export" className="col-span-2 self-start">
        <ul className="list-disc space-y-1.5 pl-4 text-[13px] text-muted">
          <li>Segment times are the exact positions of each generated clip, rounded once from sample positions: no drift on long narrations.</li>
          <li>Word-level timing is not provided. The voice engine does not measure it and nothing is guessed.</li>
          <li>Captions and subtitles come from the same timeline as <code>timing.json</code>.</li>
          <li>The package holds no voice profile, reference recording or local path.</li>
          <li>Tech Video Studio's own importer is the final check. Use the command shown after export.</li>
        </ul>
        {contract.data && <p className="mt-3 text-xs text-muted">Contract {contract.data.schema_version} · schema {contract.data.schema_sha256.slice(0, 12)} · commit {contract.data.source_commit.slice(0, 7)}</p>}
      </Card>
    </div>
  );
}
