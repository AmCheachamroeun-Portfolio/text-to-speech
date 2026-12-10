import type { NarrationEntry, PhraseState, Project, PronunciationHint } from "@/api/types";

/** Editable copy of a phrase. `key` identifies it in the browser before the server has given it an id. */
export interface DraftPhrase {
  id: string | null; key: string; text: string; caption_text: string; engine_text: string; pronunciation: PronunciationHint[];
  pause_after_ms: number | null; style_instruction: string; seed: number | null; trim_start_ms: number; trim_end_ms: number;
}
export interface DraftScene { id: string | null; key: string; title: string; scene_key: string; pause_after_ms: number | null; phrases: DraftPhrase[] }

let counter = 0;
export const newKey = (): string => `k${Date.now().toString(36)}${(counter++).toString(36)}`;

export function toDrafts(project: Pick<Project, "scenes">): DraftScene[] {
  return project.scenes.map((s) => ({
    id: s.id, key: s.id, title: s.title, scene_key: s.scene_key, pause_after_ms: s.pause_after_ms,
    phrases: s.phrases.map((p) => ({
      id: p.id, key: p.id, text: p.text, caption_text: p.caption_text ?? "", engine_text: p.engine_text ?? "", pronunciation: p.pronunciation,
      pause_after_ms: p.pause_after_ms, style_instruction: p.style_instruction, seed: p.seed, trim_start_ms: p.trim_start_ms, trim_end_ms: p.trim_end_ms,
    })),
  }));
}

/** Body of PUT /narration/projects/:id/structure. Empty caption / override strings mean "not set". */
export function toPayload(drafts: DraftScene[]) {
  return {
    scenes: drafts.map((s) => ({
      id: s.id, client_key: s.key, title: s.title, scene_key: s.scene_key.trim(), pause_after_ms: s.pause_after_ms,
      phrases: s.phrases.map((p) => ({
        id: p.id, client_key: p.key, text: p.text, caption_text: p.caption_text.trim() ? p.caption_text : null,
        engine_text: p.engine_text.trim() ? p.engine_text : null, pronunciation: p.pronunciation, pause_after_ms: p.pause_after_ms,
        style_instruction: p.style_instruction, seed: p.seed, trim_start_ms: p.trim_start_ms, trim_end_ms: p.trim_end_ms,
      })),
    })),
  };
}

/** What the user has typed, ignoring ids (so adopting server ids does not count as an edit). */
export function contentSignature(drafts: DraftScene[]): string {
  return JSON.stringify(toPayload(drafts).scenes.map((s) => [s.title, s.scene_key, s.pause_after_ms, s.phrases.map((p) => [
    p.text, p.caption_text, p.engine_text, p.pronunciation, p.pause_after_ms, p.style_instruction, p.seed, p.trim_start_ms, p.trim_end_ms])]));
}

/** Give server ids to drafts created in the browser (matched by key, so concurrent edits cannot confuse them). */
export function adoptIds(drafts: DraftScene[], idMap: Record<string, string>): DraftScene[] {
  return drafts.map((s) => ({
    ...s, id: s.id ?? idMap[s.key] ?? null,
    phrases: s.phrases.map((p) => ({ ...p, id: p.id ?? idMap[p.key] ?? null })),
  }));
}

export const STATE_LABEL: Record<PhraseState, string> = {
  empty: "Empty", pending: "Not generated", queued: "Waiting", generating: "Generating", ready: "Ready", outdated: "Needs update", failed: "Failed",
};
export const STATE_TONE: Record<PhraseState, "neutral" | "ok" | "warn" | "bad" | "accent"> = {
  empty: "neutral", pending: "neutral", queued: "accent", generating: "accent", ready: "ok", outdated: "warn", failed: "bad",
};

export function formatMs(ms: number | null | undefined): string {
  if (ms == null || !Number.isFinite(ms)) return "–";
  const t = Math.max(0, Math.round(ms));
  const m = Math.floor(t / 60000);
  const s = Math.floor((t % 60000) / 1000);
  return `${m}:${String(s).padStart(2, "0")}.${String(t % 1000).padStart(3, "0")}`;
}

export function entryAt(entries: NarrationEntry[], ms: number): NarrationEntry | null {
  return entries.find((e) => ms >= e.start_ms && ms < e.end_ms) ?? null;
}

export const validExportId = (v: string): boolean => v.length > 0 && v.length <= 64 && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(v);
export const validSceneKey = (v: string): boolean => v === "" || /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(v);

export function suggestExportId(name: string): string {
  return name.normalize("NFKD").replace(/[^a-zA-Z0-9\s\p{P}\p{S}]/gu, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 64).replace(/-+$/, "") || "narration";
}

/** Scene ids used by more than one scene (TVS needs them unique). */
export function duplicateSceneKeys(drafts: DraftScene[]): string[] {
  const seen = new Map<string, number>();
  for (const s of drafts) if (s.scene_key.trim()) seen.set(s.scene_key.trim(), (seen.get(s.scene_key.trim()) ?? 0) + 1);
  return [...seen].filter(([, n]) => n > 1).map(([k]) => k);
}

export function moveItem<T>(items: T[], from: number, to: number): T[] {
  if (to < 0 || to >= items.length || from === to) return items;
  const next = [...items];
  const [it] = next.splice(from, 1);
  next.splice(to, 0, it!);
  return next;
}
