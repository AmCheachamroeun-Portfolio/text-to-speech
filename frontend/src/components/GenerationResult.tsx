import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FolderOutput, RefreshCw } from "lucide-react";
import { useState } from "react";
import { api, errorMessage, url } from "@/api/client";
import type { GenerationMeta, SubtitleCue, TimingAccuracy } from "@/api/types";
import { EDGE } from "@/lib/engines";
import { formatDuration } from "@/lib/format";
import { hasKhmer } from "@/lib/format";
import { useUi } from "@/store/ui";
import { Waveform } from "./Waveform";
import { Badge, Button, Card, ErrorNotice, Notice, Spinner } from "./ui";

export const ACCURACY_LABEL: Record<TimingAccuracy, { label: string; tone: "ok" | "warn" | "neutral"; help: string }> = {
  "measured-segment": { label: "Measured per segment", tone: "ok", help: "Cue times come from the real length of each generated audio segment." },
  "measured-scene": { label: "Measured per scene", tone: "ok", help: "Scene times come from the real length of each scene's audio." },
  estimated: { label: "Estimated", tone: "warn", help: "Times inside a segment are shared by text length. They are approximate." },
  manual: { label: "Edited by you", tone: "neutral", help: "You edited these cues by hand." },
};

export function AccuracyBadge({ value }: { value: TimingAccuracy | null | undefined }) {
  if (!value) return null;
  const a = ACCURACY_LABEL[value];
  return <Badge tone={a.tone} title={a.help}>{a.label}</Badge>;
}

export function useGeneration(id: string | null) {
  return useQuery({
    queryKey: ["generation", id],
    enabled: !!id,
    queryFn: () => api.get<GenerationMeta>(`/generations/${id}`),
    refetchInterval: (q) => (q.state.data?.status === "pending" ? 1500 : false),
  });
}

export function GenerationResult({ id, onRegenerated }: { id: string; onRegenerated?: (generationId: string) => void }) {
  const { data: gen, error, isLoading } = useGeneration(id);
  const qc = useQueryClient();
  const toast = useUi((s) => s.toast);
  const [showCues, setShowCues] = useState(false);

  const exportMut = useMutation({
    mutationFn: () => api.post<{ folder: string; path: string }>(`/generations/${id}/export`, { folder_name: gen?.title ?? "", formats: ["wav", "mp3"], zip_package: false }),
    onSuccess: (r) => toast({ kind: "success", title: "Exported", body: r.path }),
    onError: (e) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); },
  });
  const regen = useMutation({
    mutationFn: () => api.post<{ generation: GenerationMeta }>(`/generations/${id}/regenerate`),
    onSuccess: (r) => { void qc.invalidateQueries({ queryKey: ["generation"] }); onRegenerated?.(r.generation.id); },
    onError: (e) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); },
  });

  if (isLoading) return <Card><Spinner /></Card>;
  if (error || !gen) return <ErrorNotice error={error} />;

  if (gen.status === "pending") return <Card title="Generating…"><Spinner label="Working on it — progress is shown in the Jobs panel." /></Card>;
  if (gen.status !== "completed" || !gen.audio_available) {
    return (
      <Card title={gen.status === "cancelled" ? "Cancelled" : "This generation did not finish"}>
        <Notice tone={gen.status === "cancelled" ? "info" : "bad"} title={gen.error ?? "No audio was produced."}>Nothing was saved as audio. You can try again.</Notice>
        <div className="mt-3"><Button onClick={() => regen.mutate()} busy={regen.isPending}><RefreshCw className="h-4 w-4" /> Try again</Button></div>
      </Card>
    );
  }

  const khmer = hasKhmer(gen.script);
  return (
    <Card title={gen.title || "Result"} subtitle={`${formatDuration(gen.duration_s)} · ${gen.sample_rate ? `${gen.sample_rate / 1000} kHz` : ""} · generated in ${formatDuration(gen.elapsed_s)}${gen.realtime_factor != null ? ` (${gen.realtime_factor.toFixed(2)}× real time)` : ""}`}
      action={<div className="flex gap-2">
        <Button size="sm" className="whitespace-nowrap" onClick={() => regen.mutate()} busy={regen.isPending}><RefreshCw className="h-3.5 w-3.5" /> Regenerate</Button>
        <Button size="sm" className="whitespace-nowrap" onClick={() => exportMut.mutate()} busy={exportMut.isPending}><FolderOutput className="h-3.5 w-3.5" /> Export package</Button>
      </div>}>
      <div className="space-y-4">
        <Waveform audioUrl={url(`/generations/${id}/audio`)} peaksUrl={url(`/generations/${id}/peaks`)} />
        <div className="flex flex-wrap items-center gap-2">
          <a className="inline-flex" href={url(`/generations/${id}/download?format=wav`)} download><Button size="sm"><Download className="h-3.5 w-3.5" /> WAV</Button></a>
          <a className="inline-flex" href={url(`/generations/${id}/download?format=mp3`)} download><Button size="sm"><Download className="h-3.5 w-3.5" /> MP3</Button></a>
          {(["srt", "vtt", "json"] as const).map((f) => (
            <a key={f} className="inline-flex" href={url(`/generations/${id}/subtitles.${f}`)} download><Button size="sm" variant="ghost">{f.toUpperCase()}</Button></a>
          ))}
          <AccuracyBadge value={gen.subtitle_accuracy} />
          {gen.engine === EDGE ? <Badge tone="accent">Edge TTS{gen.voice_label ? ` · ${gen.voice_label}` : ""}</Badge> : <Badge>VoxCPM2</Badge>}
          {gen.profile_name && <Badge>{gen.profile_name}</Badge>}
          {gen.synthetic && <Badge tone="warn" title="Produced by a test engine, not real speech">Test audio</Badge>}
        </div>
        <button className="text-[13px] font-medium text-accent hover:underline" onClick={() => setShowCues(!showCues)}>{showCues ? "Hide" : "Show"} subtitle cues ({gen.subtitles.length})</button>
        {showCues && <CueTable cues={gen.subtitles} khmer={khmer} />}
        <p className="text-xs text-muted">AI-generated audio. Please label it as such when you publish it{gen.engine === EDGE
          ? "; it uses a Microsoft neural voice, and Microsoft's terms apply to how you use it."
          : ", and only publish voices you own or have permission to use."} No word-level timing is available.</p>
      </div>
    </Card>
  );
}

export function CueTable({ cues, khmer }: { cues: SubtitleCue[]; khmer?: boolean }) {
  return (
    <div className="max-h-64 overflow-auto rounded-xl border border-line scroll-thin">
      <table className="w-full text-left text-[13px]">
        <thead className="sticky top-0 bg-raised text-xs text-muted"><tr><th className="px-3 py-2 font-medium">#</th><th className="px-3 py-2 font-medium">Start</th><th className="px-3 py-2 font-medium">End</th><th className="px-3 py-2 font-medium">Text</th></tr></thead>
        <tbody>
          {cues.map((c) => (
            <tr key={c.index} className="border-t border-line align-top">
              <td className="px-3 py-2 tabular-nums text-muted">{c.index}</td>
              <td className="px-3 py-2 tabular-nums">{c.start_s.toFixed(2)}</td>
              <td className="px-3 py-2 tabular-nums">{c.end_s.toFixed(2)}</td>
              <td className={khmer || hasKhmer(c.text) ? "khmer px-3 py-2" : "px-3 py-2"}>{c.text}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
