import { BrainCircuit, AlertCircle, CheckCircle2, ChevronRight, TerminalSquare } from "lucide-react";
import * as Collapsible from "@radix-ui/react-collapsible";
import { TimelineStage } from "../../types/workspace";
import { motion, AnimatePresence } from "motion/react";

export function ReasoningStageCard({
  stage,
  isOpen,
  onOpenChange,
}: {
  stage: TimelineStage;
  isOpen: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const isFailed = stage.status === "failed";
  const isComplete = stage.status === "complete";
  const isBlocked = stage.status === "blocked";
  const isRunning = stage.status === "running";
  const isIdle = stage.status === "idle";
  const isWarning = stage.status === "warning";

  return (
    <Collapsible.Root
      open={isOpen}
      onOpenChange={(open) => {
        if (!isIdle) onOpenChange(open);
      }}
      className={`w-full rounded-[1.55rem] border transition-all duration-300 ${
        isOpen
          ? "border-white/18 bg-white/[0.08]"
          : isFailed || isBlocked
            ? "border-red-500/30 bg-red-500/5"
            : isWarning
              ? "border-amber-400/25 bg-amber-400/[0.07]"
              : isComplete
              ? "border-white/12 bg-white/[0.04]"
              : isRunning
                ? "border-white/16 bg-white/[0.06]"
                : "border-white/5 bg-transparent opacity-50 grayscale"
      }`}
    >
      <Collapsible.Trigger className="flex w-full items-center gap-4 px-5 py-4 text-left outline-none cursor-pointer disabled:cursor-not-allowed" disabled={isIdle}>
        <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full border ${
          isFailed || isBlocked ? "border-red-500/40 bg-red-500/10 text-red-400" :
          isWarning ? "border-amber-300/35 bg-amber-300/10 text-amber-200" :
          isComplete ? "border-white/12 bg-white/[0.05] text-white/60" :
          isRunning ? "border-white/40 bg-white/[0.1] text-white shadow-[0_0_15px_rgba(255,255,255,0.1)]" :
          "border-white/10 bg-transparent text-white/30"
        }`}>
          {isFailed || isBlocked || isWarning ? <AlertCircle className="h-5 w-5" /> : isComplete ? <CheckCircle2 className="h-5 w-5" /> : <BrainCircuit className={`h-5 w-5 ${isRunning ? "animate-pulse" : ""}`} />}
        </div>
        
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2">
            <h3 className="text-[1.05rem] font-semibold text-white truncate">{stage.title}</h3>
            {stage.timestampLabel && <span className="text-[10px] uppercase tracking-wider text-white/40">{stage.timestampLabel}</span>}
          </div>
          <p className="mt-1 text-sm text-white/60 truncate">{stage.summary || (isIdle ? "Waiting..." : "Processing...")}</p>
        </div>

        <div className="flex items-center gap-3">
          <span className={`text-[10px] uppercase tracking-[0.2em] ${
            isFailed || isBlocked ? "text-red-400" : isWarning ? "text-amber-200" : isRunning ? "text-white/80" : "text-white/30"
          }`}>
            {stage.status}
          </span>
          <ChevronRight className={`h-5 w-5 text-white/30 transition-transform ${isOpen ? "rotate-90" : ""}`} />
        </div>
      </Collapsible.Trigger>

      <AnimatePresence initial={false}>
        {isOpen && (
          <Collapsible.Content forceMount asChild>
            <motion.div
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: "auto", opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              transition={{ duration: 0.3, ease: "easeInOut" }}
              className="overflow-hidden"
            >
              <div className="px-5 pb-5 pt-1 space-y-4">
                {stage.warnings.length > 0 && (
                  <div className="rounded-xl border border-red-500/20 bg-red-500/10 p-4">
                    <h4 className="text-sm font-semibold text-red-400 mb-2">Attention Required</h4>
                    <ul className="list-disc list-inside space-y-1 text-sm text-red-200/80">
                      {stage.warnings.map((w, i) => <li key={i}>{w}</li>)}
                    </ul>
                  </div>
                )}
                
                {stage.actions && stage.actions.length > 0 && (
                  <div className="flex flex-wrap gap-2">
                    {stage.actions.map(action => (
                      <button
                        key={action.label}
                        disabled={!action.enabled}
                        className={`px-3 py-2 text-sm rounded-xl transition ${
                          action.kind === "primary" ? "bg-white text-black hover:bg-white/90" :
                          action.kind === "secondary" ? "border border-white/20 bg-white/5 hover:bg-white/10 text-white" :
                          "text-white/50 hover:text-white/80"
                        } disabled:opacity-50`}
                      >
                        {action.label}
                      </button>
                    ))}
                  </div>
                )}

                {stage.body && (
                  <div className="rounded-xl border border-cyan-300/15 bg-cyan-300/[0.06] p-4 text-sm leading-relaxed text-cyan-50/80">
                    {stage.body}
                  </div>
                )}

                {stage.rawOutput.length > 0 && (
                  <div className="w-full">
                    <div className="flex items-center gap-2 text-xs uppercase tracking-wider text-white/40 py-2">
                      <TerminalSquare className="h-4 w-4" />
                      Stage log ({stage.rawOutput.length} lines)
                    </div>
                    <div className="rounded-xl border border-white/10 bg-black/50 p-4 font-mono text-[12px] leading-relaxed text-white/60 max-h-[250px] overflow-y-auto">
                      {stage.rawOutput.map((line, i) => (
                        <div key={`${stage.id}-${i}`} className="flex gap-3">
                          <span className="select-none opacity-30 w-6 text-right shrink-0">{i + 1}</span>
                          <span className="whitespace-pre-wrap break-all">{line}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </motion.div>
          </Collapsible.Content>
        )}
      </AnimatePresence>
    </Collapsible.Root>
  );
}
