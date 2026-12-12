import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Project } from "@/api/types";
import { NarrationWorkspace } from "@/pages/NarrationWorkspace";

const phrase = (id: string, text: string, state: string, extra: object = {}) => ({
  id, text, caption_text: null, engine_text: null, pronunciation: [], pause_after_ms: null, profile_id: null, style_instruction: "", seed: null,
  trim_start_ms: 0, trim_end_ms: 0, audio_file: state === "pending" ? null : `phrases/${id}.wav`, sample_rate: 24000, frames: 48000, engine_name: "voxcpm2",
  synthetic: false, generated_at: "t", generation_seconds: 1, peak_dbfs: -6, error: null, state, ...extra,
});
const project = (): Project => ({
  id: "proj_1", name: "CSR vs SSR", kind: "narration", default_profile_id: null, params: {} as Project["params"], scene_pause_ms: 600, fps: 30,
  narration_file: null, narration_duration_s: null, narration_outdated: false, running: false, subtitle_cues_manual: null,
  narration: { language: "en", export_id: "csr-vs-ssr", phrase_pause_ms: 350, lead_silence_ms: 0, trail_silence_ms: 0, loudness_target_lufs: null, bit_depth: 24, audio_format: "wav", mp3_bitrate_kbps: 192, include_segment_files: false },
  phrase_stats: { total: 2, ready: 1, pending: 1 }, created_at: "t", updated_at: "t",
  scenes: [{ id: "scn_1", order: 1, text: "", title: "Hook", profile_id: null, style_instruction: "", audio_file: null, duration_s: null, status: "empty", error: null, pause_after_ms: null, segments: [], scene_key: "hook",
    phrases: [phrase("p001", "Why is it slow?", "ready") as never, phrase("p002", "Let us find out.", "pending") as never] }],
});

let puts: unknown[] = [];
let comparisons: unknown[] = [];
beforeEach(() => {
  puts = [];
  comparisons = [];
  vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
    const json = (b: unknown) => new Response(JSON.stringify(b), { status: 200, headers: { "Content-Type": "application/json" } });
    if (input.includes("/narration/projects/proj_1/structure") && init?.method === "PUT") { puts.push(JSON.parse(String(init.body))); return json({ ...project(), id_map: {} }); }
    if (input.endsWith("/narration/contract")) return json({ schema_version: "1.0.0", schema_sha256: "schema-sha256", source_commit: "source-commit" });
    if (input.endsWith("/audio-enhancement/engines")) return json({ ffmpeg: null, deepfilternet: "Install the local CLI", rnnoise: null });
    if (input.endsWith("/enhancement") && init?.method === "POST") {
      comparisons.push(JSON.parse(String(init.body)));
      const metrics = { frames: 48000, sample_rate: 48000, channels: 1, quiet_dbfs: -40, peak_dbfs: -3, lufs: -19 };
      return json({ id: "compare-id", original: metrics, enhanced: metrics });
    }
    if (input.endsWith("/projects/proj_1")) return json(project());
    if (input.includes("/models")) return json({ installed: true, files: [], total_bytes: 0, model_id: "x", model_dir: "x", verification: null, downloading: false, runtime: null });
    return json({ items: [] });
  }));
});
afterEach(() => vi.unstubAllGlobals());

function renderIt() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><MemoryRouter><NarrationWorkspace projectId="proj_1" /></MemoryRouter></QueryClientProvider>);
}

describe("NarrationWorkspace", () => {
  it("shows every phrase with an honest state and ids", async () => {
    renderIt();
    expect(await screen.findByDisplayValue("Why is it slow?")).toBeInTheDocument();
    expect(screen.getByDisplayValue("Let us find out.")).toBeInTheDocument();
    expect(screen.getByText("p001")).toBeInTheDocument();
    expect(screen.getAllByText("Ready").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Not generated").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: /Generate 1 phrase/ })).toBeEnabled();
  });
  it("previews enhancement without saving and clears the comparison when reset", async () => {
    renderIt();
    await userEvent.click(await screen.findByRole("tab", { name: "Export" }));
    await userEvent.click(screen.getByText("Audio Enhancement"));
    const preset = screen.getByLabelText("Noise reduction");
    expect(preset).toHaveValue("off");
    await userEvent.selectOptions(preset, "strong");
    expect(await screen.findByText("Strong reduction can distort speech")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Noise reduction engine"), "rnnoise");
    expect(screen.getByText("RNNoise processes 48 kHz audio locally.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Create comparison" }));
    expect(await screen.findByLabelText("Original audio")).toHaveAttribute("src", expect.stringContaining("/compare-id/original"));
    expect(screen.getByLabelText("Enhanced audio")).toHaveAttribute("src", expect.stringContaining("/compare-id/enhanced"));
    expect(comparisons).toEqual([{ engine: "rnnoise", preset: "strong", voice_eq: false, loudness_target_lufs: null,
      peak_limiter: false, gentle_voice_limits: false }]);
    await userEvent.click(screen.getByRole("button", { name: "Reset enhancement" }));
    expect(preset).toHaveValue("off");
    expect(screen.queryByLabelText("Enhanced audio")).toBeNull();
    expect(puts).toEqual([]);
    await userEvent.click(screen.getByRole("switch", { name: /Normalise loudness/ }));
    await userEvent.click(screen.getByRole("switch", { name: /Gently limit peaks/ }));
    await userEvent.click(screen.getByRole("switch", { name: /Use gentle voice limits/ }));
    await userEvent.selectOptions(preset, "gentle");
    await userEvent.click(screen.getByRole("button", { name: "Create comparison" }));
    await waitFor(() => expect(comparisons.at(-1)).toMatchObject({ peak_limiter: true, gentle_voice_limits: true }));
  });
  it("marks an edited phrase as needing an update and autosaves with its id", async () => {
    renderIt();
    const box = await screen.findByDisplayValue("Why is it slow?");
    await userEvent.type(box, "!");
    expect(await screen.findByText("Needs update")).toBeInTheDocument();
    await waitFor(() => expect(puts.length).toBe(1), { timeout: 4000 });
    const body = puts[0] as { scenes: { id: string; phrases: { id: string; text: string }[] }[] };
    expect(body.scenes[0]!.id).toBe("scn_1");
    expect(body.scenes[0]!.phrases[0]).toMatchObject({ id: "p001", text: "Why is it slow?!" });
  });
  it("adds a phrase locally without an id until the server assigns one", async () => {
    renderIt();
    await screen.findByDisplayValue("Why is it slow?");
    await userEvent.click(screen.getByRole("button", { name: /Add phrase/ }));
    expect(screen.getByText("new")).toBeInTheDocument();
  });
  it("blocks nothing silently: duplicate scene ids are called out", async () => {
    renderIt();
    await screen.findByDisplayValue("Why is it slow?");
    await userEvent.click(screen.getByRole("button", { name: /Add scene/ }));
    const ids = screen.getAllByLabelText(/Scene \d+ id/);
    await userEvent.type(ids[1]!, "hook");
    expect(await screen.findByText("Scene ids must be unique")).toBeInTheDocument();
  });
});
