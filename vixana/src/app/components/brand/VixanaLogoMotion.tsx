import { useEffect, useRef } from "react";
import { motion } from "motion/react";

const logoImgUrl = new URL("../../../imports/image.png", import.meta.url).href;

export function VixanaLogoMotion({ size = "compact", animate = false }: { size?: "compact" | "hero", animate?: boolean }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const targetHeight = size === "hero" ? 248 : 64;

  useEffect(() => {
    const image = new Image();
    image.onerror = () => {
      const canvas = canvasRef.current;
      if (!canvas) return;

      canvas.height = targetHeight;
      canvas.width = Math.round(targetHeight * 0.6);

      const context = canvas.getContext("2d");
      if (!context) return;

      context.clearRect(0, 0, canvas.width, canvas.height);
      context.fillStyle = "rgba(255,255,255,0.92)";
      context.font = `${Math.max(22, Math.round(targetHeight * 0.22))}px serif`;
      context.textAlign = "center";
      context.textBaseline = "middle";
      context.fillText("V", canvas.width / 2, canvas.height / 2);
    };
    image.onload = () => {
      const canvas = canvasRef.current;
      if (!canvas) return;

      const aspectRatio = image.naturalWidth / image.naturalHeight;
      canvas.height = targetHeight;
      canvas.width = Math.round(targetHeight * aspectRatio);

      const context = canvas.getContext("2d");
      if (!context) return;

      context.clearRect(0, 0, canvas.width, canvas.height);
      context.drawImage(image, 0, 0, canvas.width, canvas.height);

      const imageData = context.getImageData(0, 0, canvas.width, canvas.height);
      const pixels = imageData.data;

      for (let index = 0; index < pixels.length; index += 4) {
        const red = pixels[index];
        const green = pixels[index + 1];
        const blue = pixels[index + 2];
        const luminance = 0.299 * red + 0.587 * green + 0.114 * blue;

        if (luminance < 58) {
          pixels[index + 3] = 0;
          continue;
        }

        const normalized = Math.min(1, Math.max(0, (luminance - 58) / (255 - 58)));
        const alpha = Math.round(255 * Math.pow(normalized, 0.72));
        pixels[index] = 255;
        pixels[index + 1] = 255;
        pixels[index + 2] = 255;
        pixels[index + 3] = alpha;
      }

      context.putImageData(imageData, 0, 0);
    };

    image.src = logoImgUrl;
  }, [targetHeight]);

  return (
    <motion.div
      initial={animate ? { opacity: 0, y: 20 } : false}
      animate={animate ? { opacity: 1, y: 0 } : false}
      transition={{ duration: 1.2, ease: "easeOut" }}
    >
      <canvas
        ref={canvasRef}
        aria-label="Vixana Logo"
        className={size === "hero" ? "h-[18rem] w-auto drop-shadow-[0_0_18px_rgba(255,255,255,0.08)]" : "h-16 w-auto"}
      />
    </motion.div>
  );
}
