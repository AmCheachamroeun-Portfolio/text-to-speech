import { AudioLines, Cpu, FolderKanban, Mic, UserRound } from "lucide-react";
import { Link } from "react-router-dom";
import { useDashboard, useEngines } from "@/api/queries";
import { EDGE, STATE_INFO } from "@/lib/engines";
import { formatBytes, formatDuration, relativeTime } from "@/lib/format";
import { useActiveEngine } from "@/store/engine";
import { isActive, useJobs } from "@/store/jobs";
import { Badge, Button, Card, EmptyState, ErrorNotice, Notice, PageHeader, Spinner, Stat } from "@/components/ui";

const QUICK = [
  { to: "/studio", icon: AudioLines, title: "Text to Speech", text: "Turn a script into narration." },
  { to: "/cloning", icon: Mic, title: "Clone a voice", text: "Record or upload your own voice." },
  { to: "/batch", icon: FolderKanban, title: "Batch Studio", text: "Scenes, subtitles and a Remotion package." },
  { to: "/models", icon: Cpu, title: "Models", text: "Download, test and check your hardware." },
];

export function DashboardPage() {
  const { data, error, isLoading } = useDashboard();
  const jobs = useJobs((s) => s.jobs.filter(isActive));
  const online = useActiveEngine() === EDGE;
  const edge = useEngines().data?.items?.find((e) => e.id === EDGE)?.availability;
  if (isLoading) return <Spinner />;
  if (error || !data) return <ErrorNotice error={error} />;
  const { model, hardware, storage_bytes: storage } = data;
  const total = Object.values(storage).reduce((a, b) => a + b, 0);
  const ready = model.installed && model.runtime_ready;

  return (
    <>
      <PageHeader title="Dashboard" description={online
        ? "Your projects and recordings stay on this computer. With Edge TTS, the text to be spoken is sent to Microsoft."
        : "Everything runs on this computer. Voice recordings never leave it."} />
      {!online && !ready && (
        <div className="mb-6">
          <Notice tone="warn" title={!model.installed ? "Set up the speech model to start generating" : "The AI runtime is not installed yet"}>
            {!model.installed ? <>Open <Link className="font-medium text-accent hover:underline" to="/models">Models</Link> to download VoxCPM2.</> : <>Run <code className="rounded bg-raised px-1">./start.sh --setup</code>, then restart the app.</>}
          </Notice>
        </div>
      )}
      <div className="grid grid-cols-4 gap-4">
        {QUICK.map(({ to, icon: Icon, title, text }) => (
          <Link key={to} to={to} className="group rounded-2xl border border-line bg-surface p-4 shadow-card transition-colors hover:bg-raised">
            <Icon className="h-5 w-5 text-accent" aria-hidden />
            <p className="mt-3 text-[14px] font-semibold">{title}</p>
            <p className="mt-0.5 text-[13px] text-muted">{text}</p>
          </Link>
        ))}
      </div>

      <div className="mt-6 grid grid-cols-3 gap-4">
        {online ? (
          <Card title="Speech engine" className="col-span-1">
            <div className="space-y-3">
              <div className="flex flex-wrap gap-1.5"><Badge tone="accent">Microsoft Edge TTS</Badge>{edge && <Badge tone={STATE_INFO[edge.state].tone}>{STATE_INFO[edge.state].label}</Badge>}</div>
              <p className="text-[13px] text-muted">Online neural voices. No model to download. Choose the voice in <Link to="/studio" className="font-medium text-accent hover:underline">Text to Speech</Link>.</p>
            </div>
          </Card>
        ) : (
        <Card title="Model" className="col-span-1">
          <div className="space-y-3">
            <div className="flex flex-wrap gap-1.5">
              <Badge tone={model.installed ? "ok" : "warn"}>{model.installed ? "Downloaded" : "Not downloaded"}</Badge>
              <Badge tone={model.runtime.loaded ? "ok" : "neutral"}>{model.runtime.loaded ? "Loaded" : "Not loaded"}</Badge>
              <Badge tone={model.verification ? "ok" : "neutral"}>{model.verification ? "Tested" : "Not tested"}</Badge>
            </div>
            {model.verification ? (
              <p className="text-[13px] text-muted">Test generation worked on <strong className="text-ink">{model.verification.device}</strong> at {model.verification.realtime_factor.toFixed(2)}× real time ({relativeTime(model.verification.verified_at)}).</p>
            ) : (
              <p className="text-[13px] text-muted">Speed and device are only reported after a real test generation.</p>
            )}
          </div>
        </Card>
        )}
        <Card title="This computer" className="col-span-1">
          <div className="grid grid-cols-2 gap-4">
            <Stat label="Memory" value={formatBytes(hardware.memory.total_bytes)} />
            <Stat label="Disk free" value={formatBytes(data.disk.free_bytes)} />
            {!online && <Stat label="Best device" value={hardware.acceleration.recommended_device.toUpperCase()} sub={hardware.acceleration.verified ? "verified" : "detected, not verified"} />}
            <Stat label="FFmpeg" value={hardware.tools.ffmpeg ? "Found" : "Missing"} />
          </div>
        </Card>
        <Card title="Storage used" className="col-span-1">
          <Stat label="All app data" value={formatBytes(total)} />
          <ul className="mt-3 space-y-1 text-[13px] text-muted">
            {Object.entries(storage).filter(([, v]) => v > 0).map(([k, v]) => <li key={k} className="flex justify-between"><span className="capitalize">{k.replace("_", " ")}</span><span className="tabular-nums">{formatBytes(v)}</span></li>)}
          </ul>
        </Card>
      </div>

      {/* Hardware warnings are all about running the VoxCPM2 model. */}
      {!online && hardware.warnings.length > 0 && <div className="mt-4 space-y-2">{hardware.warnings.map((w) => <Notice key={w} tone="warn">{w}</Notice>)}</div>}

      <div className="mt-6 grid grid-cols-5 gap-4">
        <Card title="Recent generations" className="col-span-3" action={<Link to="/history" className="text-[13px] font-medium text-accent hover:underline">All history</Link>}>
          {data.recent_generations.length === 0 ? (
            <EmptyState title="Nothing generated yet" action={<Link to="/studio"><Button variant="primary">Open Text to Speech</Button></Link>}>Your first narration will appear here.</EmptyState>
          ) : (
            <ul className="divide-y divide-line">
              {data.recent_generations.map((g) => (
                <li key={g.id} className="flex items-center justify-between gap-3 py-2.5">
                  <div className="min-w-0"><p className="truncate text-[13.5px] font-medium">{g.title}</p><p className="truncate text-xs text-muted">{g.preview}</p></div>
                  <div className="flex shrink-0 items-center gap-2 text-xs text-muted"><span className="tabular-nums">{formatDuration(g.duration_s)}</span><span>{relativeTime(g.created_at)}</span></div>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <div className="col-span-2 space-y-4">
          <Card title="Voice profiles" action={<Link to="/voices" className="text-[13px] font-medium text-accent hover:underline">Manage</Link>}>
            {data.profiles.length === 0 ? (
              <p className="flex items-center gap-2 text-[13px] text-muted"><UserRound className="h-4 w-4" /> No profiles yet. <Link to="/cloning" className="font-medium text-accent hover:underline">Clone your voice</Link></p>
            ) : (
              <ul className="space-y-1.5 text-[13.5px]">{data.profiles.map((p) => <li key={p.id} className="flex items-center justify-between"><span>{p.name}</span>{!p.has_reference && <Badge tone="warn">no recording</Badge>}</li>)}</ul>
            )}
          </Card>
          <Card title="Running now">
            {jobs.length === 0 ? <p className="text-[13px] text-muted">No jobs are running.</p> : <ul className="space-y-1 text-[13px]">{jobs.map((j) => <li key={j.id}>{j.title} — <span className="text-muted">{j.stage_label}</span></li>)}</ul>}
          </Card>
        </div>
      </div>
    </>
  );
}
