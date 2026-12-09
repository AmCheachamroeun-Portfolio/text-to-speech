import { Pause, Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import WaveSurfer from "wavesurfer.js";
import { formatDuration } from "@/lib/format";
import { Button } from "./ui";

interface Props {
  audioUrl: string;
  /** Endpoint returning {duration_s, peaks[]}; avoids decoding long audio in the browser. */
  peaksUrl?: string;
  height?: number;
  onReady?: (durationS: number) => void;
  onTime?: (t: number) => void;
}

function cssVar(name: string): string {
  return `rgb(${getComputedStyle(document.documentElement).getPropertyValue(name).trim().replace(/ /g, ",")})`;
}

export function Waveform({ audioUrl, peaksUrl, height = 72, onReady, onTime }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const ws = useRef<WaveSurfer | null>(null);
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const cbs = useRef({ onReady, onTime });
  cbs.current = { onReady, onTime };

  useEffect(() => {
    let cancelled = false;
    let instance: WaveSurfer | null = null;
    setError(null);
    setPlaying(false);
    setTime(0);
    (async () => {
      let peaks: number[] | undefined;
      let dur: number | undefined;
      if (peaksUrl) {
        try {
          const r = await fetch(peaksUrl);
          if (r.ok) {
            const j = (await r.json()) as { peaks: number[]; duration_s: number };
            peaks = j.peaks;
            dur = j.duration_s;
          }
        } catch {
          /* fall back to decoding */
        }
      }
      if (cancelled || !host.current) return;
      instance = WaveSurfer.create({
        container: host.current,
        url: audioUrl,
        height,
        waveColor: cssVar("--faint"),
        progressColor: cssVar("--accent"),
        cursorColor: cssVar("--ink"),
        barWidth: 2, barGap: 2, barRadius: 2, normalize: true,
        ...(peaks && dur ? { peaks: [peaks], duration: dur } : {}),
      });
      ws.current = instance;
      instance.on("ready", (d) => { setDuration(d); cbs.current.onReady?.(d); });
      instance.on("timeupdate", (t) => { setTime(t); cbs.current.onTime?.(t); });
      instance.on("play", () => setPlaying(true));
      instance.on("pause", () => setPlaying(false));
      instance.on("finish", () => setPlaying(false));
      instance.on("error", () => setError("This audio could not be played."));
    })();
    return () => {
      cancelled = true;
      instance?.destroy();
      ws.current = null;
    };
  }, [audioUrl, peaksUrl, height]);

  return (
    <div className="flex items-center gap-3 rounded-xl border border-line bg-raised px-3 py-2">
      <Button size="sm" variant="primary" aria-label={playing ? "Pause" : "Play"} onClick={() => void ws.current?.playPause()} className="!h-9 !w-9 !rounded-full !p-0">
        {playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
      </Button>
      <div className="min-w-0 flex-1">
        <div ref={host} aria-label="Audio waveform" />
        {error && <p className="text-xs text-bad">{error}</p>}
      </div>
      <span className="w-24 shrink-0 text-right text-xs tabular-nums text-muted">{formatDuration(time)} / {formatDuration(duration)}</span>
    </div>
  );
}
