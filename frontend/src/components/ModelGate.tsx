import { Link } from "react-router-dom";
import { useEngines, useModels } from "@/api/queries";
import { Notice } from "./ui";

/** Tells the user up-front when VoxCPM2 cannot generate yet, and why. Nothing is installed or downloaded from here. */
export function ModelGate() {
  const engines = useEngines();
  const { data } = useModels();
  const availability = engines.data?.items?.find((e) => e.id === "voxcpm2")?.availability;
  if (availability?.state === "disabled" || availability?.state === "deps_missing") {
    return (
      <Notice tone="info" title={availability.state === "disabled" ? "VoxCPM2 is turned off in Lite mode" : "VoxCPM2 is not installed on this computer"}>
        Local voice cloning needs the optional AI libraries and the model. To use it here, quit and start with <code className="rounded bg-surface px-1">./start.sh --full</code>.
        Microsoft Edge TTS works without them.
      </Notice>
    );
  }
  if (!data) return null;
  if (!data.installed.installed) {
    return (
      <Notice tone="warn" title="The VoxCPM2 model is not downloaded yet">
        Speech generation needs the model (a few GB, downloaded once). Open <Link className="font-medium text-accent hover:underline" to="/models">Models</Link> to download it.
      </Notice>
    );
  }
  if (data.runtime.error) {
    return (
      <Notice tone="bad" title={data.runtime.error.message}>
        {data.runtime.error.hint} <Link className="font-medium text-accent hover:underline" to="/models">Open Models</Link>
      </Notice>
    );
  }
  if (!data.verification) {
    return (
      <Notice tone="info" title="The model has not been tested on this computer yet">
        Run a test generation in <Link className="font-medium text-accent hover:underline" to="/models">Models</Link> to confirm it works and see which device it uses.
      </Notice>
    );
  }
  return null;
}
