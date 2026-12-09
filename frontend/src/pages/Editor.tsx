import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileAudio, Trash2, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, errorMessage, url } from "@/api/client";
import { keys } from "@/api/queries";
import type { EditorItem } from "@/api/types";
import { Recorder } from "@/components/Recorder";
import { Waveform } from "@/components/Waveform";
import { Button, Card, ConfirmDialog, EmptyState, ErrorNotice, Field, Modal, Notice, PageHeader, Select, Spinner, TextArea, TextInput } from "@/components/ui";
import { formatDate, formatDuration } from "@/lib/format";
import { useUi } from "@/store/ui";

type OpKind = "trim" | "trim_silence_edges" | "remove_silence" | "normalize" | "fade" | "insert_silence" | "speed" | "mono" | "resample";
const OPS: { id: OpKind; label: string; help: string }[] = [
  { id: "trim", label: "Trim", help: "Keep only the part between two times." },
  { id: "trim_silence_edges", label: "Trim silence at the ends", help: "Cuts quiet parts at the start and end, keeping a short margin." },
  { id: "remove_silence", label: "Shorten long silences", help: "Shrinks pauses longer than the limit you choose." },
  { id: "normalize", label: "Normalize volume", help: "Peak sets the loudest point; loudness evens out the overall level." },
  { id: "fade", label: "Fade in / out", help: "Smooth the start and end." },
  { id: "insert_silence", label: "Insert silence", help: "Add a pause at a chosen time." },
  { id: "speed", label: "Change speed", help: "Uses FFmpeg tempo. Large changes can sound unnatural." },
  { id: "mono", label: "Convert to mono", help: "Mixes channels into one." },
  { id: "resample", label: "Change sample rate", help: "Resamples the audio." },
];

export function EditorPage() {
  const qc = useQueryClient();
  const toast = useUi((s) => s.toast);
  const list = useQuery({ queryKey: keys.editor, queryFn: () => api.get<{ items: EditorItem[] }>("/editor/items") });
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const fail = (e: unknown) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); };
  const upload = useMutation({
    mutationFn: (f: File) => { const form = new FormData(); form.append("file", f); return api.upload<EditorItem>("/editor/items", form); },
    onSuccess: (item) => { void qc.invalidateQueries({ queryKey: keys.editor }); setSelectedId(item.id); },
    onError: fail,
  });
  const items = list.data?.items ?? [];
  const selected = items.find((i) => i.id === selectedId) ?? items[0] ?? null;

  return (
    <>
      <PageHeader title="Audio Editor" description="Clean up recordings before cloning, or polish generated audio. Every change creates a new version; the original is never modified."
        actions={<>
          <input ref={picker} type="file" accept="audio/*,video/mp4,video/quicktime,.m4a,.wav,.mp3,.flac,.ogg,.opus,.webm,.aac,.aiff,.aif" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); e.target.value = ""; }} />
          <Button variant="primary" busy={upload.isPending} onClick={() => picker.current?.click()}><Upload className="h-4 w-4" /> Import audio</Button>
        </>} />
      <div className="mb-4"><Recorder onRecorded={(f) => upload.mutate(f)} /></div>
      <ErrorNotice error={upload.error} />
      {list.isLoading ? <Spinner /> : items.length === 0 ? (
        <EmptyState icon={<FileAudio className="h-8 w-8" />} title="No audio yet">Import a recording or record one with the microphone to start editing.</EmptyState>
      ) : (
        <div className="grid grid-cols-4 gap-6">
          <ul className="col-span-1 space-y-2" aria-label="Audio items">
            {items.map((i) => (
              <li key={i.id}><button onClick={() => setSelectedId(i.id)} aria-current={selected?.id === i.id}
                className={`w-full rounded-2xl border p-3 text-left shadow-card ${selected?.id === i.id ? "border-accent bg-surface" : "border-line bg-surface hover:bg-raised"}`}>
                <p className="truncate text-[13.5px] font-medium">{i.name}</p>
                <p className="mt-0.5 text-xs text-muted">{i.versions.length} version{i.versions.length > 1 ? "s" : ""} · {formatDate(i.updated_at)}</p>
              </button></li>
            ))}
          </ul>
          <div className="col-span-3">{selected && <ItemEditor key={selected.id} item={selected} others={items.filter((i) => i.id !== selected.id)} onChanged={() => void qc.invalidateQueries({ queryKey: keys.editor })} onSelect={setSelectedId} />}</div>
        </div>
      )}
    </>
  );
}

function ItemEditor({ item, others, onChanged, onSelect }: { item: EditorItem; others: EditorItem[]; onChanged: () => void; onSelect: (id: string | null) => void }) {
  const toast = useUi((s) => s.toast);
  const [versionId, setVersionId] = useState(item.versions[item.versions.length - 1]?.id ?? "");
  const version = item.versions.find((v) => v.id === versionId) ?? item.versions[item.versions.length - 1]!;
  const [op, setOp] = useState<OpKind>("trim");
  const [p, setP] = useState({ start_s: 0, end_s: version.duration_s, threshold_db: -45, min_silence_ms: 400, keep_ms: 150, mode: "peak", target_dbfs: -1, target_lufs: -16, fade_in_s: 0.2, fade_out_s: 0.4, at_s: 0, duration_s: 0.5, factor: 1.0, sample_rate: 48000 });
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [exportFormat, setExportFormat] = useState<"wav" | "mp3">("wav");
  const [joinWith, setJoinWith] = useState("");
  const fail = (e: unknown) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); };

  const apply = useMutation({
    mutationFn: () => {
      const base: Record<string, unknown> = { type: op };
      const pick: Record<OpKind, string[]> = {
        trim: ["start_s", "end_s"], trim_silence_edges: ["threshold_db", "keep_ms"], remove_silence: ["threshold_db", "min_silence_ms", "keep_ms"],
        normalize: ["mode", "target_dbfs", "target_lufs"], fade: ["fade_in_s", "fade_out_s"], insert_silence: ["at_s", "duration_s"], speed: ["factor"], mono: [], resample: ["sample_rate"],
      };
      for (const k of pick[op]) base[k] = (p as Record<string, unknown>)[k];
      return api.post<EditorItem>(`/editor/items/${item.id}/process`, { base_version_id: version.id, ops: [base], label: OPS.find((o) => o.id === op)?.label });
    },
    onSuccess: (updated) => { onChanged(); setVersionId(updated.versions[updated.versions.length - 1]!.id); toast({ kind: "success", title: "New version created" }); },
    onError: fail,
  });
  const exportMut = useMutation({ mutationFn: () => api.post<{ path: string }>(`/editor/items/${item.id}/versions/${version.id}/export`, { format: exportFormat }), onSuccess: (r) => toast({ kind: "success", title: "Exported", body: r.path }), onError: fail });
  const del = useMutation({ mutationFn: () => api.del(`/editor/items/${item.id}`), onSuccess: () => { setConfirmDelete(false); onSelect(null); onChanged(); }, onError: fail });
  const join = useMutation({
    mutationFn: () => api.post<EditorItem>("/editor/concat", { parts: [{ item_id: item.id, version_id: version.id }, { item_id: joinWith }], gap_ms: 300, name: `${item.name} + joined` }),
    onSuccess: (r) => { onChanged(); onSelect(r.id); }, onError: fail,
  });
  const num = (k: keyof typeof p, step = 0.1) => <TextInput type="number" step={step} value={p[k] as number} onChange={(e) => setP({ ...p, [k]: Number(e.target.value) })} />;
  const help = OPS.find((o) => o.id === op)?.help;

  return (
    <div className="space-y-4">
      <Card title={item.name} subtitle={`${formatDuration(version.duration_s)} · ${version.sample_rate / 1000} kHz · ${version.channels === 1 ? "mono" : "stereo"}`}
        action={<Button size="sm" variant="danger" onClick={() => setConfirmDelete(true)}><Trash2 className="h-3.5 w-3.5" /> Delete</Button>}>
        <div className="space-y-4">
          <Waveform key={version.id} audioUrl={url(`/editor/items/${item.id}/versions/${version.id}/audio`)} peaksUrl={url(`/editor/items/${item.id}/versions/${version.id}/peaks`)} height={96} />
          <div className="flex flex-wrap items-center gap-2">
            <Select aria-label="Version" value={version.id} onChange={(e) => setVersionId(e.target.value)} className="!w-64">
              {item.versions.map((v, i) => <option key={v.id} value={v.id}>{i === 0 ? "Original" : `Version ${i}`} — {v.label || "edit"} ({formatDuration(v.duration_s)})</option>)}
            </Select>
            <Select aria-label="Export format" value={exportFormat} onChange={(e) => setExportFormat(e.target.value as "wav" | "mp3")} className="!w-24"><option value="wav">WAV</option><option value="mp3">MP3</option></Select>
            <Button onClick={() => exportMut.mutate()} busy={exportMut.isPending}>Export to folder</Button>
            <a href={url(`/editor/items/${item.id}/versions/${version.id}/download`)} download><Button>Download</Button></a>
            <Button onClick={() => setProfileOpen(true)}>Use as voice reference…</Button>
          </div>
        </div>
      </Card>

      <Card title="Edit">
        <div className="grid grid-cols-2 gap-6">
          <div className="space-y-4">
            <Field label="Operation" htmlFor="op"><Select id="op" value={op} onChange={(e) => setOp(e.target.value as OpKind)}>{OPS.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}</Select></Field>
            {help && <p className="text-xs text-muted">{help}</p>}
          </div>
          <div className="space-y-3">
            {op === "trim" && <div className="grid grid-cols-2 gap-3"><Field label="Start (s)">{num("start_s")}</Field><Field label="End (s)">{num("end_s")}</Field></div>}
            {(op === "trim_silence_edges" || op === "remove_silence") && <div className="grid grid-cols-2 gap-3"><Field label="Silence below (dB)">{num("threshold_db", 1)}</Field><Field label="Keep margin (ms)">{num("keep_ms", 10)}</Field>{op === "remove_silence" && <Field label="Shorten silences over (ms)">{num("min_silence_ms", 50)}</Field>}</div>}
            {op === "normalize" && <div className="grid grid-cols-2 gap-3"><Field label="Mode"><Select value={p.mode} onChange={(e) => setP({ ...p, mode: e.target.value })}><option value="peak">Peak</option><option value="loudness">Loudness (LUFS)</option></Select></Field>{p.mode === "peak" ? <Field label="Peak (dBFS)">{num("target_dbfs", 0.5)}</Field> : <Field label="Target (LUFS)">{num("target_lufs", 1)}</Field>}</div>}
            {op === "fade" && <div className="grid grid-cols-2 gap-3"><Field label="Fade in (s)">{num("fade_in_s")}</Field><Field label="Fade out (s)">{num("fade_out_s")}</Field></div>}
            {op === "insert_silence" && <div className="grid grid-cols-2 gap-3"><Field label="At (s)">{num("at_s")}</Field><Field label="Length (s)">{num("duration_s")}</Field></div>}
            {op === "speed" && <Field label="Speed factor (0.5–2.0)">{num("factor", 0.05)}</Field>}
            {op === "resample" && <Field label="Sample rate"><Select value={p.sample_rate} onChange={(e) => setP({ ...p, sample_rate: Number(e.target.value) })}>{[16000, 22050, 24000, 44100, 48000].map((r) => <option key={r} value={r}>{r} Hz</option>)}</Select></Field>}
            {op === "mono" && <p className="text-[13px] text-muted">No options.</p>}
          </div>
        </div>
        <div className="mt-4 flex items-center gap-3"><Button variant="primary" busy={apply.isPending} onClick={() => apply.mutate()}>Apply to {version.id === item.original_version_id ? "original (as new version)" : "this version"}</Button></div>
        <div className="mt-3"><ErrorNotice error={apply.error} /></div>
      </Card>

      {others.length > 0 && (
        <Card title="Join with another clip">
          <div className="flex items-center gap-2"><Select aria-label="Clip to append" value={joinWith} onChange={(e) => setJoinWith(e.target.value)} className="!w-72"><option value="">Choose a clip to append…</option>{others.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</Select>
            <Button disabled={!joinWith} busy={join.isPending} onClick={() => join.mutate()}>Join (300 ms gap)</Button></div>
        </Card>
      )}
      <ProfileFromEditor open={profileOpen} onClose={() => setProfileOpen(false)} item={item} versionId={version.id} />
      <ConfirmDialog open={confirmDelete} title="Delete this audio item?" confirmLabel="Delete" busy={del.isPending} onCancel={() => setConfirmDelete(false)} onConfirm={() => del.mutate()} body={<>“{item.name}”, including its original and every version, will be permanently deleted.</>} />
    </div>
  );
}

function ProfileFromEditor({ open, onClose, item, versionId }: { open: boolean; onClose: () => void; item: EditorItem; versionId: string }) {
  const toast = useUi((s) => s.toast);
  const qc = useQueryClient();
  const [name, setName] = useState(item.name);
  const [transcript, setTranscript] = useState("");
  const [consent, setConsent] = useState(false);
  const create = useMutation({
    mutationFn: () => api.post("/profiles/from-editor", { item_id: item.id, version_id: versionId, name: name.trim(), transcript, consent_confirmed: consent, language: "mixed" }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: keys.profiles }); toast({ kind: "success", title: "Voice profile created", body: "The untouched original is stored with it." }); onClose(); },
  });
  return (
    <Modal open={open} onClose={onClose} title="Use as voice reference" footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" disabled={!consent || !name.trim()} busy={create.isPending} onClick={() => create.mutate()}>Create profile</Button></>}>
      <div className="space-y-3">
        <p>The edited version becomes the reference. Your untouched original is kept with the profile. <Link to="/voices" className="text-accent hover:underline">See profiles</Link></p>
        <Field label="Profile name"><TextInput value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="What is said (optional)"><TextArea rows={2} value={transcript} onChange={(e) => setTranscript(e.target.value)} /></Field>
        <label className="flex items-start gap-2 text-[13px]"><input type="checkbox" className="mt-0.5 accent-[rgb(var(--accent))]" checked={consent} onChange={(e) => setConsent(e.target.checked)} />I own this voice or have permission to clone it.</label>
        <ErrorNotice error={create.error} />
        {item.versions.length < 2 && <Notice tone="info">No edits yet, so the original recording will be used as is.</Notice>}
      </div>
    </Modal>
  );
}
