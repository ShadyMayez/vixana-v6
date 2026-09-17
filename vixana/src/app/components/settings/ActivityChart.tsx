import { useMemo } from "react";
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from "recharts";
import { WorkspaceSession } from "../../types/workspace";

export function ActivityChart({ sessions }: { sessions: WorkspaceSession[] }) {
  const data = useMemo(() => {
    const counts: Record<string, { completed: number; blocked: number }> = {};
    
    // Last 6 months
    for (let i = 5; i >= 0; i--) {
      const d = new Date();
      d.setMonth(d.getMonth() - i);
      const key = d.toLocaleString('default', { month: 'short' });
      counts[key] = { completed: 0, blocked: 0 };
    }

    sessions.forEach(s => {
      const d = new Date(s.createdAt);
      const key = d.toLocaleString('default', { month: 'short' });
      if (counts[key]) {
        if (s.status === "completed") counts[key].completed++;
        else if (s.status === "blocked" || s.status === "failed") counts[key].blocked++;
      }
    });

    return Object.entries(counts).map(([name, vals]) => ({
      name,
      completed: vals.completed,
      blocked: vals.blocked
    }));
  }, [sessions]);

  return (
    <div className="h-64 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.1)" vertical={false} />
          <XAxis 
            dataKey="name" 
            stroke="rgba(255,255,255,0.4)" 
            tick={{ fill: "rgba(255,255,255,0.4)", fontSize: 12 }} 
            axisLine={false}
            tickLine={false}
          />
          <YAxis 
            stroke="rgba(255,255,255,0.4)" 
            tick={{ fill: "rgba(255,255,255,0.4)", fontSize: 12 }} 
            axisLine={false}
            tickLine={false}
            allowDecimals={false}
          />
          <Tooltip 
            cursor={{ fill: "rgba(255,255,255,0.05)" }}
            contentStyle={{ backgroundColor: "#111", border: "1px solid rgba(255,255,255,0.1)", borderRadius: "8px" }}
          />
          <Bar dataKey="completed" name="Completed" stackId="a" fill="#ffffff" radius={[0, 0, 4, 4]} />
          <Bar dataKey="blocked" name="Blocked/Failed" stackId="a" fill="#ef4444" radius={[4, 4, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
