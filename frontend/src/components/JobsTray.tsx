import { ChevronDown, ChevronUp, RotateCcw, X } from "lucide-react";
import { useState } from "react";
import { errorMessage } from "@/api/client";
import { isActive, useJobs } from "@/store/jobs";
import { useUi } from "@/store/ui";
import { formatDuration } from "@/lib/format";
import { Badge, Button, Progress } from "./ui";

const STATUS_TONE = { completed: "ok", failed: "bad", cancelled: "neutral", interrupted: "warn" } as const;

export function JobsTray() {
  const jobs = useJobs((s) => s.jobs);
  const { cancel, retry, dismiss } = useJobs.getState();
  const toast = useUi((s) => s.toast);
  const [open, setOpen] = useState(true);
  const visible = jobs.filter((j) => isActive(j) || Date.now() - new Date(j.finished_at ?? j.created_at).getTime() < 10 * 60_000).slice(0, 6);
  if (visible.length === 0) return null;
  const activeCount = visible.filter(isActive).length;

  const run = async (fn: () => Promise<void>) => {
    try { await fn(); } catch (e) { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); }
  };

  return (
    <aside aria-label="Background jobs" className="fixed bottom-4 right-4 z-40 w-[340px] rounded-2xl border border-line bg-surface shadow-pop">
      <button onClick={() => setOpen(!open)} className="flex w-full items-center justify-between px-4 py-3 text-left" aria-expanded={open}>
        <span className="text-[13px] font-semibold">Jobs {activeCount > 0 && <span className="ml-1 text-accent">{activeCount} running</span>}</span>
        {open ? <ChevronDown className="h-4 w-4 text-muted" /> : <ChevronUp className="h-4 w-4 text-muted" />}
      </button>
      {open && (
        <ul className="max-h-80 space-y-3 overflow-auto border-t border-line px-4 py-3 scroll-thin">
          {visible.map((j) => (
            <li key={j.id} className="space-y-1.5">
              <div className="flex items-start justify-between gap-2">
                <p className="min-w-0 truncate text-[13px] font-medium" title={j.title}>{j.title || j.kind}</p>
                {isActive(j) ? (
                  <Button size="sm" variant="ghost" onClick={() => void run(() => cancel(j.id))} aria-label={`Cancel ${j.title}`}>Cancel</Button>
                ) : (
                  <div className="flex shrink-0 items-center gap-1">
                    <Badge tone={STATUS_TONE[j.status as keyof typeof STATUS_TONE] ?? "neutral"}>{j.status}</Badge>
                    {j.status !== "completed" && (
                      <button className="rounded p-1 text-muted hover:bg-raised" aria-label="Retry job" onClick={() => void run(() => retry(j.id))}><RotateCcw className="h-3.5 w-3.5" /></button>
                    )}
                    <button className="rounded p-1 text-muted hover:bg-raised" aria-label="Dismiss job" onClick={() => void run(() => dismiss(j.id))}><X className="h-3.5 w-3.5" /></button>
                  </div>
                )}
              </div>
              {isActive(j) && <Progress value={j.determinate ? j.progress : null} label={j.stage_label} />}
              <p className="text-xs text-muted">
                {j.error ?? j.stage_label}
                {j.elapsed_s != null && !isActive(j) && ` · ${formatDuration(j.elapsed_s)}`}
              </p>
              {j.error_hint && <p className="text-xs text-muted">{j.error_hint}</p>}
            </li>
          ))}
        </ul>
      )}
    </aside>
  );
}
