import { useMemo } from "react";
import { motion } from "motion/react";
import { useAppearancePrefs } from "../../hooks/useAppearancePrefs";

export type BackgroundMode = "idle" | "thinking" | "training" | "blocked" | "complete";

export function LivingBackground({ mode = "idle" }: { mode?: BackgroundMode }) {
  // Use a fallback user id for prefs if needed, or pass it down. Assuming "default" here for standalone.
  const { isReducedMotion } = useAppearancePrefs("default");
  const reduced = isReducedMotion();

  const glowColors = {
    idle: "rgba(255,255,255,0.08)",
    thinking: "rgba(255,255,255,0.15)",
    training: "rgba(255,255,255,0.12)",
    blocked: "rgba(255,100,50,0.15)",
    complete: "rgba(255,255,255,0.22)",
  };

  const currentColor = glowColors[mode] || glowColors.idle;
  const isActiveMotion = mode === "training" || mode === "thinking";

  return (
    <div className="pointer-events-none fixed inset-0 overflow-hidden bg-[#020202] z-[-1]">
      <motion.div
        className="absolute inset-0"
        initial={false}
        animate={{
          background: `radial-gradient(circle at 50% 12%, ${currentColor}, transparent 20%), radial-gradient(circle at 50% 42%, rgba(255,255,255,0.04), transparent 30%), linear-gradient(180deg, rgba(255,255,255,0.01), transparent 35%)`,
        }}
        transition={{ duration: 2, ease: "easeInOut" }}
      />
      
      {/* 3D Liquid/Glossy Glass Bubble */}
      {!reduced && (
        <motion.div
          className="absolute pointer-events-none"
          initial={{ top: "50%", left: "50%" }}
          animate={
            isActiveMotion
              ? {
                  top: ["40%", "60%", "45%", "55%", "40%"],
                  left: ["35%", "65%", "55%", "45%", "35%"],
                  scale: [1.1, 1.35, 1.2, 1.4, 1.1],
                  opacity: [0.65, 0.9, 0.75, 0.95, 0.65],
                }
              : {
                  top: "50%",
                  left: "50%",
                  scale: mode === "complete" ? 1.05 : 0.98,
                  opacity: mode === "complete" ? 0.5 : 0.38,
                }
          }
          transition={
            isActiveMotion
              ? { duration: 10, repeat: Infinity, ease: "easeInOut" }
              : { duration: 1.2, ease: "easeOut" }
          }
          style={{
            width: "38vw",
            height: "38vw",
            maxWidth: "600px",
            maxHeight: "600px",
            minWidth: "300px",
            minHeight: "300px",
            transform: "translate(-50%, -50%)",
          }}
        >
          {/* Inner morphing organic bubble */}
          <motion.div
            className="w-full h-full relative"
            animate={{
              borderRadius: [
                "42% 58% 70% 30% / 45% 45% 55% 55%",
                "70% 30% 52% 48% / 60% 40% 60% 40%",
                "50% 50% 38% 62% / 40% 60% 40% 60%",
                "42% 58% 70% 30% / 45% 45% 55% 55%"
              ]
            }}
            transition={{
              duration: isActiveMotion ? 8 : 0,
              repeat: isActiveMotion ? Infinity : 0,
              ease: "easeInOut",
            }}
            style={{
              // Glassmorphism and 3D lighting styling
              background: "radial-gradient(circle at 30% 30%, rgba(255, 255, 255, 0.28) 0%, rgba(255, 255, 255, 0.08) 35%, rgba(0, 0, 0, 0.3) 70%, rgba(0, 0, 0, 0.6) 100%)",
              border: "1px solid rgba(255, 255, 255, 0.35)",
              boxShadow: `
                inset 0 15px 30px rgba(255, 255, 255, 0.5), 
                inset 10px 0 15px rgba(255, 255, 255, 0.15), 
                inset -15px 0 25px rgba(0, 0, 0, 0.55), 
                inset 0 -20px 30px rgba(255, 255, 255, 0.1),
                0 20px 50px rgba(255, 255, 255, 0.05),
                0 0 100px rgba(255, 255, 255, 0.03)
              `,
              backdropFilter: "blur(4px)",
            }}
          >
            {/* Glossy top reflection glare */}
            <div 
              className="absolute top-[8%] left-[12%] w-[35%] h-[18%] bg-white/40 rounded-full rotate-[-15deg] blur-[1px]"
              style={{
                background: "linear-gradient(180deg, rgba(255,255,255,0.6) 0%, rgba(255,255,255,0) 100%)"
              }}
            />
            {/* Glossy secondary bottom light bounce */}
            <div 
              className="absolute bottom-[10%] right-[15%] w-[25%] h-[12%] bg-white/10 rounded-full rotate-[30deg] blur-[2px]"
            />
          </motion.div>
        </motion.div>
      )}

      {!reduced && (mode === "thinking" || mode === "training") && (
        <motion.div
          className="absolute inset-0 opacity-50"
          animate={{
            backgroundPosition: ["0% 0%", "100% 100%"],
          }}
          transition={{
            duration: 20,
            repeat: Infinity,
            repeatType: "reverse",
            ease: "linear",
          }}
          style={{
            backgroundImage: "radial-gradient(circle at 20% 18%, rgba(255,255,255,0.1)_0, transparent 1.5px), radial-gradient(circle at 72% 14%, rgba(255,255,255,0.1)_0, transparent 1.5px)",
            backgroundSize: "320px 320px, 400px 400px",
          }}
        />
      )}

      {reduced && (
        <div 
          className="absolute inset-0 opacity-30"
          style={{
            backgroundImage: "radial-gradient(circle at 20% 18%, rgba(255,255,255,0.1)_0, transparent 1.5px)",
            backgroundSize: "320px 320px",
          }}
        />
      )}
    </div>
  );
}
