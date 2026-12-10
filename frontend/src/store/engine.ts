import { create } from "zustand";
import { useEngines } from "@/api/queries";
import type { EdgeSettings, EngineId, GenerationParams } from "@/api/types";
import { DEFAULT_EDGE, pickDefaultEngine } from "@/lib/engines";

/**
 * What is remembered about speech engines. Each engine's preferences are stored separately: choosing an engine, or
 * changing one engine's settings, never touches the other's.
 */
interface Prefs { engine: EngineId | null; edge: EdgeSettings }
interface EngineState extends Prefs {
  /** VoxCPM2 settings of the Text to Speech page, kept while you move around the app (defaults come from Settings). */
  voxcpm: GenerationParams | null;
  setEngine: (engine: EngineId) => void;
  setEdge: (patch: Partial<EdgeSettings>) => void;
  setVoxcpm: (params: GenerationParams) => void;
}

const KEY = "vcs-engine-prefs";

export function loadEnginePrefs(): Prefs {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? "{}") as Partial<Prefs>;
    const engine = raw.engine === "voxcpm2" || raw.engine === "edge-tts" ? raw.engine : null;
    const edge = { ...DEFAULT_EDGE };
    if (raw.edge) {
      if (typeof raw.edge.voice === "string") edge.voice = raw.edge.voice;
      for (const k of ["rate", "pitch", "volume"] as const) if (typeof raw.edge[k] === "number") edge[k] = raw.edge[k];
    }
    return { engine, edge };
  } catch {
    return { engine: null, edge: { ...DEFAULT_EDGE } };
  }
}

function save(prefs: Prefs): void {
  try { localStorage.setItem(KEY, JSON.stringify({ engine: prefs.engine, edge: prefs.edge })); } catch { /* storage unavailable */ }
}

export const useEnginePrefs = create<EngineState>((set, get) => ({
  ...loadEnginePrefs(),
  voxcpm: null,
  setEngine: (engine) => { set({ engine }); save(get()); },
  setEdge: (patch) => { set({ edge: { ...get().edge, ...patch } }); save(get()); },
  setVoxcpm: (voxcpm) => set({ voxcpm }),
}));

/** The engine new work uses: the remembered one, otherwise whatever this installation can run. */
export function useActiveEngine(): EngineId {
  const remembered = useEnginePrefs((s) => s.engine);
  const { data } = useEngines();
  return remembered ?? pickDefaultEngine(data);
}
