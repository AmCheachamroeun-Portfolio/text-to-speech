import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BatchPage } from "@/pages/Batch";

const base = {
  default_profile_id: null, params: {}, scene_pause_ms: 600, fps: 30, narration_file: "narration.wav", narration_duration_s: 22.499,
  narration_outdated: false, running: false, subtitle_cues_manual: null, created_at: "t", updated_at: "t",
  narration: { language: "mixed", export_id: "demo", phrase_pause_ms: 350, lead_silence_ms: 0, trail_silence_ms: 0, loudness_target_lufs: null, bit_depth: 24, audio_format: "wav", mp3_bitrate_kbps: 192, include_segment_files: false },
};
const scene = (id: string, text: string, status: string) => ({ id, order: 1, text, title: "", profile_id: null, style_instruction: "", audio_file: `scenes/${id}.wav`, duration_s: 3, status, error: null, pause_after_ms: null, segments: [], scene_key: "", phrases: [] });
const classic = { ...base, id: "proj_c", name: "tech-studio-demo-v3", kind: "scenes", scenes: [scene("s1", "Hello", "ready"), scene("s2", "World", "stale")] };
const narration = { ...base, id: "proj_n", name: "tech-studio-demo-v3 - narration", kind: "narration", phrase_stats: { total: 1, ready: 1 },
  scenes: [{ ...scene("n1", "", "empty"), audio_file: null, phrases: [{ id: "p001", text: "Hello", caption_text: null, engine_text: null, pronunciation: [], pause_after_ms: null, profile_id: null, style_instruction: "", seed: null, trim_start_ms: 0, trim_end_ms: 0, audio_file: "phrases/p001.wav", sample_rate: 24000, frames: 72000, engine_name: "voxcpm2", synthetic: false, generated_at: "t", generation_seconds: 1, peak_dbfs: -6, error: null, state: "ready" }] }] };

let posts: string[] = [];
beforeEach(() => {
  posts = [];
  vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
    const json = (b: unknown) => new Response(JSON.stringify(b), { status: 200, headers: { "Content-Type": "application/json" } });
    if (init?.method === "POST") posts.push(input);
    if (input.endsWith("/narration/projects/proj_c/convert")) return json({ ...narration, conversion: { source_name: "tech-studio-demo-v3", scenes: 2, ready: 1, outdated: 1, pending: 0, audio_copied: 2, regenerated: 0 } });
    if (input.endsWith("/narration/contract")) return json({ schema_version: "1.0.0", schema_sha256: "87c9aeb41f97ecda34a740c043af2d574eefe44dc9c1a3b7439bfa686dcfe275", source_commit: "5b412f6b60513aa3ed2712767f53c2f06bec172c", source_repository: "x", import_command: "x" });
    if (input.endsWith("/projects/proj_c")) return json(classic);
    if (input.endsWith("/projects/proj_n")) return json(narration);
    if (input.includes("/models")) return json({ installed: true, files: [], total_bytes: 0, model_id: "x", model_dir: "x", verification: null, downloading: false, runtime: null });
    return json({ items: [] });
  }));
});
afterEach(() => vi.unstubAllGlobals());

function Where() { const l = useLocation(); return <p data-testid="where">{l.pathname}{l.search}</p>; }

describe("Export for Tech Video Studio on a classic project", () => {
  it("is visible, explains that nothing is regenerated, converts and opens the new project's Export tab", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><MemoryRouter initialEntries={["/batch/proj_c"]}>
      <Routes><Route path="batch/:projectId" element={<BatchPage />} /></Routes><Where /></MemoryRouter></QueryClientProvider>);
    const open = await screen.findByRole("button", { name: /Export for Tech Video Studio/ });
    await userEvent.click(open);
    expect(await screen.findByText(/No audio is regenerated/)).toBeInTheDocument();
    expect(screen.getByText(/Some scenes are not up to date/)).toBeInTheDocument();       // honest about the stale scene
    await userEvent.click(screen.getByRole("button", { name: "Create narration project" }));
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/batch/proj_n?tab=export"));
    expect(posts.some((p) => p.endsWith("/narration/projects/proj_c/convert"))).toBe(true);
    expect(posts.some((p) => p.includes("/generate"))).toBe(false);                      // nothing was regenerated
  });
  it("keeps the legacy Remotion export reachable", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><MemoryRouter initialEntries={["/batch/proj_c"]}>
      <Routes><Route path="batch/:projectId" element={<BatchPage />} /></Routes></MemoryRouter></QueryClientProvider>);
    await userEvent.click(await screen.findByRole("tab", { name: "Export" }));
    expect(await screen.findByText(/Need the Tech Video Studio narration package/)).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /Export for Tech Video Studio/ }).length).toBe(2);
  });
});
