import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { motion, AnimatePresence } from "motion/react";
import { LivingBackground } from "../components/background/LivingBackground";
import { VixanaLogoMotion } from "../components/brand/VixanaLogoMotion";
import { AuthCard } from "../components/auth/AuthCard";
import { useAuthSession } from "../hooks/useAuthSession";
import { AuthMode } from "../types/workspace";

export function LoginPage() {
  const [authMode, setAuthMode] = useState<AuthMode>("signin");
  const { login, signup } = useAuthSession();
  const navigate = useNavigate();
  const [transitioning, setTransitioning] = useState(false);

  const handleSubmit = async (email: string, displayName: string, password?: string) => {
    if (authMode === "signin") {
      await login(email, password);
    } else {
      await signup(email, displayName, password);
    }
    setTransitioning(true);
    setTimeout(() => {
      navigate("/workspace");
    }, 800);
  };

  return (
    <div className="relative min-h-screen overflow-hidden bg-[#020203] text-white">
      <LivingBackground mode="idle" />
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_top,rgba(255,255,255,0.1),transparent_30%),linear-gradient(180deg,rgba(255,255,255,0.02),transparent_40%)]" />
      
      <AnimatePresence>
        {!transitioning && (
          <motion.div 
            exit={{ scale: 1.1, opacity: 0 }}
            transition={{ duration: 0.8, ease: "easeInOut" }}
            className="relative mx-auto flex min-h-screen max-w-[1480px] items-center justify-center px-8 py-8"
          >
            <div className="grid w-full max-w-[1420px] gap-10 lg:grid-cols-[1.12fr_0.88fr] lg:items-center">
              <section className="-translate-x-4 flex max-w-[900px] flex-col justify-center">
                <div className="mb-7 flex items-center gap-7">
                  <VixanaLogoMotion size="hero" animate={true} />
                  <motion.div
                    initial={{ opacity: 0, x: -20 }}
                    animate={{ opacity: 1, x: 0 }}
                    transition={{ duration: 1, delay: 0.2 }}
                  >
                    <p className="mb-2 text-[11px] uppercase tracking-[0.42em] text-white/34">Proficient</p>
                    <h1 className="bg-gradient-to-b from-white via-white/90 to-white/45 bg-clip-text font-['Cinzel'] text-[clamp(4.3rem,8.15vw,7rem)] tracking-[0.24em] text-transparent drop-shadow-[0_0_20px_rgba(255,255,255,0.08)]">
                      VIXANA
                    </h1>
                  </motion.div>
                </div>
                <motion.div
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  transition={{ duration: 1, delay: 0.4 }}
                >
                  <p className="max-w-[44rem] text-[1.02rem] leading-[1.85] text-white/62">
                    A private local-first AutoML cockpit for examiners, operators, and model strategists. Authenticate, load your
                    files, and inspect every live hypothesis, training move, and outcome from a single black-glass workspace.
                  </p>
                  <div className="mt-8 flex flex-wrap gap-3">
                    <span className="inline-flex items-center gap-2 rounded-full border border-white/12 bg-white/[0.04] px-3 py-1 text-[11px] font-medium text-white/82">Local execution only</span>
                    <span className="inline-flex items-center gap-2 rounded-full border border-white/12 bg-white/[0.04] px-3 py-1 text-[11px] font-medium text-white/82">Hypothesis traceable</span>
                    <span className="inline-flex items-center gap-2 rounded-full border border-white/12 bg-white/[0.04] px-3 py-1 text-[11px] font-medium text-white/82">Examiner-visible reasoning</span>
                  </div>
                </motion.div>
              </section>

              <AuthCard mode={authMode} onModeChange={setAuthMode} onSubmit={handleSubmit} />
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
