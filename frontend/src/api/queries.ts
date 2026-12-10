import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { api } from "./client";
import type { AppSettings, DashboardData, EdgeVoiceList, EnginesInfo, HardwareInfo, ModelsInfo, VoiceProfile } from "./types";
import { useJobs } from "@/store/jobs";

export const keys = {
  profiles: ["profiles"] as const,
  settings: ["settings"] as const,
  models: ["models"] as const,
  hardware: ["hardware"] as const,
  dashboard: ["dashboard"] as const,
  history: ["history"] as const,
  projects: ["projects"] as const,
  editor: ["editor"] as const,
  exports: ["exports"] as const,
  datasets: ["datasets"] as const,
  training: ["training"] as const,
  engines: ["engines"] as const,
};

export const useProfiles = () =>
  useQuery({ queryKey: keys.profiles, queryFn: () => api.get<{ items: VoiceProfile[]; default_profile_id: string | null; problems: { id?: string; reason?: string }[] }>("/profiles") });
export const useSettings = () => useQuery({ queryKey: keys.settings, queryFn: () => api.get<{ settings: AppSettings; resolved_directories: Record<string, string>; problem: string | null }>("/settings") });
export const useEngines = () => useQuery({ queryKey: keys.engines, queryFn: () => api.get<EnginesInfo>("/engines") });
/** Only mounted while Edge TTS is selected: loading the list may contact Microsoft (no user text is sent). */
export const useEdgeVoices = () => useQuery({ queryKey: ["edge-voices"], queryFn: () => api.get<EdgeVoiceList>("/engines/edge-tts/voices"), staleTime: 10 * 60_000 });
export const useModels = () => useQuery({ queryKey: keys.models, queryFn: () => api.get<ModelsInfo>("/models") });
export const useHardware = () => useQuery({ queryKey: keys.hardware, queryFn: () => api.get<HardwareInfo>("/hardware"), staleTime: 30_000 });
export const useDashboard = () => useQuery({ queryKey: keys.dashboard, queryFn: () => api.get<DashboardData>("/dashboard") });

/** When any background job finishes, refresh every list that may have changed. */
export function useRefreshOnJobFinish(): void {
  const qc = useQueryClient();
  const onFinished = useJobs((s) => s.onFinished);
  useEffect(
    () =>
      onFinished(() => {
        for (const k of Object.values(keys)) void qc.invalidateQueries({ queryKey: k });
        void qc.invalidateQueries({ queryKey: ["generation"] });
        void qc.invalidateQueries({ queryKey: ["project"] });
      }),
    [onFinished, qc],
  );
}
