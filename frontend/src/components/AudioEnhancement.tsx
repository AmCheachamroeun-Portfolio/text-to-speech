import { useMutation, useQuery } from "@tanstack/react-query";
import { useId } from "react";
import { api, url } from "@/api/client";
import type { AudioEnhancement } from "@/api/types";
import { Button, ErrorNotice, Field, Notice, Select, Toggle } from "@/components/ui";
import { formatDuration } from "@/lib/format";

export const enhancementOff: AudioEnhancement = { engine: "ffmpeg", preset: "off", voice_eq: false };

export function enhancementEnabled(value: AudioEnhancement) {
  return value.preset !== "off" || value.voice_eq;
}

export function EnhancementControls({ value, onChange, narration = false }: {
  value: AudioEnhancement;
  onChange: (value: AudioEnhancement) => void;
  narration?: boolean;
}) {
  const id = useId();
  const { data, error } = useQuery({
    queryKey: ["audio-enhancement-engines"],
    queryFn: () => api.get<Record<AudioEnhancement["engine"], string | null>>("/audio-enhancement/engines"),
    staleTime: 60_000,
    enabled: enhancementEnabled(value),
  });

  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Noise reduction" htmlFor={`${id}-preset`}>
          <Select id={`${id}-preset`} value={value.preset} onChange={(e) => onChange({ ...value, preset: e.target.value as AudioEnhancement["preset"] })}>
            <option value="off">Off</option><option value="gentle">Gentle</option>
            <option value="balanced">Balanced</option><option value="strong">Strong</option>
          </Select>
        </Field>
        {value.preset !== "off" && <Field label="Noise reduction engine" htmlFor={`${id}-engine`}>
          <Select id={`${id}-engine`} value={value.engine} onChange={(e) => onChange({ ...value, engine: e.target.value as AudioEnhancement["engine"] })}>
            <option value="ffmpeg">FFmpeg{data?.ffmpeg ? " (unavailable)" : ""}</option>
            <option value="rnnoise">RNNoise{data?.rnnoise ? " (unavailable)" : ""}</option>
            <option value="deepfilternet">DeepFilterNet{data?.deepfilternet ? " (unavailable)" : ""}</option>
          </Select>
        </Field>}
      </div>
      {error && <ErrorNotice error={error} />}
      {value.preset !== "off" && data?.[value.engine] && <Notice tone="warn" title="Engine unavailable">{data[value.engine]}</Notice>}
      {value.preset !== "off" && value.engine === "rnnoise" && !data?.rnnoise && <p className="text-xs text-muted">RNNoise processes 48 kHz audio locally.</p>}
      {value.preset === "strong" && <Notice tone="warn" title="Strong reduction can distort speech">Listen for changes to consonants, breathing and voice tone.</Notice>}
      {narration && <Toggle label="Voice EQ" hint="Rolls off low rumble below 65 Hz." checked={value.voice_eq} onChange={(voice_eq) => onChange({ ...value, voice_eq })} />}
    </div>
  );
}

type Measurements = {
  frames: number;
  sample_rate: number;
  channels: number;
  quiet_dbfs: number | null;
  peak_dbfs: number | null;
  lufs: number | null;
};

type Comparison = { id: string; original: Measurements; enhanced: Measurements };
type ComparisonSettings = AudioEnhancement & { loudness_target_lufs?: number | null; peak_limiter?: boolean; gentle_voice_limits?: boolean };

export function useEnhancementComparison(path: string, beforeAction?: () => Promise<boolean>) {
  return useMutation({
    mutationFn: async (settings: ComparisonSettings) => {
      if (beforeAction && !(await beforeAction())) throw new Error("Save the script changes before creating a comparison.");
      return api.post<Comparison>(path, settings);
    },
  });
}

export function ComparisonPlayers({ path, comparison }: { path: string; comparison: Comparison }) {
  const variants = [{ key: "original", label: "Original" }, { key: "enhanced", label: "Enhanced" }] as const;
  const db = (n: number | null, unit: string) => n == null ? "—" : `${n.toFixed(1)} ${unit}`;
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {variants.map(({ key, label }) => {
        const m = comparison[key];
        return <div key={key} className="min-w-0 space-y-2">
          <p className="text-sm font-medium">{label}</p>
          <audio className="w-full" aria-label={`${label} audio`} controls preload="metadata" src={url(`${path}/${comparison.id}/${key}`)} />
          <dl className="space-y-1 text-xs text-muted">
            <div><dt className="inline">Duration </dt><dd className="inline">{formatDuration(m.frames / m.sample_rate)} · {m.sample_rate / 1000} kHz · {m.channels === 1 ? "Mono" : `${m.channels} channels`}</dd></div>
            <div><dt className="inline">Loudness </dt><dd className="inline">{db(m.lufs, "LUFS")}</dd></div>
            <div><dt className="inline">Sample peak </dt><dd className="inline">{db(m.peak_dbfs, "dBFS")}</dd></div>
            <div><dt className="inline">Quiet passages </dt><dd className="inline">{db(m.quiet_dbfs, "dBFS")}</dd></div>
          </dl>
        </div>;
      })}
    </div>
  );
}

export function CompareAudioButton({ comparison, value, disabled }: {
  comparison: ReturnType<typeof useEnhancementComparison>;
  value: ComparisonSettings;
  disabled?: boolean;
}) {
  return <>
    <Button size="sm" onClick={() => comparison.mutate(value)} busy={comparison.isPending} disabled={disabled || !enhancementEnabled(value)}>Create comparison</Button>
    {comparison.error && <ErrorNotice error={comparison.error} />}
  </>;
}
