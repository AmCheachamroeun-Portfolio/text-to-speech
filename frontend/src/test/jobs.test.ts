import { beforeEach, describe, expect, it, vi } from "vitest";
import type { JobSummary } from "@/api/types";
import { isActive, useJobs } from "@/store/jobs";

const job = (over: Partial<JobSummary>): JobSummary => ({ id: "job-1", kind: "tts", status: "queued", ...over }) as JobSummary;

describe("jobs store", () => {
  beforeEach(() => useJobs.setState({ jobs: [], finishedListeners: new Set() }));

  it("treats queued and running states as active, finished states as not", () => {
    for (const s of ["queued", "preparing", "loading_model", "generating", "processing_audio"] as const) expect(isActive(job({ status: s }))).toBe(true);
    for (const s of ["completed", "failed", "cancelled", "interrupted"] as const) expect(isActive(job({ status: s }))).toBe(false);
  });

  it("notifies listeners exactly once when an active job finishes", () => {
    const fn = vi.fn();
    useJobs.getState().onFinished(fn);
    useJobs.getState().setJobs([job({ status: "generating" })]);
    expect(fn).not.toHaveBeenCalled();
    useJobs.getState().setJobs([job({ status: "completed" })]);
    expect(fn).toHaveBeenCalledTimes(1);
    useJobs.getState().setJobs([job({ status: "completed" })]);
    expect(fn).toHaveBeenCalledTimes(1);
  });

  it("does not notify for jobs first seen already finished", () => {
    const fn = vi.fn();
    useJobs.getState().onFinished(fn);
    useJobs.getState().setJobs([job({ status: "failed" })]);
    expect(fn).not.toHaveBeenCalled();
  });

  it("unsubscribes listeners", () => {
    const fn = vi.fn();
    const off = useJobs.getState().onFinished(fn);
    off();
    useJobs.getState().setJobs([job({ status: "generating" })]);
    useJobs.getState().setJobs([job({ status: "completed" })]);
    expect(fn).not.toHaveBeenCalled();
  });
});
