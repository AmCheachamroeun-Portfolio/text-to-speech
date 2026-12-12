import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Copy, Download, Star, Trash2, Upload, UserRound } from "lucide-react";
import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, errorMessage, url } from "@/api/client";
import { keys, useProfiles } from "@/api/queries";
import type { AudioEnhancement, ReferenceTake, VoiceProfile } from "@/api/types";
import { CompareAudioButton, ComparisonPlayers, EnhancementControls, enhancementOff, useEnhancementComparison } from "@/components/AudioEnhancement";
import { Waveform } from "@/components/Waveform";
import { Badge, Button, Card, ConfirmDialog, EmptyState, ErrorNotice, Field, Notice, PageHeader, Spinner, TextArea, TextInput } from "@/components/ui";
import { formatDate, formatDuration, hasKhmer } from "@/lib/format";
import { useUi } from "@/store/ui";

export function VoicesPage() {
  const { data, isLoading, error } = useProfiles();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const importer = useRef<HTMLInputElement>(null);
  const qc = useQueryClient();
  const toast = useUi((s) => s.toast);
  const fail = (e: unknown) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); };
  const refresh = () => qc.invalidateQueries({ queryKey: keys.profiles });

  const importMut = useMutation({
    mutationFn: (f: File) => { const form = new FormData(); form.append("file", f); return api.upload<VoiceProfile>("/profiles/import", form); },
    onSuccess: (p) => { void refresh(); setSelectedId(p.id); toast({ kind: "info", title: "Profile imported", body: "Please confirm you have the rights to this voice before using it." }); },
    onError: fail,
  });

  if (isLoading) return <Spinner />;
  if (error || !data) return <ErrorNotice error={error} />;
  const profiles = data.items;
  const selected = profiles.find((p) => p.id === selectedId) ?? profiles[0] ?? null;

  return (
    <>
      <PageHeader title="Voice Profiles" description="Reference recordings and transcripts for each voice you can use. Originals are always kept untouched."
        actions={<>
          <input ref={importer} type="file" accept=".zip" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) importMut.mutate(f); e.target.value = ""; }} />
          <Button onClick={() => importer.current?.click()} busy={importMut.isPending}><Upload className="h-4 w-4" /> Import</Button>
          <Link to="/cloning"><Button variant="primary">New voice</Button></Link>
        </>} />
      {data.problems.length > 0 && <div className="mb-4"><Notice tone="warn" title="Some profile folders could not be read">They were left untouched on disk.</Notice></div>}
      {profiles.length === 0 ? (
        <EmptyState icon={<UserRound className="h-8 w-8" />} title="No voice profiles yet" action={<Link to="/cloning"><Button variant="primary">Clone your voice</Button></Link>}>Create a profile from a recording of your own voice to use cloning.</EmptyState>
      ) : (
        <div className="grid grid-cols-3 gap-6">
          <ul className="col-span-1 space-y-2" aria-label="Profiles">
            {profiles.map((p) => (
              <li key={p.id}>
                <button onClick={() => setSelectedId(p.id)} aria-current={selected?.id === p.id}
                  className={`w-full rounded-2xl border p-4 text-left shadow-card transition-colors ${selected?.id === p.id ? "border-accent bg-surface" : "border-line bg-surface hover:bg-raised"}`}>
                  <div className="flex items-center justify-between gap-2"><p className="truncate text-[14px] font-semibold">{p.name}</p>{data.default_profile_id === p.id && <Star className="h-3.5 w-3.5 fill-current text-warn" aria-label="Default voice" />}</div>
                  <p className="mt-1 text-xs text-muted">{p.references.length} recording{p.references.length === 1 ? "" : "s"} · {formatDate(p.updated_at)}</p>
                  <div className="mt-2 flex gap-1.5">{!p.consent_confirmed && <Badge tone="warn">rights not confirmed</Badge>}{p.references.length > 0 && !p.has_transcript && <Badge>no transcript</Badge>}</div>
                </button>
              </li>
            ))}
          </ul>
          <div className="col-span-2">{selected && <ProfileDetail key={selected.id} profile={selected} isDefault={data.default_profile_id === selected.id} onChanged={refresh} onDeleted={() => setSelectedId(null)} />}</div>
        </div>
      )}
    </>
  );
}

function ProfileDetail({ profile, isDefault, onChanged, onDeleted }: { profile: VoiceProfile; isDefault: boolean; onChanged: () => unknown; onDeleted: () => void }) {
  const toast = useUi((s) => s.toast);
  const [name, setName] = useState(profile.name);
  const [description, setDescription] = useState(profile.description);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const fail = (e: unknown) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); };
  const ok = (title: string) => () => { void onChanged(); toast({ kind: "success", title }); };

  const save = useMutation({ mutationFn: () => api.patch(`/profiles/${profile.id}`, { name: name.trim(), description }), onSuccess: ok("Saved"), onError: fail });
  const makeDefault = useMutation({ mutationFn: () => api.post(`/profiles/${profile.id}/default`), onSuccess: ok("Default voice set"), onError: fail });
  const duplicate = useMutation({ mutationFn: () => api.post(`/profiles/${profile.id}/duplicate`), onSuccess: ok("Profile duplicated"), onError: fail });
  const del = useMutation({ mutationFn: () => api.del(`/profiles/${profile.id}`), onSuccess: () => { setConfirmDelete(false); onDeleted(); void onChanged(); toast({ kind: "success", title: "Profile deleted" }); }, onError: fail });
  const confirmRights = useMutation({ mutationFn: () => api.post(`/profiles/${profile.id}/confirm-consent`, { confirmed: true }), onSuccess: ok("Rights confirmed"), onError: fail });
  const addRef = useMutation({
    mutationFn: (f: File) => { const form = new FormData(); form.append("file", f); return api.upload(`/profiles/${profile.id}/references`, form); },
    onSuccess: ok("Recording added"), onError: fail,
  });

  return (
    <div className="space-y-4">
      <Card title="Details" action={<div className="flex gap-2">
        <Button size="sm" onClick={() => makeDefault.mutate()} disabled={isDefault}><Star className="h-3.5 w-3.5" /> {isDefault ? "Default" : "Make default"}</Button>
        <Button size="sm" onClick={() => duplicate.mutate()}><Copy className="h-3.5 w-3.5" /> Duplicate</Button>
        <a href={url(`/profiles/${profile.id}/export`)} download><Button size="sm"><Download className="h-3.5 w-3.5" /> Export</Button></a>
        <Button size="sm" variant="danger" onClick={() => setConfirmDelete(true)}><Trash2 className="h-3.5 w-3.5" /> Delete</Button>
      </div>}>
        <div className="space-y-4">
          {!profile.consent_confirmed && (
            <Notice tone="warn" title="Rights to this voice are not confirmed">
              <div className="mt-1.5"><Button size="sm" onClick={() => confirmRights.mutate()} busy={confirmRights.isPending}>I own this voice or have permission to use it</Button></div>
            </Notice>
          )}
          <div className="grid grid-cols-2 gap-4">
            <Field label="Name" htmlFor="v-name"><TextInput id="v-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} /></Field>
            <Field label="Description" htmlFor="v-desc"><TextInput id="v-desc" value={description} onChange={(e) => setDescription(e.target.value)} maxLength={500} /></Field>
          </div>
          <Button variant="primary" size="sm" busy={save.isPending} disabled={!name.trim() || (name === profile.name && description === profile.description)} onClick={() => save.mutate()}>Save changes</Button>
        </div>
      </Card>

      <Card title="Recordings" action={<>
        <input ref={picker} type="file" accept="audio/*,.m4a,.wav,.mp3,.flac,.ogg,.opus,.webm,.aac" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) addRef.mutate(f); e.target.value = ""; }} />
        <Button size="sm" busy={addRef.isPending} onClick={() => picker.current?.click()}><Upload className="h-3.5 w-3.5" /> Add recording</Button></>}>
        {profile.references.length === 0 ? <p className="text-sm text-muted">No recordings yet. Add one to use this voice for cloning.</p> : (
          <ul className="space-y-4">{profile.references.map((r) => <ReferenceRow key={r.id} profile={profile} take={r} onChanged={onChanged} />)}</ul>
        )}
      </Card>
      <ConfirmDialog open={confirmDelete} title="Delete this voice profile?" confirmLabel="Delete profile" busy={del.isPending} onCancel={() => setConfirmDelete(false)} onConfirm={() => del.mutate()}
        body={<>“{profile.name}” and its recordings will be permanently deleted from this computer. Audio you already generated stays in History.</>} />
    </div>
  );
}

function ReferenceRow({ profile, take, onChanged }: { profile: VoiceProfile; take: ReferenceTake; onChanged: () => unknown }) {
  const toast = useUi((s) => s.toast);
  const [transcript, setTranscript] = useState(take.transcript);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const active = profile.active_reference_id === take.id;
  const fail = (e: unknown) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); };
  const saveTr = useMutation({ mutationFn: () => api.patch(`/profiles/${profile.id}/references/${take.id}`, { transcript }), onSuccess: () => { void onChanged(); toast({ kind: "success", title: "Transcript saved" }); }, onError: fail });
  const activate = useMutation({ mutationFn: () => api.patch(`/profiles/${profile.id}`, { active_reference_id: take.id }), onSuccess: () => void onChanged(), onError: fail });
  const del = useMutation({ mutationFn: () => api.del(`/profiles/${profile.id}/references/${take.id}`), onSuccess: () => { setConfirmDelete(false); void onChanged(); }, onError: fail });
  return (
    <li className="space-y-2 rounded-xl border border-line p-3">
      <div className="flex items-center justify-between">
        <p className="text-[13px] text-muted">{take.source_name || "Recording"} · {formatDuration(take.duration_s)} · {take.sample_rate / 1000} kHz</p>
        <div className="flex items-center gap-2">
          {active ? <Badge tone="accent">In use</Badge> : <Button size="sm" variant="ghost" onClick={() => activate.mutate()}>Use this one</Button>}
          <a href={url(`/profiles/${profile.id}/references/${take.id}/audio?original=true`)} download className="text-xs font-medium text-accent hover:underline">Original</a>
          <button aria-label="Delete recording" className="rounded p-1 text-muted hover:bg-raised hover:text-bad" onClick={() => setConfirmDelete(true)}><Trash2 className="h-3.5 w-3.5" /></button>
        </div>
      </div>
      <Waveform audioUrl={url(`/profiles/${profile.id}/references/${take.id}/audio`)} height={48} />
      <ReferenceEnhancement profile={profile} take={take} onChanged={onChanged} />
      <TextArea aria-label="Transcript" rows={2} value={transcript} onChange={(e) => setTranscript(e.target.value)} placeholder="Exactly what is said in this recording (needed for high-fidelity cloning)" className={hasKhmer(transcript) ? "khmer" : ""} />
      <Button size="sm" disabled={transcript === take.transcript} busy={saveTr.isPending} onClick={() => saveTr.mutate()}>Save transcript</Button>
      <ConfirmDialog open={confirmDelete} title="Delete this recording?" busy={del.isPending} confirmLabel="Delete recording" onCancel={() => setConfirmDelete(false)} onConfirm={() => del.mutate()}
        body="The processed copy and the preserved original of this recording will be deleted from this computer." />
    </li>
  );
}

function ReferenceEnhancement({ profile, take, onChanged }: { profile: VoiceProfile; take: ReferenceTake; onChanged: () => unknown }) {
  const [settings, setSettings] = useState<AudioEnhancement>({ ...enhancementOff, preset: "gentle" });
  const [name, setName] = useState(`${profile.name.slice(0, 68)} (enhanced)`);
  const toast = useUi((s) => s.toast);
  const path = `/profiles/${profile.id}/references/${take.id}/enhancement`;
  const comparison = useEnhancementComparison(path);
  const save = useMutation({
    mutationFn: (previewId: string) => api.post(`${path}/${previewId}/profile`, { name: name.trim() }),
    onSuccess: () => { void onChanged(); toast({ kind: "success", title: "Enhanced profile saved", body: name }); },
  });
  return <details className="rounded-lg border border-line p-3">
    <summary className="cursor-pointer text-sm font-medium">Enhance recording</summary>
    <div className="mt-3 space-y-3">
      <EnhancementControls value={settings} onChange={(next) => { setSettings(next); comparison.reset(); save.reset(); }} />
      <CompareAudioButton comparison={comparison} value={settings} />
      {comparison.data && <ComparisonPlayers path={path} comparison={comparison.data} />}
      {comparison.data && profile.consent_confirmed && <div className="flex flex-wrap items-center gap-2">
        <TextInput aria-label="Enhanced profile name" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} className="!w-auto" />
        <Button size="sm" busy={save.isPending} disabled={!name.trim() || save.isSuccess}
          onClick={() => { if (comparison.data) save.mutate(comparison.data.id); }}>Save as separate profile</Button>
      </div>}
      {comparison.data && !profile.consent_confirmed && <Notice tone="warn" title="Confirm voice rights to save a separate profile" />}
      {save.error && <ErrorNotice error={save.error} />}
    </div>
  </details>;
}
