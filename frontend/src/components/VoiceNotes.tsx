import type { Project } from "@/api/types";
import { edgeVoiceLabel, EDGE, ENGINE_NAME, VOXCPM } from "@/lib/engines";
import { ConfirmDialog, Notice } from "./ui";

/** "Edge TTS · Piseth (km-KH)" — what a project will generate with right now. */
export function projectVoiceLine(project: Project): string {
  const engine = project.engine ?? VOXCPM;
  if (engine !== EDGE) return ENGINE_NAME[engine];
  const voice = project.engine_settings?.[EDGE]?.voice;
  return typeof voice === "string" ? `${ENGINE_NAME[EDGE]} · ${edgeVoiceLabel(voice)}` : ENGINE_NAME[EDGE];
}

/** Shown next to an online project's voice, where its Generate buttons are. */
export function OnlineNote({ project }: { project: Project }) {
  return (project.engine ?? VOXCPM) === EDGE ? <span> · your script is sent to Microsoft</span> : null;
}

export function DifferentVoiceNotice({ count, unit }: { count: number; unit: "phrase" | "scene" }) {
  if (count === 0) return null;
  return (
    <Notice tone="warn" title={`${count} ${unit}${count > 1 ? "s were" : " was"} recorded with a different voice`}>
      The recordings are kept and still play. Generate the outdated {unit}s to use the current voice everywhere, or switch back to the earlier voice.
    </Notice>
  );
}

export function MixVoicesDialog({ voices, current, unit, onCancel, onConfirm }: { voices: string[] | null; current: string; unit: "phrase" | "scene"; onCancel: () => void; onConfirm: () => void }) {
  return (
    <ConfirmDialog open={!!voices} title="Mix different voices?" confirmLabel="Generate anyway" onCancel={onCancel} onConfirm={onConfirm}
      body={<>Other {unit}s in this project were recorded with {voices?.join(", ") || "another voice"}. Generating only these with {current} would put two voices in one narration.
        To keep one voice, cancel and generate all outdated {unit}s instead.</>} />
  );
}
