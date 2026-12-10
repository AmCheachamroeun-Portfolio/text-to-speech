import { useState } from "react";
import type { GenerationParams, Project, VoiceProfile } from "@/api/types";
import { defaultParams, ParamsPanel } from "@/components/ParamsPanel";
import { Button, Card, Field, TextInput } from "@/components/ui";

export function ProjectVoice({ project, profiles, saving, onSave }: { project: Project; profiles: VoiceProfile[]; saving: boolean; onSave: (p: { default_profile_id?: string | null; params?: GenerationParams; scene_pause_ms?: number }) => void }) {
  const [params, setParams] = useState<GenerationParams>(() => ({ ...defaultParams(), ...project.params, profile_id: project.default_profile_id ?? project.params.profile_id }));
  const [pause, setPause] = useState(project.scene_pause_ms);
  return (
    <div className="grid grid-cols-5 gap-6">
      <Card title="Voice for every scene" className="col-span-3">
        <ParamsPanel params={params} onChange={setParams} profiles={profiles} />
        <div className="mt-5 flex items-center gap-3"><Button variant="primary" busy={saving} onClick={() => onSave({ params, default_profile_id: params.profile_id })}>Save voice settings</Button><span className="text-xs text-muted">Changing the voice marks all scenes as needing an update.</span></div>
      </Card>
      <Card title="Between scenes" className="col-span-2">
        <Field label="Default pause after each scene (ms)" htmlFor="pp" hint="A scene can override this in the Scenes tab.">
          <TextInput id="pp" type="number" min={0} max={20000} step={100} value={pause} onChange={(e) => setPause(Math.max(0, Number(e.target.value) || 0))} />
        </Field>
        <div className="mt-3"><Button size="sm" onClick={() => onSave({ scene_pause_ms: pause })} disabled={pause === project.scene_pause_ms}>Save pause</Button></div>
      </Card>
    </div>
  );
}
