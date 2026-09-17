import { useState, useEffect } from "react";
import { Globe, RefreshCw, Sparkles, CheckCircle2, Maximize2 } from "lucide-react";

export function LiveBrowserView({ onClose }: { onClose?: () => void }) {
  const [url, setUrl] = useState("http://127.0.0.1:8760");
  const [thoughts, setThoughts] = useState<Array<{ title: string; desc: string; time: string; action: string }>>([
    {
      title: "Thought for 3s",
      desc: "Inspecting athletic biomechanics formulas (Speed Score, Burst Score) from Google Scholar and ArXiv domain publications.",
      time: "Just now",
      action: "Browser: Inspect active search page"
    }
  ]);

  useEffect(() => {
    const interval = setInterval(async () => {
      try {
        const res = await fetch("http://localhost:8760/api/browser_state");
        const data = await res.json();
        if (data?.url) {
          setUrl(data.url);
        }
        if (data?.thought && data.thought !== "Waiting for an agent research decision...") {
          setThoughts((prev) => {
            if (prev.length > 0 && prev[0].desc === data.thought) return prev;
            return [
              {
                title: "Thought for 2s",
                desc: data.thought,
                time: "Live",
                action: `Browser: ${data.action || 'Navigate'}`
              },
              ...prev.slice(0, 4)
            ];
          });
        }
      } catch {
        // Silently handle offline sandbox status
      }
    }, 4000);
    return () => clearInterval(interval);
  }, []);

  return (
    <div className="space-y-3 font-sans">
      {/* Sandbox Connection Bar */}
      <div className="flex items-center justify-between p-2.5 rounded-xl border border-white/10 bg-[#141417] text-xs">
        <div className="flex items-center gap-2 min-w-0">
          <Globe className="h-4 w-4 text-purple-400 shrink-0" />
          <span className="font-mono text-white/80 truncate">{url}</span>
        </div>
        <span className="text-[10px] text-emerald-400 bg-emerald-500/10 px-2 py-0.5 rounded-full border border-emerald-500/20 shrink-0">
          Sandbox Connected
        </span>
      </div>

      {/* Live Agent Thoughts Stream */}
      <div className="space-y-2.5 pt-1">
        <div className="flex items-center justify-between text-xs text-white/50 px-1">
          <span className="font-medium text-white/80 flex items-center gap-1.5">
            <Sparkles className="h-3.5 w-3.5 text-purple-400" />
            Live Agent Reasoning Stream
          </span>
        </div>

        {thoughts.map((t, idx) => (
          <div key={idx} className="rounded-xl border border-white/10 bg-[#141417] p-3 space-y-2">
            <div className="flex items-center justify-between text-[11px] text-white/40">
              <span className="font-semibold text-white/70">{t.title}</span>
              <span>{t.time}</span>
            </div>
            <p className="text-xs leading-relaxed text-white/80 font-mono bg-black/40 p-2 rounded border border-white/5">
              {t.desc}
            </p>
            <div className="flex items-center gap-1.5 text-[11px] text-purple-300 font-medium">
              <CheckCircle2 className="h-3 w-3 text-purple-400" />
              <span>{t.action}</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
