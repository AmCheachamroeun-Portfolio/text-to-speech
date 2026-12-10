import clsx from "clsx";
import { AudioLines, BrainCircuit, Cpu, FileAudio, FolderKanban, History, LayoutDashboard, Mic, Moon, Settings, Sun, SunMoon, UserRound } from "lucide-react";
import { NavLink, Outlet } from "react-router-dom";
import { useRefreshOnJobFinish } from "@/api/queries";
import { EDGE } from "@/lib/engines";
import { useActiveEngine } from "@/store/engine";
import { useJobs } from "@/store/jobs";
import { useUi, type ThemePref } from "@/store/ui";
import { JobsTray } from "./JobsTray";
import { Toasts } from "./ui";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/studio", label: "Text to Speech", icon: AudioLines },
  { to: "/cloning", label: "Voice Cloning", icon: Mic },
  { to: "/voices", label: "Voice Profiles", icon: UserRound },
  { to: "/batch", label: "Batch Studio", icon: FolderKanban },
  { to: "/editor", label: "Audio Editor", icon: FileAudio },
  { to: "/history", label: "History", icon: History },
  { to: "/models", label: "Models", icon: Cpu },
  { to: "/finetune", label: "Fine-tuning", icon: BrainCircuit },
  { to: "/settings", label: "Settings", icon: Settings },
];

const THEMES: { id: ThemePref; icon: typeof Sun; label: string }[] = [
  { id: "light", icon: Sun, label: "Light" },
  { id: "system", icon: SunMoon, label: "System" },
  { id: "dark", icon: Moon, label: "Dark" },
];

export function Layout() {
  useRefreshOnJobFinish();
  const connected = useJobs((s) => s.connected);
  const online = useActiveEngine() === EDGE;
  const theme = useUi((s) => s.theme);
  const setTheme = useUi((s) => s.setTheme);
  return (
    <div className="flex h-full">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-surface focus:px-3 focus:py-2">Skip to content</a>
      <nav aria-label="Main" className="flex w-64 shrink-0 flex-col border-r border-line bg-surface/70 px-3 py-5">
        <div className="mb-6 flex items-center gap-2.5 px-3">
          <div className="grid h-8 w-8 place-items-center rounded-[9px] bg-ink text-bg"><AudioLines className="h-4 w-4" /></div>
          <div>
            <p className="text-[14px] font-semibold leading-tight tracking-tight">Voice Cloning Studio</p>
            <p className="text-[11px] text-muted">{online ? "Local app · online voices" : "Runs on this computer"}</p>
          </div>
        </div>
        <ul className="space-y-0.5">
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <li key={to}>
              <NavLink to={to} end={end}
                className={({ isActive }) => clsx("flex items-center gap-2.5 rounded-xl px-3 py-2 text-[13.5px] font-medium transition-colors",
                  isActive ? "bg-raised text-ink" : "text-muted hover:bg-raised hover:text-ink")}>
                <Icon className="h-4 w-4" aria-hidden /> {label}
              </NavLink>
            </li>
          ))}
        </ul>
        <div className="mt-auto space-y-3 px-1">
          <div className="inline-flex w-full rounded-xl border border-line bg-raised p-0.5" role="radiogroup" aria-label="Theme">
            {THEMES.map(({ id, icon: Icon, label }) => (
              <button key={id} role="radio" aria-checked={theme === id} aria-label={label} onClick={() => setTheme(id)}
                className={clsx("flex flex-1 items-center justify-center rounded-[10px] py-1.5", theme === id ? "bg-surface text-ink shadow-card" : "text-muted hover:text-ink")}>
                <Icon className="h-3.5 w-3.5" />
              </button>
            ))}
          </div>
          <p className="flex items-center gap-1.5 px-2 text-[11px] text-muted">
            <span className={clsx("h-1.5 w-1.5 rounded-full", connected ? "bg-ok" : "bg-warn")} aria-hidden />
            {connected ? "Live job updates connected" : "Reconnecting to backend…"}
          </p>
        </div>
      </nav>
      <main id="main" className="min-w-0 flex-1 overflow-auto scroll-thin">
        <div className="mx-auto max-w-6xl px-8 py-8"><Outlet /></div>
      </main>
      <JobsTray />
      <Toasts />
    </div>
  );
}
