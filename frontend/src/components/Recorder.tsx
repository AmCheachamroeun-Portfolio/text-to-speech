import { Mic, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { formatDuration } from "@/lib/format";
import { Button, Notice } from "./ui";

interface Props { onRecorded: (file: File) => void; disabled?: boolean }

/** Records from the microphone locally in the browser. Nothing is uploaded anywhere except to this app's own backend. */
export function Recorder({ onRecorded, disabled }: Props) {
  const [state, setState] = useState<"idle" | "recording">("idle");
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const rec = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const stream = useRef<MediaStream | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | undefined>(undefined);

  useEffect(() => () => { clearInterval(timer.current); stream.current?.getTracks().forEach((t) => t.stop()); }, []);

  const start = async () => {
    setError(null);
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setError("This browser cannot record audio. Upload a recording file instead.");
      return;
    }
    try {
      // Raw, unprocessed capture gives the model the cleanest reference.
      stream.current = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
    } catch {
      setError("Microphone access was denied. Allow it in your browser settings, or upload a recording instead.");
      return;
    }
    chunks.current = [];
    const mr = new MediaRecorder(stream.current);
    rec.current = mr;
    mr.ondataavailable = (e) => e.data.size > 0 && chunks.current.push(e.data);
    mr.onstop = () => {
      clearInterval(timer.current);
      stream.current?.getTracks().forEach((t) => t.stop());
      const type = mr.mimeType || "audio/webm";
      const ext = type.includes("mp4") ? "m4a" : type.includes("ogg") ? "ogg" : "webm";
      onRecorded(new File([new Blob(chunks.current, { type })], `recording-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-")}.${ext}`, { type }));
      setState("idle");
    };
    mr.start(250);
    setElapsed(0);
    const t0 = Date.now();
    timer.current = setInterval(() => setElapsed((Date.now() - t0) / 1000), 200);
    setState("recording");
  };

  return (
    <div className="space-y-2">
      {state === "idle" ? (
        <Button onClick={() => void start()} disabled={disabled}><Mic className="h-4 w-4" /> Record with microphone</Button>
      ) : (
        <Button variant="danger" onClick={() => rec.current?.stop()}><Square className="h-4 w-4 fill-current" /> Stop · {formatDuration(elapsed)}</Button>
      )}
      {error && <Notice tone="warn">{error}</Notice>}
    </div>
  );
}
