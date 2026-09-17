import { useMemo } from "react";
import { motion } from "motion/react";
import { StageId, STAGE_IDS } from "../../lib/timeline-mapper";

const brainNodes: Array<{ id: StageId; label: string; cx: number; cy: number }> = [
  { id: "data-reasoning", label: "Stage 1", cx: 50, cy: 16 },
  { id: "modeling-lab", label: "Stage 2", cx: 22, cy: 52 },
  { id: "advanced-lab", label: "Stage 3", cx: 78, cy: 52 },
  { id: "evaluation", label: "Eval", cx: 35, cy: 84 },
  { id: "export", label: "Export", cx: 65, cy: 84 },
];

const supervisorAgents = [
  "VixanaSupervisor",
  "MLReflectionAgent",
  "MLRankingTournamentAgent",
  "MLProximityAgent",
  "MLEvolutionAgent",
  "MLMetaReviewAgent",
];

function formatAgentLabel(agent: string) {
  return agent
    .replace(/^ML/, "")
    .replace(/Agent$/, "")
    .replace(/Supervisor$/, " Supervisor")
    .replace(/([a-z])([A-Z])/g, "$1 $2")
    .trim();
}

export function SwarmBrain({
  currentStage,
  status,
  activeAgents = [],
}: {
  currentStage: StageId;
  status: "idle" | "running" | "blocked" | "complete" | "failed";
  activeAgents?: string[];
}) {
  const isIdle = status === "idle";
  const isComplete = status === "complete";
  const currentIndex = isIdle ? -1 : STAGE_IDS.indexOf(currentStage);

  // Only show nodes that have been activated so far
  const activeNodes = useMemo(() => {
    if (isIdle) return [];
    return brainNodes.filter((_, idx) => idx <= currentIndex);
  }, [currentIndex, isIdle]);

  // Edges between activated nodes
  const activeEdges = useMemo(() => {
    const list = [];
    if (activeNodes.length < 2) return [];
    for (let i = 0; i < activeNodes.length - 1; i++) {
      const from = activeNodes[i];
      const to = activeNodes[i + 1];
      list.push({ id: `${from.id}-${to.id}`, from, to });
    }
    return list;
  }, [activeNodes]);

  // Signal path keyframes
  const signalKeyframes = useMemo(() => {
    if (activeNodes.length === 0) return { cx: [50], cy: [50] };
    return {
      cx: activeNodes.map(n => n.cx),
      cy: activeNodes.map(n => n.cy)
    };
  }, [activeNodes]);

  const orbitalAgents = useMemo(() => {
    const merged = Array.from(new Set([...supervisorAgents, ...activeAgents]));
    return merged.map((agent, index) => {
      const angle = ((Math.PI * 2) / merged.length) * index - Math.PI / 2;
      return {
        id: agent,
        label: formatAgentLabel(agent),
        left: 50 + Math.cos(angle) * 40,
        top: 50 + Math.sin(angle) * 40,
        delay: index * 0.08,
        highlighted:
          activeAgents.includes(agent) ||
          (status !== "idle" && supervisorAgents.includes(agent) && currentIndex >= STAGE_IDS.indexOf("modeling-lab")),
      };
    });
  }, [activeAgents, currentIndex, status]);

  return (
    <div className="flex h-full flex-col justify-center p-2">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <p className="text-[11px] uppercase tracking-[0.34em] text-white/34">Brain V2</p>
          <h3 className="mt-2 text-lg font-semibold text-white">Three-stage runtime</h3>
        </div>
        <div className={`rounded-full border px-3 py-1 text-[11px] ${
          status === "failed" || status === "blocked" ? "border-red-500/30 bg-red-500/10 text-red-400" :
          status === "complete" ? "border-white/18 bg-white/[0.05] text-white" :
          status === "running" ? "border-white/20 bg-white/[0.1] text-white animate-pulse" :
          "border-white/12 bg-white/[0.05] text-white/78"
        }`}>
          {status}
        </div>
      </div>

      <div className="relative mx-auto mt-6 flex aspect-square w-full max-w-[300px] items-center justify-center rounded-[2rem] border border-white/5 bg-[radial-gradient(circle_at_top,rgba(255,255,255,0.1),transparent_38%),linear-gradient(180deg,rgba(255,255,255,0.05),rgba(255,255,255,0.01))] p-4 shadow-[0_0_60px_rgba(255,255,255,0.06)]">
        <motion.div
          className="pointer-events-none absolute inset-5 rounded-full border border-white/8"
          animate={{ rotate: 360 }}
          transition={{ duration: 24, repeat: Infinity, ease: "linear" }}
        />
        <motion.div
          className="pointer-events-none absolute inset-[18%] rounded-full border border-white/[0.06]"
          animate={{ rotate: -360 }}
          transition={{ duration: 30, repeat: Infinity, ease: "linear" }}
        />
        {orbitalAgents.map((agent) => (
          <motion.div
            key={agent.id}
            className={`absolute z-10 rounded-full border px-2.5 py-1 text-[10px] uppercase tracking-[0.24em] backdrop-blur-md ${
              agent.highlighted
                ? "border-cyan-300/35 bg-cyan-300/10 text-cyan-50 shadow-[0_0_18px_rgba(103,232,249,0.18)]"
                : "border-white/10 bg-white/[0.04] text-white/45"
            }`}
            style={{
              left: `${agent.left}%`,
              top: `${agent.top}%`,
              transform: "translate(-50%, -50%)",
            }}
            animate={
              agent.highlighted
                ? { y: [0, -5, 0], opacity: [0.75, 1, 0.75] }
                : { opacity: [0.38, 0.58, 0.38] }
            }
            transition={{
              duration: agent.highlighted ? 3.6 : 4.8,
              delay: agent.delay,
              repeat: Infinity,
              ease: "easeInOut",
            }}
          >
            {agent.label}
          </motion.div>
        ))}

        {isIdle || isComplete ? (
          <div className="text-center space-y-2">
            <div
              className={`mx-auto h-12 w-12 rounded-full border ${
                isComplete ? "border-emerald-500/30 bg-emerald-500/10" : "border-white/10 bg-white/[0.02]"
              }`}
            />
            <p className="text-xs text-white/30 tracking-wider">
              {isComplete ? "Run complete" : "Awaiting activation"}
            </p>
            {!isComplete && (
              <p className="mx-auto max-w-[12rem] text-[11px] leading-5 text-white/24">
                Stage 3 stays locked until Stage 2 proves stuck evidence.
              </p>
            )}
          </div>
        ) : (
          <svg viewBox="0 0 100 100" className="w-full h-full overflow-visible">
            {/* Draw active connection lines */}
            {activeEdges.map(edge => (
              <motion.line
                key={edge.id}
                x1={edge.from.cx}
                y1={edge.from.cy}
                x2={edge.to.cx}
                y2={edge.to.cy}
                stroke="rgba(255,255,255,0.15)"
                strokeWidth="0.75"
                initial={{ pathLength: 0 }}
                animate={{ pathLength: 1 }}
                transition={{ duration: 0.5 }}
              />
            ))}

            {/* Signal pulse — only while actively running */}
            {activeNodes.length > 0 && status === "running" && (
              <motion.circle
                r="3"
                fill="#ffffff"
                style={{ filter: "drop-shadow(0 0 6px rgba(255,255,255,0.9))" }}
                animate={
                  activeNodes.length === 1
                    ? { scale: [1, 1.5, 1], opacity: [0.6, 1, 0.6] }
                    : { cx: signalKeyframes.cx, cy: signalKeyframes.cy }
                }
                transition={
                  activeNodes.length === 1
                    ? { duration: 1.5, repeat: Infinity, ease: "easeInOut" }
                    : {
                        duration: activeNodes.length * 0.8,
                        repeat: Infinity,
                        ease: "linear",
                      }
                }
                {...(activeNodes.length > 1 ? {} : { cx: activeNodes[0].cx, cy: activeNodes[0].cy })}
              />
            )}

            {/* Draw nodes */}
            {activeNodes.map((node, idx) => {
              const isCurrent = idx === activeNodes.length - 1;
              const isFailed = (status === "failed" || status === "blocked") && isCurrent;

              return (
                <g key={node.id}>
                  {/* Outer glow ring for active node */}
                  {isCurrent && status === "running" && (
                    <motion.circle
                      cx={node.cx}
                      cy={node.cy}
                      r="6"
                      fill="none"
                      stroke={isFailed ? "rgba(239, 68, 68, 0.4)" : "rgba(255, 255, 255, 0.4)"}
                      strokeWidth="0.75"
                      animate={{ scale: [1, 1.6], opacity: [1, 0] }}
                      transition={{ duration: 1.5, repeat: Infinity }}
                    />
                  )}

                  {/* Node Circle */}
                  <circle
                    cx={node.cx}
                    cy={node.cy}
                    r={isCurrent ? "3.5" : "2.5"}
                    fill={isFailed ? "#ef4444" : isCurrent ? "#ffffff" : "rgba(255, 255, 255, 0.5)"}
                    className="transition-all duration-300"
                  />

                  {/* Node Label */}
                  <text
                    x={node.cx}
                    y={node.cy + 7}
                    fontSize="3.5"
                    textAnchor="middle"
                    fill={isCurrent ? "#ffffff" : "rgba(255,255,255,0.4)"}
                    className="font-medium tracking-wide pointer-events-none select-none"
                  >
                    {node.label}
                  </text>
                </g>
              );
            })}
          </svg>
        )}
      </div>

      <div className="mt-4 grid grid-cols-2 gap-2 text-[11px] uppercase tracking-[0.24em] text-white/38">
        <div className="rounded-2xl border border-white/8 bg-white/[0.03] px-3 py-2">
          God supervisor
        </div>
        <div className="rounded-2xl border border-white/8 bg-white/[0.03] px-3 py-2 text-right">
          Stage 3 gated
        </div>
      </div>
    </div>
  );
}
