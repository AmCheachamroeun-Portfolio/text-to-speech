import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Clapperboard } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, errorMessage } from "@/api/client";
import { keys } from "@/api/queries";
import type { Project } from "@/api/types";
import { Button, ErrorNotice, Modal, Notice } from "@/components/ui";
import { useUi } from "@/store/ui";

interface Conversion { source_name: string; scenes: number; ready: number; outdated: number; pending: number; audio_copied: number; regenerated: number }

/** "Export for Tech Video Studio" for a classic scene project: builds a new narration project from the audio that
 *  already exists (nothing is regenerated, the classic project is not changed) and opens its Export tab. */
export function ExportForTvsButton({ project, variant = "primary" }: { project: Project; variant?: "primary" | "secondary" }) {
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const toast = useUi((s) => s.toast);
  const withText = project.scenes.filter((s) => s.text.trim());
  const withAudio = withText.filter((s) => s.audio_file);
  const current = withText.filter((s) => s.status === "ready");
  const convert = useMutation({
    mutationFn: () => api.post<Project & { conversion: Conversion }>(`/narration/projects/${project.id}/convert`, {}),
    onSuccess: (p) => {
      void qc.invalidateQueries({ queryKey: keys.projects });
      qc.setQueryData(["project", p.id], p);
      setOpen(false);
      toast({ kind: "success", title: "Narration project created", body: `${p.conversion.audio_copied} existing audio clips reused; nothing was regenerated.` });
      navigate(`/batch/${p.id}?tab=export`);
    },
    onError: (e) => { const m = errorMessage(e); toast({ kind: "error", title: m.message, body: m.hint ?? undefined }); },
  });
  return (
    <>
      <Button variant={variant} disabled={withText.length === 0} onClick={() => setOpen(true)}><Clapperboard className="h-4 w-4" /> Export for Tech Video Studio</Button>
      <Modal open={open} onClose={() => setOpen(false)} title="Export for Tech Video Studio"
        footer={<><Button variant="ghost" onClick={() => setOpen(false)}>Cancel</Button><Button variant="primary" busy={convert.isPending} onClick={() => convert.mutate()}>Create narration project</Button></>}>
        <div className="space-y-3 text-[13px]">
          <p>This makes a <b>new</b> narration project from “{project.name}” using the audio you already generated. Each scene becomes one segment.</p>
          <ul className="list-disc space-y-1 pl-4 text-muted">
            <li>No audio is regenerated and your voice is not used again.</li>
            <li>“{project.name}” and its scene audio are not changed; the Remotion package export stays available here.</li>
            <li>You then export the Tech Video Studio package from the new project’s Export tab.</li>
          </ul>
          <p className="text-muted">{withAudio.length} of {withText.length} scenes have audio; {current.length} are up to date.</p>
          {current.length < withText.length && (
            <Notice tone="warn" title="Some scenes are not up to date">Scenes edited after generating, or without audio, are carried over as “outdated” or “pending”. The package can only be exported once they are generated again.</Notice>
          )}
          <ErrorNotice error={convert.error} />
        </div>
      </Modal>
    </>
  );
}
