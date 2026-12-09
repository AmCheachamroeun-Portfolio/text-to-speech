import { create } from "zustand";
import { api } from "@/api/client";
import { ACTIVE_STATUSES, type JobSummary } from "@/api/types";

interface JobsState {
  jobs: JobSummary[];
  connected: boolean;
  /** Called whenever a job that was active becomes finished, so pages can refresh their data. */
  finishedListeners: Set<(job: JobSummary) => void>;
  setJobs: (jobs: JobSummary[]) => void;
  connect: () => () => void;
  cancel: (id: string) => Promise<void>;
  retry: (id: string) => Promise<void>;
  dismiss: (id: string) => Promise<void>;
  onFinished: (fn: (job: JobSummary) => void) => () => void;
}

export const useJobs = create<JobsState>((set, get) => ({
  jobs: [],
  connected: false,
  finishedListeners: new Set(),
  setJobs: (next) => {
    const prev = new Map(get().jobs.map((j) => [j.id, j]));
    for (const job of next) {
      const before = prev.get(job.id);
      if (before && ACTIVE_STATUSES.includes(before.status) && !ACTIVE_STATUSES.includes(job.status)) {
        get().finishedListeners.forEach((fn) => fn(job));
      }
    }
    set({ jobs: next });
  },
  connect: () => {
    let es: EventSource | null = null;
    let closed = false;
    let retry: ReturnType<typeof setTimeout> | undefined;
    const open = () => {
      if (closed) return;
      es = new EventSource("/api/jobs/stream");
      es.onopen = () => set({ connected: true });
      es.onmessage = (ev: MessageEvent<string>) => {
        try {
          get().setJobs(JSON.parse(ev.data) as JobSummary[]);
        } catch {
          /* ignore malformed frame */
        }
      };
      es.onerror = () => {
        set({ connected: false });
        es?.close();
        if (!closed) retry = setTimeout(open, 2000);
      };
    };
    open();
    return () => {
      closed = true;
      if (retry) clearTimeout(retry);
      es?.close();
    };
  },
  cancel: async (id) => {
    await api.post(`/jobs/${id}/cancel`);
  },
  retry: async (id) => {
    await api.post(`/jobs/${id}/retry`);
  },
  dismiss: async (id) => {
    await api.del(`/jobs/${id}`, false);
    set({ jobs: get().jobs.filter((j) => j.id !== id) });
  },
  onFinished: (fn) => {
    get().finishedListeners.add(fn);
    return () => {
      get().finishedListeners.delete(fn);
    };
  },
}));

export const isActive = (j: JobSummary) => ACTIVE_STATUSES.includes(j.status);
