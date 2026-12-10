import { useState } from "react";
import type { EdgeSettings, EngineId, GenerationParams, Project, VoiceProfile } from "@/api/types";
import { EdgeVoicePanel } from "@/components/EdgeVoicePanel";
import { EngineSelector } from "@/components/EngineSelector";
import { defaultParams, ParamsPanel, SharedOptions } from "@/components/ParamsPanel";
import { Button, Card, Field, TextInput } from "@/components/ui";
import { defaultEdgeVoice, EDGE, sharedParams, VOXCPM } from "@/lib/engines";
import { useEnginePrefs } from "@/store/engine";

export interface VoicePatch {
  engine?: EngineId; engine_settings?: EdgeSettings; default_profile_id?: string | null; params?: GenerationParams; scene_pause_ms?: number;
}

export function ProjectVoice({ project, profiles, saving, onSave, locked }: { project: Project; profiles: VoiceProfile[]; saving: boolean; onSave: (p: VoicePatch) => void; locked?: boolean }) {
  const engine = project.engine ?? VOXCPM;
  const remember = useEnginePrefs((s) => s.setEngine);
  const [params, setParams] = useState<GenerationParams>(() => ({ ...defaultParams(), ...project.params, profile_id: project.default_profile_id ?? project.params.profile_id }));
  const [pause, setPause] = useState(project.scene_pause_ms);
  const unit = project.kind === "narration" ? "phrases" : "scenes";
  const saved = project.engine_settings?.[EDGE] as unknown as EdgeSettings | undefined;
  return (
    <div className="space-y-5">
      <EngineSelector value={engine} disabled={locked || saving} onChange={(next) => { remember(next); onSave({ engine: next }); }} />
      <p className="text-xs text-muted">Switching keeps every recording and both engines’ settings. {unit === "phrases" ? "Phrases" : "Scenes"} made with another voice are marked, and nothing is regenerated until you ask.</p>
      <div className="grid grid-cols-5 gap-6">
        {engine === EDGE ? (
          <EdgeProjectVoice key={JSON.stringify(saved ?? null)} project={project} saved={saved} saving={saving} onSave={onSave} unit={unit} />
        ) : (
          <Card title="Voice for every scene" className="col-span-3">
            <ParamsPanel params={params} onChange={setParams} profiles={profiles} />
            <div className="mt-5 flex items-center gap-3"><Button variant="primary" busy={saving} onClick={() => onSave({ params, default_profile_id: params.profile_id })}>Save voice settings</Button><span className="text-xs text-muted">Changing the voice marks all {unit} as needing an update.</span></div>
          </Card>
        )}
        <Card title="Between scenes" className="col-span-2 self-start">
          <Field label="Default pause after each scene (ms)" htmlFor="pp" hint="A scene can override this in the Scenes tab.">
            <TextInput id="pp" type="number" min={0} max={20000} step={100} value={pause} onChange={(e) => setPause(Math.max(0, Number(e.target.value) || 0))} />
          </Field>
          <div className="mt-3"><Button size="sm" onClick={() => onSave({ scene_pause_ms: pause })} disabled={pause === project.scene_pause_ms}>Save pause</Button></div>
        </Card>
      </div>
    </div>
  );
}

function EdgeProjectVoice({ project, saved, saving, onSave, unit }: { project: Project; saved: EdgeSettings | undefined; saving: boolean; onSave: (p: VoicePatch) => void; unit: string }) {
  const language = project.kind === "narration" ? project.narration.language : undefined;
  const initial: EdgeSettings = saved ?? { voice: defaultEdgeVoice(language), rate: 0, pitch: 0, volume: 0 };
  const [edge, setEdge] = useState<EdgeSettings>(initial);
  const [options, setOptions] = useState<GenerationParams>(() => ({ ...defaultParams(), ...project.params }));
  const optionsChanged = JSON.stringify(sharedParams(options)) !== JSON.stringify(sharedParams({ ...defaultParams(), ...project.params }));
  const changed = optionsChanged || JSON.stringify(edge) !== JSON.stringify(initial);
  const rememberEdge = useEnginePrefs((s) => s.setEdge);
  const save = () => {
    rememberEdge(edge);
    // The project's VoxCPM2 settings are left exactly as they are; only the shared options are written if you changed them.
    onSave({ engine: EDGE, engine_settings: edge, ...(optionsChanged ? { params: { ...project.params, ...sharedParams(options) } } : {}) });
  };
  return (
    <Card title="Neural voice for every scene" className="col-span-3">
      <div className="space-y-5">
        <EdgeVoicePanel settings={edge} onChange={(patch) => setEdge((e) => ({ ...e, ...patch }))} defaultVoice={defaultEdgeVoice(language)} />
        <SharedOptions params={options} onChange={setOptions} />
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="primary" busy={saving} disabled={!changed} onClick={save}>Save voice settings</Button>
          <span className={`text-xs ${changed ? "text-warn" : "text-muted"}`}>{changed ? "Not saved yet: generation still uses the saved voice." : `Changing the voice marks all ${unit} as needing an update.`}</span>
        </div>
      </div>
    </Card>
  );
}
