import { useState, useEffect } from "react";
import { TimelineStage } from "../../types/workspace";
import { ReasoningStageCard } from "./ReasoningStageCard";

export function ReasoningTimeline({ stages }: { stages: TimelineStage[] }) {
  const [openStageId, setOpenStageId] = useState<string | null>(null);

  const [prevActiveStageId, setPrevActiveStageId] = useState<string | null>(null);

  // Auto-open only when active stage changes or on initial load
  useEffect(() => {
    const activeStage = stages.find((s) => s.status === "blocked" || s.status === "failed" || s.status === "running");
    const activeId = activeStage?.id || null;

    if (activeId !== prevActiveStageId) {
      setPrevActiveStageId(activeId);
      if (activeId) {
        setOpenStageId(activeId);
      }
    } else if (!openStageId && !prevActiveStageId && stages.length > 0) {
      const lastComplete = [...stages].reverse().find((s) => s.status === "complete");
      if (lastComplete) {
        setOpenStageId(lastComplete.id);
        setPrevActiveStageId(lastComplete.id);
      }
    }
  }, [stages, openStageId, prevActiveStageId]);

  return (
    <div className="space-y-3">
      {stages.map((stage) => (
        <ReasoningStageCard
          key={stage.id}
          stage={stage}
          isOpen={openStageId === stage.id}
          onOpenChange={(open) => {
            if (open) setOpenStageId(stage.id);
            else if (openStageId === stage.id) setOpenStageId(null);
          }}
        />
      ))}
    </div>
  );
}
