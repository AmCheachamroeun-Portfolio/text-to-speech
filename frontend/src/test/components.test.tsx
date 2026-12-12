import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { defaultParams, MODES, ParamsPanel } from "@/components/ParamsPanel";
import { Button, ConfirmDialog, Notice, Progress, Tabs } from "@/components/ui";

describe("defaultParams", () => {
  it("starts in standard mode with no reference and honest defaults", () => {
    const p = defaultParams();
    expect(p.mode).toBe("standard");
    expect(p.profile_id).toBeNull();
    expect(p.seed).toBeNull();
    expect(p.post_speed).toBe(1);
  });
  it("applies overrides", () => expect(defaultParams({ cfg_value: 3 }).cfg_value).toBe(3));
});

describe("ParamsPanel", () => {
  it("offers all four generation modes", () => {
    expect(MODES.map((m) => m.id)).toEqual(["standard", "voice_design", "clone", "clone_hifi"]);
  });
  it("shows isolated reference cloning for the saved clone mode", () => {
    render(<ParamsPanel params={defaultParams({ mode: "clone_hifi" })} onChange={vi.fn()} profiles={[]} />);
    expect(screen.getByRole("combobox", { name: "Voice mode" })).toHaveDisplayValue("Reference cloning");
    expect(screen.queryByRole("textbox", { name: /style instruction/i })).not.toBeInTheDocument();
  });
  it("reports changes", async () => {
    const onChange = vi.fn();
    render(<ParamsPanel params={defaultParams()} onChange={onChange} profiles={[]} />);
    const select = screen.getAllByRole("combobox")[0]!;
    await userEvent.selectOptions(select, "voice_design");
    expect(onChange).toHaveBeenCalled();
    expect(onChange.mock.calls[0]![0].mode).toBe("voice_design");
  });
});

describe("ui primitives", () => {
  it("disables a busy button", () => {
    render(<Button busy>Save</Button>);
    expect(screen.getByRole("button")).toBeDisabled();
  });
  it("announces errors with role=alert", () => {
    render(<Notice tone="bad" title="Failed">Something went wrong</Notice>);
    expect(screen.getByRole("alert")).toHaveTextContent("Failed");
  });
  it("exposes progress to assistive tech", () => {
    render(<Progress value={0.4} label="Download progress" />);
    expect(screen.getByRole("progressbar", { name: /download progress/i })).toBeInTheDocument();
  });
  it("switches tabs", async () => {
    const onChange = vi.fn();
    render(<Tabs value="a" onChange={onChange} items={[{ id: "a", label: "One" }, { id: "b", label: "Two" }]} />);
    await userEvent.click(screen.getByRole("tab", { name: "Two" }));
    expect(onChange).toHaveBeenCalledWith("b");
  });
  it("confirm dialog requires an explicit confirm and can be cancelled", async () => {
    const onConfirm = vi.fn();
    const onCancel = vi.fn();
    render(<ConfirmDialog open title="Delete it?" body="Gone forever" confirmLabel="Delete" onConfirm={onConfirm} onCancel={onCancel} />);
    expect(onConfirm).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onCancel).toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });
});
