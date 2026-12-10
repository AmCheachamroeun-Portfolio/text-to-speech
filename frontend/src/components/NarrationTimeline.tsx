import { useQuery } from "@tanstack/react-query";
import { Pause, Play } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, url } from "@/api/client";
import type { NarrationTimeline as Timeline, Project } from "@/api/types";
import { Badge, Card, ErrorNotice, Notice, Spinner } from "@/components/ui";
import { entryAt, formatMs, STATE_LABEL, STATE_TONE } from "@/lib/narration";
import { hasKhmer } from "@/lib/format";

const HEIGHT = 120;

function cssRgb(name: string, fallback: string): string {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return v ? `rgb(${v.replace(/ /g, ",")})` : fallback;
}

/** Real waveform (max absolute sample per bin from the assembled audio), phrase blocks, playhead, seeking and a caption preview. */
export function NarrationTimeline({ project }: { project: Project }) {
  const tl = useQuery({ queryKey: ["ntimeline", project.id, project.updated_at], queryFn: () => api.get<Timeline>(`/narration/projects/${project.id}/timeline`) });
  const hasAudio = !!tl.data && tl.data.entries.length > 0;
  const bins = 1200;
  const wave = useQuery({
    queryKey: ["nwave", project.id, tl.data?.signature], enabled: hasAudio,
    queryFn: () => api.get<{ peaks: number[] }>(`/narration/projects/${project.id}/waveform?bins=${bins}`),
  });
  const audioRef = useRef<HTMLAudioElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const [playing, setPlaying] = useState(false);
  const [now, setNow] = useState(0);                // playhead, milliseconds
  const [zoom, setZoom] = useState(1);
  const [width, setWidth] = useState(900);
  const [selected, setSelected] = useState<string | null>(null);

  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setWidth(Math.max(300, el.clientWidth)));
    ro.observe(el);
    setWidth(Math.max(300, el.clientWidth));
    return () => ro.disconnect();
  }, [hasAudio]);

  const total = tl.data?.total_ms ?? 0;
  const pxWidth = Math.round(width * zoom);
  const xOf = useCallback((ms: number) => (total ? (ms / total) * pxWidth : 0), [total, pxWidth]);

  // draw the waveform: one vertical bar per pixel column from the real peaks
  useEffect(() => {
    const c = canvasRef.current;
    const peaks = wave.data?.peaks;
    if (!c || !peaks) return;
    const dpr = window.devicePixelRatio || 1;
    c.width = pxWidth * dpr; c.height = HEIGHT * dpr;
    const g = c.getContext("2d");
    if (!g) return;
    g.scale(dpr, dpr);
    g.clearRect(0, 0, pxWidth, HEIGHT);
    g.fillStyle = cssRgb("--muted", "#888");
    const mid = HEIGHT / 2;
    for (let x = 0; x < pxWidth; x++) {
      const i0 = Math.floor((x / pxWidth) * peaks.length);
      const i1 = Math.max(i0 + 1, Math.floor(((x + 1) / pxWidth) * peaks.length));
      let m = 0;
      for (let i = i0; i < i1 && i < peaks.length; i++) m = Math.max(m, peaks[i] ?? 0);
      const h = Math.max(1, Math.min(1, m) * (HEIGHT - 8));
      g.fillRect(x, mid - h / 2, 1, h);
    }
  }, [wave.data, pxWidth]);

  // playhead follows the audio element
  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    const tick = () => { if (audioRef.current) setNow(audioRef.current.currentTime * 1000); raf = requestAnimationFrame(tick); };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing]);

  const seek = (ms: number) => { if (audioRef.current) audioRef.current.currentTime = ms / 1000; setNow(ms); };
  const toggle = () => { const a = audioRef.current; if (!a) return; if (a.paused) void a.play(); else a.pause(); };
  const current = useMemo(() => (tl.data ? entryAt(tl.data.entries, now) : null), [tl.data, now]);

  if (tl.isLoading) return <Spinner />;
  if (tl.error || !tl.data) return <ErrorNotice error={tl.error} />;
  const t = tl.data;
  if (!hasAudio) return <Notice tone="info" title="Nothing to show yet">The timeline is drawn from the real generated audio. Generate at least one phrase first.</Notice>;

  const audioSrc = `${url(`/narration/projects/${project.id}/audio`)}?v=${encodeURIComponent(t.signature ?? "")}`;
  const color = (state: string) => (state === "ready" ? "bg-ok/15 border-ok/50" : state === "outdated" ? "bg-warn/15 border-warn/50" : state === "failed" ? "bg-bad/15 border-bad/50" : "bg-raised border-line");
  const caption = current ? (current.caption_text || current.text) : "";

  return (
    <div className="space-y-4">
      {t.synthetic && <Notice tone="warn" title="Test audio">Some of this audio comes from a test engine, not VoxCPM2. It is not speech and must not be published.</Notice>}
      {!t.complete && <Notice tone="warn" title={`${t.missing.length} phrase${t.missing.length === 1 ? " is" : "s are"} missing from the timeline`}>Phrases without audio are skipped here and block export: {t.missing.slice(0, 6).map((m) => `${m.id} (${STATE_LABEL[m.state].toLowerCase()})`).join(", ")}{t.missing.length > 6 ? "…" : ""}</Notice>}
      <Card title="Timeline" subtitle={`${formatMs(t.total_ms)} · ${t.entries.length} phrases · ${t.sample_rate} Hz`}
        action={<div className="flex items-center gap-3">
          <label className="flex items-center gap-2 text-xs text-muted">Zoom<input type="range" min={1} max={12} step={0.5} value={zoom} onChange={(e) => setZoom(Number(e.target.value))} aria-label="Timeline zoom" /></label>
          <button aria-label={playing ? "Pause" : "Play"} onClick={toggle} className="flex h-9 w-9 items-center justify-center rounded-full bg-accent text-accent-ink">{playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}</button>
          <span className="w-28 text-right text-xs tabular-nums text-muted">{formatMs(now)} / {formatMs(total)}</span>
        </div>}>
        <audio ref={audioRef} src={audioSrc} preload="auto" onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} onEnded={() => setPlaying(false)} onSeeked={() => audioRef.current && setNow(audioRef.current.currentTime * 1000)} />
        <div ref={scroller} className="overflow-x-auto scroll-thin rounded-xl border border-line bg-surface">
          <div className="relative cursor-pointer" style={{ width: pxWidth, height: HEIGHT + 28 }}
            onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); seek(Math.max(0, Math.min(total, ((e.clientX - r.left) / pxWidth) * total))); }}>
            {t.entries.map((e) => (
              <button key={e.id} aria-label={`Phrase ${e.id}`} onClick={(ev) => { ev.stopPropagation(); setSelected(e.id); seek(e.start_ms); }}
                title={`${e.id} · ${formatMs(e.start_ms)}–${formatMs(e.end_ms)}`}
                className={`absolute top-0 border-x text-left ${color(e.state)} ${selected === e.id ? "ring-2 ring-accent" : ""}`} style={{ left: xOf(e.start_ms), width: Math.max(2, xOf(e.end_ms) - xOf(e.start_ms)), height: HEIGHT }}>
                <span className="block truncate px-1 text-[10px] text-muted">{e.id}</span>
              </button>
            ))}
            <canvas ref={canvasRef} aria-label="Waveform of the assembled narration" className="pointer-events-none absolute left-0 top-0" style={{ width: pxWidth, height: HEIGHT }} />
            {t.scenes.filter((s) => s.start_ms != null).map((s) => (
              <div key={s.id} className="pointer-events-none absolute bottom-0 truncate border-l border-line px-1 text-[11px] text-muted" style={{ left: xOf(s.start_ms ?? 0), height: 24 }}>{s.key || s.title || "scene"}</div>
            ))}
            <div className="pointer-events-none absolute top-0 w-px bg-accent" style={{ left: xOf(now), height: HEIGHT + 28 }} />
          </div>
        </div>
        <div className={`mt-3 flex min-h-[3.25rem] items-center justify-center rounded-xl bg-raised px-4 py-2 text-center text-[15px] ${hasKhmer(caption) ? "khmer" : ""}`} aria-live="off">
          {caption || <span className="text-xs text-muted">Caption preview: play or click the timeline</span>}
        </div>
      </Card>
      <Card title="Phrase timing" subtitle="Clip boundaries are exact sample positions. Speech start/end is an amplitude estimate, not alignment.">
        <div className="max-h-80 overflow-auto scroll-thin">
          <table className="w-full text-left text-[13px] tabular-nums">
            <thead className="sticky top-0 bg-surface text-xs text-muted"><tr>{["Phrase", "State", "Start", "End", "Length", "Pause after", "Speech (est.)"].map((h) => <th key={h} className="pb-2 pr-3 font-medium">{h}</th>)}</tr></thead>
            <tbody>{t.entries.map((e) => (
              <tr key={e.id} className={`cursor-pointer border-t border-line ${selected === e.id ? "bg-raised" : ""}`} onClick={() => { setSelected(e.id); seek(e.start_ms); }}>
                <td className="py-1.5 pr-3 font-mono text-xs">{e.id}</td><td className="pr-3"><Badge tone={STATE_TONE[e.state]}>{STATE_LABEL[e.state]}</Badge></td>
                <td className="pr-3">{formatMs(e.start_ms)}</td><td className="pr-3">{formatMs(e.end_ms)}</td><td className="pr-3">{e.duration_ms} ms</td>
                <td className="pr-3">{e.pause_after_ms} ms{e.pause_kind === "scene" ? " (scene)" : ""}</td>
                <td className="pr-3 text-muted">{e.speech_start_ms == null ? "–" : `${formatMs(e.speech_start_ms)}–${formatMs(e.speech_end_ms)}`}</td>
              </tr>))}</tbody>
          </table>
        </div>
        <ul className="mt-3 list-disc space-y-1 pl-4 text-xs text-muted">{Object.values(t.accuracy).map((a) => <li key={a}>{a}</li>)}</ul>
      </Card>
    </div>
  );
}
