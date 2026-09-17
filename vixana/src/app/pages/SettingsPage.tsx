import { useAuthSession } from "../hooks/useAuthSession";
import { useWorkspaceSessions } from "../hooks/useWorkspaceSessions";
import { useHealth } from "../hooks/useHealth";
import { useAppearancePrefs } from "../hooks/useAppearancePrefs";
import { UserStats, ModelHistoryTable } from "../components/settings/SettingsComponents";
import { ActivityChart } from "../components/settings/ActivityChart";
import { LogOut } from "lucide-react";
import { useNavigate } from "react-router-dom";

export function SettingsPage() {
  const { session, logout } = useAuthSession();
  const { sessions } = useWorkspaceSessions();
  const { health } = useHealth();
  const { prefs, updatePrefs } = useAppearancePrefs(session?.id || "default");
  const navigate = useNavigate();

  const handleLogout = () => {
    logout();
    navigate("/login");
  };

  return (
    <div className="flex-1 flex flex-col h-screen overflow-hidden">
      <div className="border-b border-white/8 px-8 py-5 shrink-0">
        <div className="flex items-center justify-between">
          <div>
            <p className="text-[11px] uppercase tracking-[0.34em] text-white/30">User Preferences</p>
            <h1 className="mt-3 text-[2rem] font-semibold tracking-[-0.03em] text-white">Settings</h1>
          </div>
          <button
            onClick={handleLogout}
            className="flex items-center gap-2 rounded-xl border border-red-500/20 bg-red-500/10 px-4 py-2 text-sm text-red-400 hover:bg-red-500/20 transition"
          >
            <LogOut className="h-4 w-4" /> Sign out
          </button>
        </div>
      </div>

      <div className="flex-1 overflow-auto px-8 py-8 space-y-10 max-w-5xl">
        <section>
          <h2 className="text-xl font-semibold text-white mb-6">Profile</h2>
          <div className="rounded-[1.5rem] border border-white/10 bg-black/30 p-6 flex flex-col gap-4 max-w-md">
            <div>
              <p className="text-[11px] uppercase tracking-wider text-white/40 mb-1">Display Name</p>
              <p className="text-white text-lg">{session?.display_name}</p>
            </div>
            <div>
              <p className="text-[11px] uppercase tracking-wider text-white/40 mb-1">Email</p>
              <p className="text-white text-lg">{session?.email}</p>
            </div>
          </div>
        </section>

        <section>
          <h2 className="text-xl font-semibold text-white mb-6">Activity Dashboard</h2>
          <UserStats sessions={sessions} />
          <div className="mt-8 rounded-[1.5rem] border border-white/10 bg-black/30 p-6 max-w-4xl">
            <h3 className="text-sm font-semibold text-white mb-4">6-Month Activity</h3>
            <ActivityChart sessions={sessions} />
          </div>
        </section>

        <section>
          <h2 className="text-xl font-semibold text-white mb-6">Model History</h2>
          <div className="rounded-[1.5rem] border border-white/10 bg-black/30 overflow-hidden">
            <ModelHistoryTable sessions={sessions} />
          </div>
        </section>

        <section>
          <h2 className="text-xl font-semibold text-white mb-6">Runtime Settings</h2>
          <div className="rounded-[1.5rem] border border-white/10 bg-black/30 p-6 space-y-4 max-w-xl">
            <div className="flex items-center justify-between border-b border-white/10 pb-4">
              <div>
                <p className="text-white">Active Provider</p>
                <p className="text-sm text-white/50">Current model reasoning backend</p>
              </div>
              <p className="text-white/80">{health?.ollama ? "Ollama Local" : "Offline"}</p>
            </div>
            <div className="flex items-center justify-between pb-2">
              <div>
                <p className="text-white">Hardware Acceleration</p>
                <p className="text-sm text-white/50">Current compute resource</p>
              </div>
              <p className="text-white/80">{health?.gpu_available ? "GPU Available" : "CPU Only"}</p>
            </div>
          </div>
        </section>

        <section>
          <h2 className="text-xl font-semibold text-white mb-6">Appearance</h2>
          <div className="rounded-[1.5rem] border border-white/10 bg-black/30 p-6 space-y-6 max-w-xl">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-white">Task Intent Default</p>
                <p className="text-sm text-white/50">Initial task type for new sessions</p>
              </div>
              <select
                className="bg-black/40 border border-white/10 rounded-lg px-3 py-2 text-white outline-none"
                value={prefs.taskDefault}
                onChange={(e) => updatePrefs({ taskDefault: e.target.value as any })}
              >
                <option value="classification">Classification</option>
                <option value="regression">Regression</option>
                <option value="timeseries">Time Series</option>
              </select>
            </div>

            <div className="flex items-center justify-between">
              <div>
                <p className="text-white">Motion Intensity</p>
                <p className="text-sm text-white/50">Controls background animations</p>
              </div>
              <select
                className="bg-black/40 border border-white/10 rounded-lg px-3 py-2 text-white outline-none"
                value={prefs.motionIntensity}
                onChange={(e) => updatePrefs({ motionIntensity: e.target.value as any })}
              >
                <option value="full">Full Motion</option>
                <option value="reduced">Reduced Motion</option>
              </select>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
