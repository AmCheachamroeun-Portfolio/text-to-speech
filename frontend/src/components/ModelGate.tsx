import { Link } from "react-router-dom";
import { useModels } from "@/api/queries";
import { Notice } from "./ui";

/** Tells the user up-front when speech generation cannot work yet, and why. */
export function ModelGate() {
  const { data } = useModels();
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
