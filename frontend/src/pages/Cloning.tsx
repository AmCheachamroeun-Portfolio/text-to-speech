import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Upload } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, errorMessage } from "@/api/client";
import { keys } from "@/api/queries";
import type { GenerationMeta, JobSummary, Language, VoiceProfile } from "@/api/types";
import { GenerationResult } from "@/components/GenerationResult";
import { ModelGate } from "@/components/ModelGate";
import { Recorder } from "@/components/Recorder";
import { Waveform } from "@/components/Waveform";
import { Button, Card, ErrorNotice, Field, Notice, PageHeader, Select, TextArea, TextInput } from "@/components/ui";
import { hasKhmer } from "@/lib/format";
import { useJobs } from "@/store/jobs";
import { useUi } from "@/store/ui";

const TIPS = [
  "Record 10–30 seconds of natural speech in a quiet room.",
  "Keep the microphone a hand's width from your mouth and don't clip.",
  "Speak in the language and style you want the clone to use.",
  "Avoid music, echo and background voices; a closet or a blanket-covered desk helps.",
  "For the closest match, type exactly what you said (needed for high-fidelity mode).",
];

export function CloningPage() {
  const [name, setName] = useState("");
  const [language, setLanguage] = useState<Language>("mixed");
  const [consent, setConsent] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [transcript, setTranscript] = useState("");
  const [profile, setProfile] = useState<VoiceProfile | null>(null);
  const [sampleText, setSampleText] = useState("");
  const [sampleGen, setSampleGen] = useState<string | null>(null);
  const [sampleJob, setSampleJob] = useState<string | null>(null);
  const [mode, setMode] = useState<"clone" | "clone_hifi">("clone");
  const qc = useQueryClient();
  const toast = useUi((s) => s.toast);
  const picker = useRef<HTMLInputElement>(null);
  const objectUrl = useMemo(() => (file ? URL.createObjectURL(file) : null), [file]);
  useEffect(() => () => { if (objectUrl) URL.revokeObjectURL(objectUrl); }, [objectUrl]);
  const sampleRunning = useJobs((s) => { const j = s.jobs.find((x) => x.id === sampleJob); return !!j && !["completed", "failed", "cancelled", "interrupted"].includes(j.status); });

  const create = useMutation({
    mutationFn: async () => {
      if (!file) throw new Error("Add a recording first.");
      const created = await api.post<VoiceProfile>("/profiles", { name: name.trim(), language, consent_confirmed: consent });
      const form = new FormData();
      form.append("file", file);
      form.append("transcript", transcript);
      try {
        return await api.upload<VoiceProfile>(`/profiles/${created.id}/references`, form);
      } catch (e) {
        await api.del(`/profiles/${created.id}`).catch(() => undefined); // don't leave an empty profile behind
        throw e;
      }
    },
    onSuccess: (p) => { setProfile(p); void qc.invalidateQueries({ queryKey: keys.profiles }); toast({ kind: "success", title: "Voice profile created" }); },
  });

  const sample = useMutation({
    mutationFn: () => api.post<{ generation: GenerationMeta; job: JobSummary }>(`/profiles/${profile!.id}/sample`, { text: sampleText, mode }),
    onSuccess: (r) => { setSampleGen(r.generation.id); setSampleJob(r.job.id); },
    onError: (e) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); },
  });

  const canCreate = name.trim().length > 0 && consent && !!file;

  return (
    <>
      <PageHeader title="Voice Cloning" description="Create a voice profile from a short recording of your own voice (or a voice you have permission to use)." />
      <div className="mb-5"><ModelGate /></div>
      <div className="grid grid-cols-5 gap-6">
        <div className="col-span-3 space-y-4">
          {!profile ? (
            <Card title="1 · Who is this voice?">
              <div className="space-y-4">
                <div className="grid grid-cols-2 gap-4">
                  <Field label="Profile name" htmlFor="c-name"><TextInput id="c-name" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} placeholder="My voice" /></Field>
                  <Field label="Main language" htmlFor="c-lang">
                    <Select id="c-lang" value={language} onChange={(e) => setLanguage(e.target.value as Language)}>
                      <option value="mixed">Khmer + English</option><option value="km">Khmer</option><option value="en">English</option><option value="other">Other</option>
                    </Select>
                  </Field>
                </div>
                <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-line bg-raised p-3">
                  <input type="checkbox" className="mt-1 h-4 w-4 accent-[rgb(var(--accent))]" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
                  <span className="text-[13px]"><strong>I own this voice or have the speaker's permission to clone it.</strong><br /><span className="text-muted">Don't use someone's voice without consent, and never to impersonate or deceive. Label cloned audio as AI-generated.</span></span>
                </label>
              </div>
            </Card>
          ) : null}

          {!profile && (
            <Card title="2 · Your recording">
              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-3">
                  <Recorder onRecorded={setFile} disabled={create.isPending} />
                  <span className="text-xs text-muted">or</span>
                  <input ref={picker} type="file" accept="audio/*,video/mp4,video/quicktime,.m4a,.wav,.mp3,.flac,.ogg,.opus,.webm,.aac,.aiff,.aif" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) setFile(f); e.target.value = ""; }} />
                  <Button onClick={() => picker.current?.click()}><Upload className="h-4 w-4" /> Upload a file</Button>
                </div>
                {file && objectUrl ? (
                  <div className="space-y-2">
                    <p className="text-[13px] text-muted">{file.name} · {(file.size / 1024 / 1024).toFixed(1)} MB. Your original file is kept untouched.</p>
                    <Waveform audioUrl={objectUrl} />
                  </div>
                ) : <p className="text-[13px] text-muted">WAV, MP3, M4A, FLAC, OGG and more are accepted. The recording stays on this computer.</p>}
                <Field label="What is said in the recording" htmlFor="c-tr" hint="Optional for controllable cloning, required for high-fidelity cloning. Type it exactly, including punctuation.">
                  <TextArea id="c-tr" rows={3} value={transcript} onChange={(e) => setTranscript(e.target.value)} className={hasKhmer(transcript) ? "khmer" : ""} />
                </Field>
                <ErrorNotice error={create.error} />
                <Button variant="primary" disabled={!canCreate} busy={create.isPending} onClick={() => create.mutate()}>Create voice profile</Button>
                {!consent && file && <p className="text-xs text-muted">Confirm you have the right to use this voice to continue.</p>}
              </div>
            </Card>
          )}

          {profile && (
            <>
              <Card title="Profile created" action={<Link to="/voices" className="text-[13px] font-medium text-accent hover:underline">Open in Voice Profiles</Link>}>
                <div className="space-y-3">
                  <p className="flex items-center gap-2 text-sm"><CheckCircle2 className="h-4 w-4 text-ok" /> <strong>{profile.name}</strong> is ready to use in Text to Speech.</p>
                  {(profile.warnings ?? []).map((w) => <Notice key={w} tone="warn">{w}</Notice>)}
                </div>
              </Card>
              <Card title="3 · Try it">
                <div className="space-y-4">
                  <Field label="Mode" htmlFor="c-mode">
                    <Select id="c-mode" value={mode} onChange={(e) => setMode(e.target.value as "clone" | "clone_hifi")}>
                      <option value="clone">Controllable cloning</option>
                      <option value="clone_hifi" disabled={!profile.has_transcript}>High-fidelity cloning{profile.has_transcript ? "" : " (needs a transcript)"}</option>
                    </Select>
                  </Field>
                  <Field label="Test sentence" htmlFor="c-sample" hint="Leave empty to use a default sentence.">
                    <TextArea id="c-sample" rows={3} value={sampleText} onChange={(e) => setSampleText(e.target.value)} className={hasKhmer(sampleText) ? "khmer" : ""} />
                  </Field>
                  <Button variant="primary" busy={sample.isPending || sampleRunning} onClick={() => sample.mutate()}>Generate test audio</Button>
                </div>
              </Card>
              {sampleGen && <GenerationResult id={sampleGen} onRegenerated={setSampleGen} />}
              <Button variant="ghost" onClick={() => { setProfile(null); setFile(null); setName(""); setTranscript(""); setConsent(false); setSampleGen(null); }}>Clone another voice</Button>
            </>
          )}
        </div>
        <div className="col-span-2 space-y-4">
          <Card title="Recording tips">
            <ul className="list-disc space-y-1.5 pl-4 text-[13px] text-muted">{TIPS.map((t) => <li key={t}>{t}</li>)}</ul>
          </Card>
          <Card title="Good to know">
            <ul className="list-disc space-y-1.5 pl-4 text-[13px] text-muted">
              <li>Cloning copies the sound of a voice, not its exact delivery. Results vary by recording quality.</li>
              <li>This is not training. Nothing is fine-tuned; the recording is used as a reference each time.</li>
              <li>Khmer cloning quality depends on the model; always listen to a test before relying on it.</li>
            </ul>
          </Card>
        </div>
      </div>
    </>
  );
}
