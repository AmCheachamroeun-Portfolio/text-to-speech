import { describe, expect, it } from "vitest";
import type { NarrationEntry } from "@/api/types";
import { adoptIds, contentSignature, duplicateSceneKeys, entryAt, formatMs, moveItem, suggestExportId, toPayload, validExportId, validSceneKey, type DraftScene } from "@/lib/narration";

const phrase = (id: string | null, key: string, text: string) => ({
  id, key, text, caption_text: "", engine_text: "", pronunciation: [], pause_after_ms: null, style_instruction: "", seed: null, trim_start_ms: 0, trim_end_ms: 0,
});
const scene = (id: string | null, key: string, scene_key: string, phrases = [phrase("p001", "p001", "Hello.")]): DraftScene => ({ id, key, title: "", scene_key, pause_after_ms: null, phrases });

describe("narration helpers", () => {
  it("formats milliseconds exactly", () => {
    expect(formatMs(0)).toBe("0:00.000");
    expect(formatMs(61_234)).toBe("1:01.234");
    expect(formatMs(null)).toBe("–");
  });
  it("validates export and scene ids like the contract", () => {
    expect(validExportId("csr-vs-ssr")).toBe(true);
    for (const bad of ["", "CSR", "a--b", "-a", "a_b", "x".repeat(65)]) expect(validExportId(bad)).toBe(false);
    expect(validSceneKey("hook")).toBe(true);
    expect(validSceneKey("")).toBe(true);
    expect(validSceneKey("bad id")).toBe(false);
  });
  it("suggests an export id and falls back for Khmer-only names", () => {
    expect(suggestExportId("CSR vs SSR!")).toBe("csr-vs-ssr");
    expect(suggestExportId("ការបង្ហាញ")).toBe("narration");
  });
  it("sends empty captions and overrides as null and keeps client keys", () => {
    const body = toPayload([scene(null, "k1", "hook", [phrase(null, "kp", "Hi.")])]);
    expect(body.scenes[0]!.client_key).toBe("k1");
    expect(body.scenes[0]!.phrases[0]).toMatchObject({ id: null, client_key: "kp", caption_text: null, engine_text: null });
  });
  it("adopting server ids is not an edit", () => {
    const before = [scene(null, "k1", "hook", [phrase(null, "kp", "Hi.")])];
    const after = adoptIds(before, { k1: "scn_1", kp: "p009" });
    expect(after[0]!.id).toBe("scn_1");
    expect(after[0]!.phrases[0]!.id).toBe("p009");
    expect(contentSignature(after)).toBe(contentSignature(before));
  });
  it("detects duplicate scene ids", () => {
    expect(duplicateSceneKeys([scene("a", "a", "hook"), scene("b", "b", "hook"), scene("c", "c", "")])).toEqual(["hook"]);
  });
  it("moves items without mutating", () => {
    const a = [1, 2, 3];
    expect(moveItem(a, 0, 2)).toEqual([2, 3, 1]);
    expect(a).toEqual([1, 2, 3]);
    expect(moveItem(a, 0, -1)).toBe(a);
  });
  it("finds the phrase under the playhead", () => {
    const e = (id: string, s: number, en: number) => ({ id, start_ms: s, end_ms: en }) as NarrationEntry;
    const list = [e("a", 0, 1000), e("b", 1350, 2000)];
    expect(entryAt(list, 500)?.id).toBe("a");
    expect(entryAt(list, 1200)).toBeNull();
    expect(entryAt(list, 1350)?.id).toBe("b");
  });
});
