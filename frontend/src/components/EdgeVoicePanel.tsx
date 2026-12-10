import { useMutation, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Play, RotateCcw, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "@/api/client";
import { useEdgeVoices, useEngines } from "@/api/queries";
import type { EdgeSettings, EdgeVoiceList } from "@/api/types";
import { DEFAULT_EDGE, edgeVoiceLabel, languageName, languageOf, languagesOf, localeName } from "@/lib/engines";
import { useCheckEdge } from "./EngineGate";
import { Badge, Button, ErrorNotice, Notice, Select, Slider, Spinner } from "./ui";

const signed = (v: number, unit: string) => `${v > 0 ? "+" : ""}${v}${unit}`;

interface Props { settings: EdgeSettings; onChange: (patch: Partial<EdgeSettings>) => void; defaultVoice?: string }

/** Everything that exists only for Microsoft Edge TTS. Nothing of VoxCPM2 appears here. */
export function EdgeVoicePanel({ settings, onChange, defaultVoice = DEFAULT_EDGE.voice }: Props) {
  const voices = useEdgeVoices();
  const list = voices.data?.voices ?? [];
  const [language, setLanguage] = useState(() => languageOf(settings.voice));
  const [locale, setLocale] = useState("");
  const [gender, setGender] = useState("");

  const languages = languagesOf(list);
  const locales = [...new Set(list.filter((v) => languageOf(v.locale) === language).map((v) => v.locale))].sort();
  const shown = list.filter((v) => (!language || languageOf(v.locale) === language) && (!locale || v.locale === locale) && (!gender || v.gender === gender));

  return (
    <div className="space-y-5">
      <Notice tone="info" title="Your text is sent to Microsoft">
        Edge TTS speaks the script with an online Microsoft service. It cannot clone your voice, and your recordings and voice profiles are never sent.
      </Notice>
      <ServiceStatus list={voices.data} />

      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-1.5">
          <label htmlFor="e-lang" className="block text-[13px] font-medium">Language</label>
          <Select id="e-lang" value={language} onChange={(e) => { setLanguage(e.target.value); setLocale(""); }}>
            <option value="">All languages</option>
            {language && !languages.some((l) => l.code === language) && <option value={language}>{languageName(language)}</option>}
            {languages.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
          </Select>
        </div>
        <div className="space-y-1.5">
          <label htmlFor="e-gender" className="block text-[13px] font-medium">Gender</label>
          <Select id="e-gender" value={gender} onChange={(e) => setGender(e.target.value)}>
            <option value="">Any</option><option value="Female">Female</option><option value="Male">Male</option>
          </Select>
        </div>
        {locales.length > 1 && (
          <div className="col-span-2 space-y-1.5">
            <label htmlFor="e-locale" className="block text-[13px] font-medium">Region</label>
            <Select id="e-locale" value={locale} onChange={(e) => setLocale(e.target.value)}>
              <option value="">All regions</option>
              {locales.map((l) => <option key={l} value={l}>{localeName(l)}</option>)}
            </Select>
          </div>
        )}
      </div>

      <div className="space-y-1.5">
        <div className="flex items-baseline justify-between gap-3">
          <p className="text-[13px] font-medium">Voice</p>
          <p className="truncate text-xs text-muted">Selected: <strong className="text-ink">{edgeVoiceLabel(settings.voice)}</strong></p>
        </div>
        {voices.isLoading ? <Spinner label="Loading voices…" /> : voices.error ? <ErrorNotice error={voices.error} /> : (
          <div role="radiogroup" aria-label="Voice" className="max-h-56 space-y-1 overflow-auto rounded-xl border border-line p-1 scroll-thin">
            {shown.map((v) => (
              <button key={v.id} type="button" role="radio" aria-checked={settings.voice === v.id} onClick={() => onChange({ voice: v.id })}
                className={clsx("flex w-full items-center justify-between gap-3 rounded-lg px-3 py-2 text-left text-[13px] transition-colors",
                  settings.voice === v.id ? "bg-accent/10 font-medium text-accent" : "hover:bg-raised")}>
                <span>{v.name}</span>
                <span className="text-xs font-normal text-muted">{v.gender} · {v.locale}</span>
              </button>
            ))}
            {shown.length === 0 && <p className="px-3 py-2 text-[13px] text-muted">No voice matches these filters.</p>}
          </div>
        )}
        <Preview settings={settings} />
      </div>

      <Slider label="Rate" value={settings.rate} min={-50} max={100} step={1} onChange={(v) => onChange({ rate: v })} format={(v) => signed(v, "%")} hint="Speaking speed." />
      <Slider label="Pitch" value={settings.pitch} min={-50} max={50} step={1} onChange={(v) => onChange({ pitch: v })} format={(v) => signed(v, " Hz")} />
      <Slider label="Volume" value={settings.volume} min={-50} max={50} step={1} onChange={(v) => onChange({ volume: v })} format={(v) => signed(v, "%")} />
      <Button size="sm" variant="ghost" onClick={() => onChange({ ...DEFAULT_EDGE, voice: defaultVoice })}><RotateCcw className="h-3.5 w-3.5" /> Reset to defaults</Button>
    </div>
  );
}

function ServiceStatus({ list }: { list: EdgeVoiceList | undefined }) {
  const engines = useEngines();
  const check = useCheckEdge();
  const connection = engines.data?.items?.find((e) => e.id === "edge-tts")?.availability.connection ?? "unknown";
  const info = { ok: ["ok", "Connected"], offline: ["warn", "No internet"], service_unavailable: ["warn", "Service unavailable"], unknown: ["neutral", "Not checked"] } as const;
  const [tone, label] = info[connection];
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between gap-3 text-[13px]">
        <span className="flex items-center gap-2">Speech service <Badge tone={tone}>{label}</Badge></span>
        <Button size="sm" busy={check.isPending} onClick={() => check.mutate()}>Check connection</Button>
      </div>
      {list && list.source !== "online" && list.error && (
        <p className="text-xs text-warn">{list.error.message} Showing {list.source === "cache" ? "the voice list saved earlier" : "a short built-in voice list"}.</p>
      )}
    </div>
  );
}

function Preview({ settings }: { settings: EdgeSettings }) {
  const qc = useQueryClient();
  const audio = useRef<HTMLAudioElement | null>(null);
  const objectUrl = useRef<string | null>(null);
  const [playing, setPlaying] = useState(false);

  const stop = () => {
    audio.current?.pause();
    audio.current = null;
    if (objectUrl.current) { URL.revokeObjectURL(objectUrl.current); objectUrl.current = null; }
    setPlaying(false);
  };
  const preview = useMutation({
    mutationFn: () => api.blob("/engines/edge-tts/preview", { engine_settings: settings }),
    onSuccess: (blob) => {
      stop();
      objectUrl.current = URL.createObjectURL(blob);
      const a = new Audio(objectUrl.current);
      a.onended = stop;
      audio.current = a;
      setPlaying(true);
      void Promise.resolve(a.play()).catch(stop);
    },
    onSettled: () => void qc.invalidateQueries({ queryKey: ["engines"] }),
  });
  // A new voice or setting invalidates what is playing and any earlier error.
  useEffect(() => { stop(); preview.reset(); }, [settings.voice, settings.rate, settings.pitch, settings.volume]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => stop, []);

  return (
    <div className="space-y-2">
      <Button size="sm" busy={preview.isPending} onClick={() => (playing ? stop() : preview.mutate())}>
        {playing ? <Square className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />} {playing ? "Stop preview" : "Preview voice"}
      </Button>
      <ErrorNotice error={preview.error} />
    </div>
  );
}
