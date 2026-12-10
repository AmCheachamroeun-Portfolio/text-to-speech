import { ApiError } from "@/api/client";
import type { AvailabilityState, EdgeSettings, EdgeVoice, EngineId, EnginesInfo, GenerationParams } from "@/api/types";

export const VOXCPM: EngineId = "voxcpm2";
export const EDGE: EngineId = "edge-tts";
export const ENGINE_NAME: Record<EngineId, string> = { voxcpm2: "VoxCPM2", "edge-tts": "Edge TTS" };

/** Shown until the backend has answered; the same words the backend sends. */
export const ENGINE_FALLBACK: Record<EngineId, { label: string; traits: string[] }> = {
  voxcpm2: { label: "VoxCPM2", traits: ["Local inference", "Personal voice cloning", "Requires local model installation"] },
  "edge-tts": { label: "Microsoft Edge TTS", traits: ["Online inference", "Predefined neural voices", "No local model installation", "Internet connection required"] },
};

export const DEFAULT_EDGE: EdgeSettings = { voice: "km-KH-PisethNeural", rate: 0, pitch: 0, volume: 0 };
export const defaultEdgeVoice = (language?: string) => (language === "en" ? "en-US-AriaNeural" : DEFAULT_EDGE.voice);

export const STATE_INFO: Record<AvailabilityState, { label: string; tone: "ok" | "warn" | "bad" | "neutral" }> = {
  available: { label: "Available", tone: "ok" },
  disabled: { label: "Off in Lite mode", tone: "neutral" },
  deps_missing: { label: "Not installed", tone: "neutral" },
  model_missing: { label: "Model not downloaded", tone: "warn" },
  init_failed: { label: "Failed to start", tone: "bad" },
  offline: { label: "No internet", tone: "warn" },
  service_unavailable: { label: "Service unavailable", tone: "warn" },
};

/** The only generation options that mean the same thing for every engine. Nothing else is sent to Edge TTS. */
export function sharedParams(p: GenerationParams) {
  return {
    use_pronunciation: p.use_pronunciation, pause_sentence_ms: p.pause_sentence_ms, pause_clause_ms: p.pause_clause_ms,
    pause_paragraph_ms: p.pause_paragraph_ms, output_format: p.output_format,
  };
}

/** Used only until the user has picked an engine once. */
export function pickDefaultEngine(info: EnginesInfo | undefined): EngineId {
  const voxcpm = info?.items?.find((e) => e.id === VOXCPM);
  if (info?.mode === "lite" || voxcpm?.availability.state === "disabled" || voxcpm?.availability.state === "deps_missing") return EDGE;
  return VOXCPM;
}

/** Display name for "km-KH-PisethNeural" → "Piseth (km-KH)". */
export function edgeVoiceLabel(id: string): string {
  const parts = id.split("-");
  const name = (parts[parts.length - 1] ?? id).replace(/(Multilingual)?Neural$/, "");
  return parts.length > 2 ? `${name} (${parts.slice(0, -1).join("-")})` : name;
}

function displayName(type: "language" | "region", code: string): string {
  try {
    return new Intl.DisplayNames(["en"], { type }).of(code) ?? code;
  } catch {
    return code;
  }
}
export const languageOf = (locale: string) => locale.split("-")[0] ?? locale;
export const languageName = (code: string) => displayName("language", code);
export function localeName(locale: string): string {
  const region = locale.split("-").slice(1).find((p) => /^([A-Z]{2}|\d{3})$/.test(p));
  const extra = locale.split("-").slice(1).filter((p) => p !== region);
  return `${region ? displayName("region", region) : locale}${extra.length ? ` · ${extra.join(" ")}` : ""}`;
}

/** Khmer and English first (what this app is mostly used for), then everything else by name. */
export function languagesOf(voices: EdgeVoice[]): { code: string; name: string; count: number }[] {
  const counts = new Map<string, number>();
  for (const v of voices) counts.set(languageOf(v.locale), (counts.get(languageOf(v.locale)) ?? 0) + 1);
  const rank = (code: string) => (code === "km" ? 0 : code === "en" ? 1 : 2);
  return [...counts].map(([code, count]) => ({ code, count, name: languageName(code) }))
    .sort((a, b) => rank(a.code) - rank(b.code) || a.name.localeCompare(b.name));
}

export function mixedVoices(error: unknown): { voices: string[] } | null {
  if (!(error instanceof ApiError) || error.code !== "mixed_voices") return null;
  const voices = error.details.voices;
  return { voices: Array.isArray(voices) ? voices.map(String) : [] };
}
