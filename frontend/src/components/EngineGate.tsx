import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { keys, useEngines } from "@/api/queries";
import type { EngineId } from "@/api/types";
import { VOXCPM } from "@/lib/engines";
import { ModelGate } from "./ModelGate";
import { Button, Notice } from "./ui";

/** Says up-front why the selected engine cannot generate. Only ever talks about the selected engine. */
export function EngineGate({ engine, className }: { engine: EngineId; className?: string }) {
  if (engine === VOXCPM) return <div className={className}><ModelGate /></div>;
  return <EdgeGate className={className} />;
}

export function useCheckEdge() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post("/engines/edge-tts/check"),
    onSettled: () => { void qc.invalidateQueries({ queryKey: keys.engines }); void qc.invalidateQueries({ queryKey: ["edge-voices"] }); },
  });
}

function EdgeGate({ className }: { className?: string }) {
  const { data } = useEngines();
  const check = useCheckEdge();
  const a = data?.items?.find((e) => e.id === "edge-tts")?.availability;
  if (!a || a.state === "available") return null;
  const title = a.state === "deps_missing" ? "Edge TTS is not installed" : a.state === "offline" ? "No internet connection" : "The Edge speech service is not reachable";
  return (
    <div className={className}>
      <Notice tone="warn" title={title}>
        <p>{a.message}</p>
        {a.hint && <p className="mt-0.5">{a.hint}</p>}
        {a.state !== "deps_missing" && <Button size="sm" className="mt-2" busy={check.isPending} onClick={() => check.mutate()}>Check again</Button>}
      </Notice>
    </div>
  );
}
