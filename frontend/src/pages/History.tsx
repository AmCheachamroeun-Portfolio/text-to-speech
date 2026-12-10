import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Search, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, errorMessage } from "@/api/client";
import { keys } from "@/api/queries";
import type { HistoryItem } from "@/api/types";
import { GenerationResult } from "@/components/GenerationResult";
import { Badge, Button, Card, ConfirmDialog, EmptyState, ErrorNotice, PageHeader, Select, Spinner, TextInput } from "@/components/ui";
import { EDGE, ENGINE_NAME } from "@/lib/engines";
import { formatDuration, hasKhmer, relativeTime } from "@/lib/format";
import { useUi } from "@/store/ui";

const PAGE = 20;

export function HistoryPage() {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [type, setType] = useState("");
  const [offset, setOffset] = useState(0);
  const [openId, setOpenId] = useState<string | null>(null);
  const [toDelete, setToDelete] = useState<HistoryItem | null>(null);
  const qc = useQueryClient();
  const toast = useUi((s) => s.toast);

  const params = new URLSearchParams({ limit: String(PAGE), offset: String(offset) });
  if (q.trim()) params.set("q", q.trim());
  if (status) params.set("status", status);
  if (type) params.set("kind", type);
  const query = useQuery({ queryKey: [...keys.history, q, status, type, offset], queryFn: () => api.get<{ items: HistoryItem[]; total: number }>(`/history?${params}`), placeholderData: (prev) => prev });

  const del = useMutation({
    mutationFn: (it: HistoryItem) => api.del(it.type === "scenes" ? `/projects/${it.id}` : `/generations/${it.id}`),
    onSuccess: () => { setToDelete(null); void qc.invalidateQueries({ queryKey: keys.history }); toast({ kind: "success", title: "Deleted" }); },
    onError: (e) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); },
  });

  const total = query.data?.total ?? 0;
  const reset = () => setOffset(0);
  return (
    <>
      <PageHeader title="History" description="Everything you have generated, kept on this computer." />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="relative w-72"><Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-faint" /><TextInput aria-label="Search history" className="!pl-9" placeholder="Search title or text" value={q} onChange={(e) => { setQ(e.target.value); reset(); }} /></div>
        <Select aria-label="Status" className="!w-40" value={status} onChange={(e) => { setStatus(e.target.value); reset(); }}><option value="">Any status</option><option value="completed">Completed</option><option value="failed">Failed</option><option value="cancelled">Cancelled</option><option value="interrupted">Interrupted</option></Select>
        <Select aria-label="Type" className="!w-40" value={type} onChange={(e) => { setType(e.target.value); reset(); }}><option value="">All types</option><option value="tts">Text to speech</option><option value="sample">Voice tests</option><option value="scenes">Batch projects</option></Select>
      </div>
      {query.isLoading ? <Spinner /> : query.error ? <ErrorNotice error={query.error} /> : !query.data || query.data.items.length === 0 ? (
        <EmptyState title={q || status || type ? "Nothing matches these filters" : "No history yet"} action={!q && !status && !type ? <Link to="/studio"><Button variant="primary">Generate speech</Button></Link> : undefined}>Generated audio will be listed here.</EmptyState>
      ) : (
        <div className="space-y-2">
          {query.data.items.map((it) => (
            <div key={`${it.type}-${it.id}`} className="rounded-2xl border border-line bg-surface shadow-card">
              <div className="flex items-center gap-4 p-4">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2"><p className="truncate text-[14px] font-medium">{it.title}</p>
                    {it.status !== "completed" && <Badge tone={it.status === "failed" ? "bad" : "warn"}>{it.status}</Badge>}
                    <Badge>{it.type === "scenes" ? "Project" : it.type === "sample" ? "Voice test" : it.mode?.replace("_", " ") ?? "tts"}</Badge>{it.profile_name && <Badge tone="accent">{it.profile_name}</Badge>}
                    {it.engine && <Badge title={it.voice_label ?? undefined}>{ENGINE_NAME[it.engine]}{it.engine === EDGE && it.voice_label ? ` · ${it.voice_label}` : ""}</Badge>}</div>
                  <p className={`mt-0.5 truncate text-[13px] text-muted ${hasKhmer(it.preview) ? "khmer" : ""}`}>{it.preview}</p>
                </div>
                <span className="w-16 text-right text-xs tabular-nums text-muted">{formatDuration(it.duration_s)}</span>
                <span className="w-24 text-right text-xs text-muted">{relativeTime(it.created_at)}</span>
                {it.type === "scenes" ? <Link to={`/batch/${it.id}`}><Button size="sm">Open</Button></Link> : <Button size="sm" onClick={() => setOpenId(openId === it.id ? null : it.id)}>{openId === it.id ? "Close" : "Open"}</Button>}
                <button aria-label={`Delete ${it.title}`} className="rounded p-1.5 text-muted hover:bg-raised hover:text-bad" onClick={() => setToDelete(it)}><Trash2 className="h-4 w-4" /></button>
              </div>
              {it.error && <p className="px-4 pb-3 text-[13px] text-bad">{it.error}</p>}
              {openId === it.id && it.type !== "scenes" && <div className="border-t border-line p-4"><GenerationResult id={it.id} /></div>}
            </div>
          ))}
          <div className="flex items-center justify-between pt-2 text-[13px] text-muted">
            <span>{offset + 1}–{Math.min(offset + PAGE, total)} of {total}</span>
            <div className="flex gap-2"><Button size="sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</Button><Button size="sm" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>Next</Button></div>
          </div>
        </div>
      )}
      <Card pad className="mt-8"><p className="text-[13px] text-muted">Exports you made are kept in the exports folder and are never removed from here.</p></Card>
      <ConfirmDialog open={!!toDelete} title="Delete this item?" confirmLabel="Delete" busy={del.isPending} onCancel={() => setToDelete(null)} onConfirm={() => toDelete && del.mutate(toDelete)}
        body={<>“{toDelete?.title}” and its audio will be permanently deleted from this computer. Exported copies are not affected.</>} />
    </>
  );
}
