import clsx from "clsx";
import { Cloud, Cpu } from "lucide-react";
import { useEngines } from "@/api/queries";
import type { EngineId } from "@/api/types";
import { EDGE, ENGINE_FALLBACK, STATE_INFO, VOXCPM } from "@/lib/engines";
import { Badge } from "./ui";

/** Two independent generation modes in one app. Choosing one never changes or deletes the other's settings or audio. */
export function EngineSelector({ value, onChange, disabled, className }: { value: EngineId; onChange: (engine: EngineId) => void; disabled?: boolean; className?: string }) {
  const { data } = useEngines();
  return (
    <div role="radiogroup" aria-label="Speech engine" className={clsx("grid grid-cols-1 gap-3 sm:grid-cols-2", className)}>
      {([VOXCPM, EDGE] as const).map((id) => {
        const info = data?.items?.find((e) => e.id === id);
        const { label, traits } = info ?? ENGINE_FALLBACK[id];
        const state = info ? STATE_INFO[info.availability.state] : null;
        const checked = value === id;
        const Icon = id === VOXCPM ? Cpu : Cloud;
        return (
          <button key={id} type="button" role="radio" aria-checked={checked} aria-label={label} disabled={disabled}
            onClick={() => { if (!checked) onChange(id); }}
            className={clsx("rounded-2xl border bg-surface p-4 text-left transition-colors disabled:cursor-not-allowed disabled:opacity-60",
              checked ? "border-accent shadow-card ring-1 ring-accent" : "border-line hover:bg-raised")}>
            <span className="flex items-center justify-between gap-2">
              <span className="flex items-center gap-2 text-[14px] font-semibold"><Icon className={clsx("h-4 w-4", checked ? "text-accent" : "text-muted")} aria-hidden /> {label}</span>
              {state && <Badge tone={state.tone}>{state.label}</Badge>}
            </span>
            <span className="mt-1.5 block text-xs leading-relaxed text-muted">{traits.join(" · ")}</span>
          </button>
        );
      })}
    </div>
  );
}
