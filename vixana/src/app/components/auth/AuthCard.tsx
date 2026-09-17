import { useState } from "react";
import { LockKeyhole, ArrowRight } from "lucide-react";
import { motion } from "motion/react";
import { AuthMode } from "../../types/workspace";

export function AuthCard({
  mode,
  onModeChange,
  onSubmit,
}: {
  mode: AuthMode;
  onModeChange: (mode: AuthMode) => void;
  onSubmit: (email: string, displayName: string, password?: string) => Promise<void>;
}) {
  const [email, setEmail] = useState("amina@proficient.ai");
  const [password, setPassword] = useState("••••••••••••");
  const [displayName, setDisplayName] = useState("Dr. Amina Yusuf");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      await onSubmit(email, displayName, password);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <motion.section 
      initial={{ opacity: 0, x: 40 }}
      animate={{ opacity: 1, x: 0 }}
      transition={{ duration: 0.8, delay: 0.4, ease: "easeOut" }}
      className="relative w-full max-w-[540px] justify-self-end overflow-hidden rounded-[2rem] border border-white/10 bg-white/[0.045] p-8 shadow-[0_30px_120px_rgba(0,0,0,0.55)] backdrop-blur-2xl"
    >
      <div className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-white/30 to-transparent" />
      <div className="absolute right-8 top-8 rounded-full border border-white/10 bg-white/[0.04] p-3 text-white/50">
        <LockKeyhole className="h-5 w-5" />
      </div>
      <div className="mb-7 pr-16">
        <p className="text-[11px] uppercase tracking-[0.32em] text-white/35">Secure access</p>
        <h2 className="mt-4 max-w-[18rem] text-[3rem] font-semibold leading-[1.06] text-white">
          {mode === "signin" ? "Sign in to your workspace" : "Create your Proficient account"}
        </h2>
      </div>

      <form className="space-y-5" onSubmit={handleSubmit}>
        <label className="block space-y-2.5">
          <span className="text-sm text-white/56">{mode === "signin" ? "Email or username" : "Work email"}</span>
          <input
            className="w-full rounded-2xl border border-white/10 bg-black/30 px-5 py-3.5 text-[1.04rem] text-white outline-none transition focus:border-white/40 focus:bg-black/40"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </label>

        <label className="block space-y-2.5">
          <span className="text-sm text-white/56">{mode === "signin" ? "Password" : "Create password"}</span>
          <input
            type="password"
            className="w-full rounded-2xl border border-white/10 bg-black/30 px-5 py-3.5 text-[1.04rem] text-white outline-none transition focus:border-white/40 focus:bg-black/40"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>

        {mode === "signup" && (
          <label className="block space-y-2.5">
            <span className="text-sm text-white/56">Display name</span>
            <input
              className="w-full rounded-2xl border border-white/10 bg-black/30 px-5 py-3.5 text-[1.04rem] text-white outline-none transition focus:border-white/40 focus:bg-black/40"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
            />
          </label>
        )}

        {error && (
          <div className="text-red-400 text-sm mt-2">{error}</div>
        )}

        {mode === "signin" && (
          <div className="flex justify-end">
            <button type="button" className="text-sm text-white/40 hover:text-white/60 transition" onClick={() => alert("Password reset is not available yet in the current local-first backend.")}>
              Forgot password?
            </button>
          </div>
        )}

        <button
          type="submit"
          disabled={loading}
          className="mt-2 flex w-full items-center justify-center gap-3 rounded-2xl bg-white px-5 py-3.5 text-[1.04rem] font-semibold text-black transition hover:scale-[1.01] disabled:opacity-50"
        >
          {loading ? "Processing..." : mode === "signin" ? "Sign in" : "Create account"}
          <ArrowRight className="h-4 w-4" />
        </button>
      </form>

      <div className="mt-6 flex items-center justify-between border-t border-white/10 pt-6">
        <p className="text-sm text-white/48">
          {mode === "signin" ? "No account yet?" : "Already have an account?"}
        </p>
        <button
          type="button"
          onClick={() => onModeChange(mode === "signin" ? "signup" : "signin")}
          className="rounded-full border border-white/10 bg-white/[0.03] px-4 py-2 text-sm text-white/85 transition hover:border-white/20 hover:bg-white/[0.06]"
        >
          {mode === "signin" ? "Create account" : "Sign in"}
        </button>
      </div>
    </motion.section>
  );
}
