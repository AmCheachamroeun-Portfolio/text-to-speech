import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AvailabilityState, EngineId, EnginesInfo, Project } from "@/api/types";
import { OnlineNote } from "@/components/VoiceNotes";
import { pickDefaultEngine } from "@/lib/engines";
import { BatchPage } from "@/pages/Batch";
import { DashboardPage } from "@/pages/Dashboard";
import { NarrationWorkspace } from "@/pages/NarrationWorkspace";
import { StudioPage } from "@/pages/Studio";
import { loadEnginePrefs, useEnginePrefs } from "@/store/engine";
import { DEFAULT_EDGE } from "@/lib/engines";
import { useJobs } from "@/store/jobs";

// ------------------------------------------------------------------ a small stand-in backend
interface State { voxcpm: AvailabilityState; edge: AvailabilityState; mode: EnginesInfo["mode"] }
let state: State;
let sent: { method: string; path: string; body: Record<string, unknown> | null }[];
let project: Project;
let responses: Record<string, () => Response>;

const json = (b: unknown, status = 200) => new Response(JSON.stringify(b), { status, headers: { "Content-Type": "application/json" } });

const engines = (): EnginesInfo => {
  const availability = (s: AvailabilityState) => ({ state: s, message: `state:${s}`, hint: null, connection: s === "offline" ? "offline" as const : "unknown" as const, checked_at: null });
  const caps = { voice_cloning: false, builtin_voices: false, rate_pitch_volume: false, needs_internet: false, needs_model: false, voice_preview: false };
  return { mode: state.mode, items: [
    { id: "voxcpm2", label: "VoxCPM2", summary: "", traits: ["Local inference", "Personal voice cloning", "Requires local model installation"], capabilities: caps, availability: availability(state.voxcpm) },
    { id: "edge-tts", label: "Microsoft Edge TTS", summary: "", traits: ["Online inference", "Predefined neural voices", "No local model installation", "Internet connection required"], capabilities: caps, availability: availability(state.edge) },
  ] };
};
const VOICES = { source: "online", fetched_at: "t", error: null, voices: [
  { id: "km-KH-PisethNeural", name: "Piseth", gender: "Male", locale: "km-KH" },
  { id: "km-KH-SreymomNeural", name: "Sreymom", gender: "Female", locale: "km-KH" },
  { id: "en-US-AriaNeural", name: "Aria", gender: "Female", locale: "en-US" },
  { id: "en-GB-RyanNeural", name: "Ryan", gender: "Male", locale: "en-GB" },
] };

const phrase = (id: string, text: string, extra: object = {}) => ({
  id, text, caption_text: null, engine_text: null, pronunciation: [], pause_after_ms: null, profile_id: null, style_instruction: "", seed: null,
  trim_start_ms: 0, trim_end_ms: 0, audio_file: `phrases/${id}.wav`, sample_rate: 24000, frames: 48000, engine_name: "edge-tts",
  synthetic: false, generated_at: "t", generation_seconds: 1, peak_dbfs: -6, error: null, state: "ready", ...extra,
});
const narrationProject = (engine: EngineId, extra: object[] = []): Project => ({
  id: "proj_1", name: "Demo", kind: "narration", engine, engine_settings: engine === "edge-tts" ? { "edge-tts": { voice: "km-KH-SreymomNeural", rate: 5, pitch: 0, volume: 0 } } : {},
  default_profile_id: null, params: { mode: "standard", output_format: "wav", pause_sentence_ms: 250, pause_clause_ms: 120, pause_paragraph_ms: 450, use_pronunciation: true } as Project["params"],
  scene_pause_ms: 600, fps: 30, narration_file: null, narration_duration_s: null, narration_outdated: false, running: false, subtitle_cues_manual: null,
  narration: { language: "mixed", export_id: "demo", phrase_pause_ms: 350, lead_silence_ms: 0, trail_silence_ms: 0, loudness_target_lufs: null, bit_depth: 24, audio_format: "wav", mp3_bitrate_kbps: 192, include_segment_files: false },
  phrase_stats: { total: 2, ready: 1, outdated: 1 }, created_at: "t", updated_at: "t",
  scenes: [{ id: "scn_1", order: 1, text: "", title: "Hook", profile_id: null, style_instruction: "", audio_file: null, duration_s: null, status: "empty", error: null, pause_after_ms: null, segments: [], scene_key: "hook",
    phrases: [phrase("p001", "First phrase here.", extra[0]) as never, phrase("p002", "Second phrase here.", extra[1]) as never] }],
});

beforeEach(() => {
  state = { voxcpm: "available", edge: "available", mode: "auto" };
  sent = [];
  responses = {};
  project = narrationProject("edge-tts");
  localStorage.clear();
  useEnginePrefs.setState({ engine: null, edge: { ...DEFAULT_EDGE }, voxcpm: null });
  useJobs.setState({ jobs: [] });
  vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
    const path = input.replace("/api", "");
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? JSON.parse(init.body) as Record<string, unknown> : null;
    sent.push({ method, path, body });
    const custom = responses[`${method} ${path}`];
    if (custom) return custom();
    if (path === "/narration/contract") return json({ schema_version: "1.0.0", schema_sha256: "0".repeat(64), source_commit: "0".repeat(40), source_repository: "x" });
    if (path === "/engines") return json(engines());
    if (path.startsWith("/engines/edge-tts/voices")) return json(VOICES);
    if (path === "/engines/edge-tts/preview") return new Response(new Uint8Array([1, 2, 3]), { status: 200, headers: { "Content-Type": "audio/mpeg" } });
    if (path === "/models") return json({ installed: { installed: state.voxcpm !== "model_missing" }, runtime: { error: null }, verification: {} });
    if (path === "/profiles") return json({ items: [{ id: "prof_1", name: "My own voice", references: [{ id: "r1", transcript: "x", duration_s: 5 }], consent_confirmed: true, active_reference_id: "r1", has_transcript: true }], default_profile_id: null, problems: [] });
    if (path === "/settings") return json({ settings: { generation: {}, default_profile_id: null } });
    if (path === "/training/checkpoints") return json({ items: [{ name: "my-lora" }] });
    if (path === "/tts/estimate") return json({ estimated_seconds: 3 });
    if (path === "/tts/segments") return json({ count: 1 });
    if (path === "/tts" && method === "POST") return json({ generation: { id: "gen_1" }, job: { id: "job_1" } });
    if (path === "/projects/proj_1" && method === "GET") return json(project);
    if (path === "/projects/proj_1" && method === "PATCH") {
      project = { ...project, ...(body?.engine ? { engine: body.engine as EngineId } : {}) };
      if (body?.engine_settings) project = { ...project, engine_settings: { "edge-tts": body.engine_settings as Record<string, unknown> } };
      return json(project);
    }
    if (path === "/projects" && method === "GET") return json({ items: [], problems: [] });
    if (path === "/projects" && method === "POST") return json({ ...project, id: "proj_1" });
    return json({ items: [] });
  }));
});
afterEach(() => vi.unstubAllGlobals());

function show(ui: ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
}
const engineRadio = (name: RegExp) => screen.getByRole("radio", { name });
const pickEdge = () => userEvent.click(engineRadio(/Microsoft Edge TTS/));
const pickVox = () => userEvent.click(engineRadio(/^VoxCPM2$/));
const bodyOf = (method: string, path: string) => sent.filter((s) => s.method === method && s.path === path).at(-1)?.body;

/** Controls that exist only for one engine. */
const VOXCPM_ONLY = [/Voice mode/, /Voice profile/, /Style instruction/, /Guidance \(CFG\)/, /Inference steps/, /Seed/, /Fine-tuned LoRA/, /Describe the voice/, /Keep the voice consistent/, /Clean the reference/, /Playback speed/, /normalise text/];
const EDGE_ONLY = [/^Rate$/, /^Pitch$/, /^Volume$/, /^Language$/, /^Gender$/, /^Region$/, /Preview voice/, /Speech service/, /Check connection/, /Reset to defaults/, /Piseth/, /Sreymom/];
const absent = (patterns: RegExp[]) => { for (const p of patterns) { expect(screen.queryAllByText(p), String(p)).toHaveLength(0); expect(screen.queryAllByLabelText(p), String(p)).toHaveLength(0); } };

// ------------------------------------------------------------------ Text to Speech
describe("engine selection on Text to Speech", () => {
  it("offers both engines with what each one means", async () => {
    show(<StudioPage />);
    expect(await screen.findByText(/Local inference · Personal voice cloning · Requires local model installation/)).toBeInTheDocument();
    expect(screen.getByText(/Online inference · Predefined neural voices · No local model installation · Internet connection required/)).toBeInTheDocument();
    expect(engineRadio(/^VoxCPM2$/)).toBeChecked();
  });

  it("shows only VoxCPM2 controls when VoxCPM2 is selected: Edge controls are not in the page at all", async () => {
    show(<StudioPage />);
    expect(await screen.findByLabelText("Voice mode")).toBeInTheDocument();
    expect(screen.getByText(/Guidance \(CFG\)/)).toBeInTheDocument();
    absent(EDGE_ONLY);
    expect(sent.some((s) => s.path.startsWith("/engines/edge-tts"))).toBe(false);
  });

  it("shows only Edge controls when Edge is selected: VoxCPM2 controls are not in the page at all", async () => {
    show(<StudioPage />);
    await userEvent.selectOptions(await screen.findByLabelText("Voice mode"), "clone");
    await pickEdge();
    expect(await screen.findByRole("radio", { name: /Piseth/ })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Sreymom/ })).toBeInTheDocument();
    for (const label of ["Rate", "Pitch", "Volume", "Language", "Gender"]) expect(screen.getByLabelText(label)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Preview voice/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Reset to defaults/ })).toBeInTheDocument();
    expect(screen.getByText(/Your text is sent to Microsoft/)).toBeInTheDocument();
    // shared options stay
    expect(screen.getByLabelText(/Use pronunciation dictionary/)).toBeInTheDocument();
    expect(screen.getByLabelText("Also save as")).toBeInTheDocument();
    absent(VOXCPM_ONLY);
    expect(screen.queryByText("My own voice")).not.toBeInTheDocument();
    expect(screen.queryByText(/model is not downloaded/i)).not.toBeInTheDocument();
  });

  it("sends only the selected engine's settings", async () => {
    show(<StudioPage />);
    await userEvent.selectOptions(await screen.findByLabelText("Voice mode"), "clone");
    await userEvent.selectOptions(screen.getByLabelText("Voice profile"), "prof_1");
    await userEvent.type(screen.getByLabelText("Script"), "Hello there.");
    await userEvent.click(screen.getByRole("button", { name: /Generate speech/ }));
    await waitFor(() => expect(bodyOf("POST", "/tts")).toBeTruthy());
    const vox = bodyOf("POST", "/tts")!;
    expect(vox.engine).toBe("voxcpm2");
    expect(vox.engine_settings).toBeUndefined();
    expect(vox.params).toMatchObject({ mode: "clone", profile_id: "prof_1" });

    await pickEdge();
    await userEvent.click(await screen.findByRole("radio", { name: /Sreymom/ }));
    await userEvent.click(screen.getByRole("button", { name: /Generate speech/ }));
    await waitFor(() => expect(bodyOf("POST", "/tts")!.engine).toBe("edge-tts"));
    const edge = bodyOf("POST", "/tts")!;
    expect(edge.engine_settings).toEqual({ voice: "km-KH-SreymomNeural", rate: 0, pitch: 0, volume: 0 });
    expect(Object.keys(edge.params as object).sort()).toEqual(["output_format", "pause_clause_ms", "pause_paragraph_ms", "pause_sentence_ms", "use_pronunciation"]);
    expect(JSON.stringify(edge)).not.toContain("prof_1");
  });

  it("keeps each engine's settings and remembers the engine and Edge voice", async () => {
    const first = show(<StudioPage />);
    await userEvent.selectOptions(await screen.findByLabelText("Voice mode"), "voice_design");
    await userEvent.type(screen.getByLabelText("Describe the voice"), "calm");
    await pickEdge();
    await userEvent.click(await screen.findByRole("radio", { name: /Sreymom/ }));
    await pickVox();
    expect(screen.getByLabelText("Describe the voice")).toHaveValue("calm");
    await pickEdge();
    expect(await screen.findByRole("radio", { name: /Sreymom/ })).toBeChecked();
    expect(loadEnginePrefs()).toEqual({ engine: "edge-tts", edge: { voice: "km-KH-SreymomNeural", rate: 0, pitch: 0, volume: 0 } });

    first.unmount();                                  // like a reload: only what was stored comes back
    useEnginePrefs.setState({ ...loadEnginePrefs(), voxcpm: null });
    show(<StudioPage />);
    expect(await screen.findByRole("radio", { name: /Sreymom/ })).toBeChecked();
  });

  it("filters voices by language, region and gender, and resets to defaults", async () => {
    useEnginePrefs.setState({ engine: "edge-tts" });
    show(<StudioPage />);
    const list = await screen.findByRole("radiogroup", { name: "Voice" });
    const names = () => within(list).queryAllByRole("radio").map((r) => r.textContent?.split(/Male|Female/)[0]);
    await waitFor(() => expect(names()).toEqual(["Piseth", "Sreymom"]));
    await userEvent.selectOptions(screen.getByLabelText("Language"), "en");
    expect(names()).toEqual(["Aria", "Ryan"]);
    await userEvent.selectOptions(screen.getByLabelText("Region"), "en-GB");
    expect(names()).toEqual(["Ryan"]);
    await userEvent.selectOptions(screen.getByLabelText("Gender"), "Female");
    expect(screen.getByText("No voice matches these filters.")).toBeInTheDocument();
    expect(screen.getByText("Piseth (km-KH)")).toBeInTheDocument();        // the chosen voice stays visible

    useEnginePrefs.getState().setEdge({ voice: "en-US-AriaNeural", rate: 30, pitch: -10 });
    await userEvent.click(screen.getByRole("button", { name: /Reset to defaults/ }));
    expect(useEnginePrefs.getState().edge).toEqual(DEFAULT_EDGE);
  });

  it("previews a voice without sending the script", async () => {
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    const play = vi.spyOn(window.HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
    useEnginePrefs.setState({ engine: "edge-tts" });
    show(<StudioPage />);
    await userEvent.type(await screen.findByLabelText("Script"), "A private script.");
    await userEvent.click(await screen.findByRole("button", { name: /Preview voice/ }));
    await waitFor(() => expect(play).toHaveBeenCalled());
    expect(bodyOf("POST", "/engines/edge-tts/preview")).toEqual({ engine_settings: DEFAULT_EDGE });
    play.mockRestore();
  });

  it("shows a network problem clearly", async () => {
    state.edge = "offline";
    useEnginePrefs.setState({ engine: "edge-tts" });
    responses["POST /tts"] = () => json({ error: { code: "edge_offline", message: "Could not reach the speech service.", hint: "Check your internet connection." } }, 502);
    show(<StudioPage />);
    expect(await screen.findByText("No internet connection")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Script"), "Hello.");
    await userEvent.click(screen.getByRole("button", { name: /Generate speech/ }));
    expect((await screen.findAllByText("Could not reach the speech service.")).length).toBeGreaterThan(0);
    expect(useEnginePrefs.getState().engine).toBe("edge-tts");          // no automatic fallback
  });

  it("shows an install notice for VoxCPM2 only while VoxCPM2 is selected", async () => {
    state.voxcpm = "deps_missing";
    useEnginePrefs.setState({ engine: "voxcpm2" });
    show(<StudioPage />);
    expect(await screen.findByText("VoxCPM2 is not installed on this computer")).toBeInTheDocument();
    await pickEdge();
    expect(screen.queryByText("VoxCPM2 is not installed on this computer")).not.toBeInTheDocument();
    expect(sent.some((s) => s.path.startsWith("/models/"))).toBe(false);  // nothing is installed or downloaded
  });

  it("starts with Edge when this installation cannot run VoxCPM2", async () => {
    state = { voxcpm: "disabled", edge: "available", mode: "lite" };
    show(<StudioPage />);
    expect(await screen.findByRole("radio", { name: /Piseth/ })).toBeInTheDocument();
    expect(pickDefaultEngine(engines())).toBe("edge-tts");
    state = { voxcpm: "model_missing", edge: "available", mode: "auto" };
    expect(pickDefaultEngine(engines())).toBe("voxcpm2");
  });
});

// ------------------------------------------------------------------ Batch Studio
describe("engines in Batch Studio", () => {
  it("creates a project with the chosen engine and voice", async () => {
    show(<BatchPage />);
    await userEvent.click(await screen.findByRole("button", { name: /New project/ }));
    await pickEdge();
    await userEvent.selectOptions(await screen.findByLabelText("Neural voice"), await screen.findByRole("option", { name: /Sreymom/ }));
    await userEvent.type(screen.getByLabelText("Project name"), "Episode");
    await userEvent.click(screen.getByRole("button", { name: "Create project" }));
    await waitFor(() => expect(bodyOf("POST", "/projects")).toBeTruthy());
    expect(bodyOf("POST", "/projects")).toMatchObject({ engine: "edge-tts", engine_settings: { voice: "km-KH-SreymomNeural" } });
  });

  it("uses the project's saved engine, hides VoxCPM2 fields and keeps audio when switching", async () => {
    show(<NarrationWorkspace projectId="proj_1" />);
    expect(await screen.findByText("Edge TTS · Sreymom (km-KH)")).toBeInTheDocument();
    expect(screen.queryByLabelText("Seed (optional)")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Voice" }));
    expect(engineRadio(/Microsoft Edge TTS/)).toBeChecked();
    expect(await screen.findByRole("radio", { name: /Sreymom/ })).toBeChecked();
    absent(VOXCPM_ONLY);
    await pickVox();
    await waitFor(() => expect(bodyOf("PATCH", "/projects/proj_1")).toEqual({ engine: "voxcpm2" }));
    expect(await screen.findByLabelText("Voice mode")).toBeInTheDocument();
    absent(EDGE_ONLY);
    expect(sent.some((s) => s.path.endsWith("/generate") || s.method === "DELETE")).toBe(false);
  });

  it("saves a new voice without touching the project's VoxCPM2 settings", async () => {
    show(<NarrationWorkspace projectId="proj_1" />);
    await userEvent.click(await screen.findByRole("tab", { name: "Voice" }));
    await userEvent.click(await screen.findByRole("radio", { name: /Piseth/ }));
    expect(screen.getByText(/Not saved yet/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Save voice settings" }));
    await waitFor(() => expect(bodyOf("PATCH", "/projects/proj_1")).toBeTruthy());
    expect(bodyOf("PATCH", "/projects/proj_1")).toEqual({ engine: "edge-tts", engine_settings: { voice: "km-KH-PisethNeural", rate: 5, pitch: 0, volume: 0 } });
  });

  it("marks recordings made with another voice and asks before mixing voices", async () => {
    project = narrationProject("edge-tts", [{ state: "outdated", voice_changed: true, voice_label: "Piseth (km-KH)" }]);
    let attempts = 0;
    responses["POST /narration/projects/proj_1/generate"] = () => (++attempts === 1
      ? json({ error: { code: "mixed_voices", message: "This would mix voices.", details: { voices: ["Piseth (km-KH)"], ids: ["p002"] } } }, 409)
      : json({ id: "job_9", status: "queued" }));
    show(<NarrationWorkspace projectId="proj_1" />);
    expect(await screen.findByText("1 phrase was recorded with a different voice")).toBeInTheDocument();
    expect(screen.getByText("Voice: Piseth (km-KH)")).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("button", { name: "Regenerate phrase" })[1]!);
    const dialog = await screen.findByRole("dialog", { name: "Mix different voices?" });
    expect(dialog).toHaveTextContent("Piseth (km-KH)");
    expect(attempts).toBe(1);
    await userEvent.click(within(dialog).getByRole("button", { name: "Generate anyway" }));
    await waitFor(() => expect(attempts).toBe(2));
    expect(bodyOf("POST", "/narration/projects/proj_1/generate")).toEqual({ phrase_ids: ["p002"], allow_mixed: true });
  });

  it("shows generation progress and a stop button", async () => {
    responses["POST /narration/projects/proj_1/generate"] = () => json({ id: "job_9", status: "queued" });
    show(<NarrationWorkspace projectId="proj_1" />);
    await userEvent.click(await screen.findByRole("button", { name: /Generate 1 phrase/ }));
    useJobs.setState({ jobs: [{ id: "job_9", kind: "narration", status: "generating", stage_label: "Phrase 1 of 2", progress: 0.5 } as never] });
    expect(await screen.findByRole("progressbar", { name: "Phrase 1 of 2" })).toHaveAttribute("aria-valuenow", "50");
    expect(screen.getByRole("button", { name: /Stop/ })).toBeInTheDocument();
  });

  it("keeps the same Tech Video Studio export for an Edge project", async () => {
    show(<NarrationWorkspace projectId="proj_1" />);
    await userEvent.click(await screen.findByRole("tab", { name: "Export" }));
    expect(await screen.findByRole("button", { name: /Export for Tech Video Studio/ })).toBeInTheDocument();
  });
});

describe("Dashboard", () => {
  const dashboard = {
    model: { installed: false, runtime: { loaded: false }, verification: null, runtime_ready: false },
    hardware: { memory: { total_bytes: 8e9 }, acceleration: { recommended_device: "cpu", verified: false }, tools: { ffmpeg: "6" }, warnings: ["PyTorch / VoxCPM runtime is not installed, so VoxCPM2 is unavailable."] },
    recent_generations: [], profiles: [], profile_count: 0, default_profile_id: null, storage_bytes: {}, disk: { free_bytes: 1e9 }, active_jobs: [], recent_exports: [],
  };
  it("shows no VoxCPM2 warnings while Edge TTS is selected", async () => {
    responses["GET /dashboard"] = () => json(dashboard);
    useEnginePrefs.setState({ engine: "edge-tts" });
    show(<DashboardPage />);
    expect(await screen.findByText("Microsoft Edge TTS")).toBeInTheDocument();
    expect(screen.queryByText(/Set up the speech model/)).not.toBeInTheDocument();
    expect(screen.queryByText(/PyTorch/)).not.toBeInTheDocument();
  });
  it("keeps them while VoxCPM2 is selected", async () => {
    responses["GET /dashboard"] = () => json(dashboard);
    useEnginePrefs.setState({ engine: "voxcpm2" });
    show(<DashboardPage />);
    expect(await screen.findByText(/Set up the speech model/)).toBeInTheDocument();
    expect(screen.getByText(/PyTorch/)).toBeInTheDocument();
  });
});

describe("online note on a project", () => {
  it("says the script leaves the computer only for an Edge project", () => {
    const { rerender } = render(<OnlineNote project={{ engine: "edge-tts" } as Project} />);
    expect(screen.getByText(/sent to Microsoft/)).toBeInTheDocument();
    rerender(<OnlineNote project={{ engine: "voxcpm2" } as Project} />);
    expect(screen.queryByText(/sent to Microsoft/)).not.toBeInTheDocument();
  });
});
