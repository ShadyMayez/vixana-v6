import { useEffect, useRef } from "react";
import { readTheme, THEME_EVENT } from "../lib/theme";

/** Ultra-light 3-layer GPU-composited NeuralSphere:
 *   1) Static sphere backdrop canvas (painted ONCE on resize/theme change -> 0% CPU per frame)
 *   2) Rotating data-block ring + resting outer bars canvas (painted ONCE, rotated by GPU compositor via CSS transform -> 0% CPU pixel blits)
 *   3) Transparent dynamic FX canvas (draws ONLY the 2-3 active glowing fiber streams & activated bar flares)
 *
 *  Pauses immediately during scroll, when scrolled out of view, or when the tab/window is hidden or closed. */
export function NeuralSphere({ activity = 0.35, className }: { activity?: number; className?: string }) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const bgRef = useRef<HTMLCanvasElement>(null);
  const ringRef = useRef<HTMLCanvasElement>(null);
  const fxRef = useRef<HTMLCanvasElement>(null);
  const level = useRef(activity);
  level.current = activity;

  useEffect(() => {
    const wrap = wrapRef.current;
    const bgEl = bgRef.current;
    const ringEl = ringRef.current;
    const fxEl = fxRef.current;
    const fxCtx = fxEl?.getContext("2d", { alpha: true });
    if (!wrap || !bgEl || !ringEl || !fxEl || !fxCtx) return; // no canvas (tests)

    const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    let scene: Scene | null = null;
    let frame = 0;
    let visible = true;
    let scrolling = false;
    let scrollTimer = 0;
    let tabVisible = typeof document === "undefined" ? true : document.visibilityState !== "hidden";
    let last = performance.now();
    let lastDraw = 0;
    let clock = 0;
    // 60 fps when this computer keeps up; when it does not (a busy machine), every second frame: a fixed cadence,
    // never an uneven one. The ring turns on the graphics card in both cases (below), so it is smooth either way.
    let lastStep = performance.now();
    let everyOther = false;
    let skip = false;
    let tally = 0;
    let workMs = 0;
    let gapMs = 0;
    const gaze = new Gaze(mulberry32(90210));

    const applyRingTransform = (s: Scene) => {
      ringEl.style.transform = `translate3d(${s.cx}px, ${s.cy}px, 0) rotate(${s.turn}rad)`;
    };
    const resize = () => {
      const box = wrap.getBoundingClientRect();
      if (box.width < 2 || box.height < 2) return;
      const w = Math.round(box.width);
      const h = Math.round(box.height);
      const light = readTheme() === "light";

      bgEl.width = w;
      bgEl.height = h;
      fxEl.width = w;
      fxEl.height = h;

      const keep = scene?.turn ?? 0; // a resize or a theme change must not make the ring jump
      scene = buildScene(bgEl, ringEl, w, h, light);
      scene.turn = keep;
      ringEl.style.width = `${scene.ringSize}px`;
      ringEl.style.height = `${scene.ringSize}px`;
      ringEl.style.left = `${-scene.ringSize / 2}px`;
      ringEl.style.top = `${-scene.ringSize / 2}px`;
      applyRingTransform(scene);

      if (still) {
        for (let i = 0; i < 4; i++) turnOn(scene, -0.18 - i * 0.14);
        let activated = 0;
        for (const ob of scene.outerBars) {
          if (Math.abs(screenAngle(scene, ob.centre)) < scene.span * 0.75 && activated < 3) {
            ob.energy = 0.85;
            ob.pulse = 0.85;
            ob.wave = 0.25 + activated * 0.22;
            activated++;
          }
        }
        drawFx(fxCtx, scene, 0);
      } else {
        drawFx(fxCtx, scene, clock);
      }
    };

    const tick = (now: number) => {
      frame = requestAnimationFrame(tick);
      if (!scene || !visible || !tabVisible || scrolling) {
        last = now;
        return;
      }
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      // the ring moves on every frame (a transform only: nearly free) the way someone looking would move it
      scene.turn += gaze.next(dt) * dt;
      applyRingTransform(scene);
      clock += dt;
      if (now - lastDraw < 15.5) return; // never faster than ~60 fps, even on a 144 Hz screen
      if (everyOther && (skip = !skip)) return;
      gapMs += now - lastDraw;
      lastDraw = now;
      const stepDt = Math.min(0.05, (now - lastStep) / 1000);
      lastStep = now;
      const began = performance.now();
      step(scene, clock, stepDt, level.current * gaze.energy());
      drawFx(fxCtx, scene, clock);
      workMs += performance.now() - began;
      if (++tally === 90 && !everyOther) {
        // a second and a half of frames: too slow (frames late, or each costing a lot) -> every second frame
        if (gapMs / tally > 21 || workMs / tally > 6) everOtherOn();
        tally = 0; workMs = 0; gapMs = 0;
      }
    };
    const everOtherOn = () => { everyOther = true; };

    const onVis = () => {
      tabVisible = document.visibilityState !== "hidden";
      if (tabVisible) last = performance.now();
    };
    const onStop = () => {
      tabVisible = false;
      cancelAnimationFrame(frame);
      frame = 0;
    };
    const onTheme = () => {
      const wantLight = readTheme() === "light";
      if (!scene || scene.light !== wantLight) resize();
    };

    // Pause animation while user is actively scrolling so scrolling stays 100% locked to display refresh rate.
    const scroller = wrap.closest(".content") as HTMLElement | null;
    const onScroll = () => {
      scrolling = true;
      if (scrollTimer) window.clearTimeout(scrollTimer);
      scrollTimer = window.setTimeout(() => {
        scrolling = false;
        last = performance.now();
      }, 140);
    };

    let resizeTimer = 0;
    const onResize = () => {
      if (resizeTimer) window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(resize, 90);
    };

    resize();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(onResize) : null;
    ro?.observe(wrap);
    const io = typeof IntersectionObserver !== "undefined" ? new IntersectionObserver(([e]) => { visible = e.isIntersecting; }) : null;
    io?.observe(wrap);
    const mo = typeof MutationObserver !== "undefined" ? new MutationObserver(onTheme) : null;
    mo?.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    scroller?.addEventListener("scroll", onScroll, { passive: true });
    document.addEventListener("visibilitychange", onVis);
    window.addEventListener("pagehide", onStop);
    window.addEventListener("beforeunload", onStop);
    window.addEventListener(THEME_EVENT, onTheme);
    if (!still) frame = requestAnimationFrame(tick);

    return () => {
      cancelAnimationFrame(frame);
      if (scrollTimer) window.clearTimeout(scrollTimer);
      if (resizeTimer) window.clearTimeout(resizeTimer);
      ro?.disconnect();
      io?.disconnect();
      mo?.disconnect();
      scroller?.removeEventListener("scroll", onScroll);
      document.removeEventListener("visibilitychange", onVis);
      window.removeEventListener("pagehide", onStop);
      window.removeEventListener("beforeunload", onStop);
      window.removeEventListener(THEME_EVENT, onTheme);
    };
  }, []);

  return (
    <div ref={wrapRef} className="nx-sphere-layers" aria-hidden="true">
      <canvas ref={bgRef} className="nx-layer-bg" />
      <canvas ref={ringRef} className="nx-layer-ring" />
      <canvas ref={fxRef} className={`nx-layer-fx${className ? ` ${className}` : ""}`} />
      <div className="nx-layer-vignette" />
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ the scene
type Pt = [number, number];
type Thread = { a: number; b: number; b1: number; b2: number; hi: boolean };
type Path = { pts: Float32Array; cum: Float32Array; len: number; tail: number; lag: number };
type GroupKind = "tributary" | "wide";

type Group = {
  paths: Path[];
  centre: number;
  kind: GroupKind;
  riseScale: number;
  on: number;
  rise: number;
  size: number;
  burst: boolean;
};

type SubBar = {
  cos: number;
  sin: number;
  lenF: number;
  combLen: number;
  tipOff: number;
  tipLen: number;
};

type OuterBar = {
  centre: number;
  cos: number;
  sin: number;
  halfW: number;
  baseLen: number;
  growLen: number;
  baseAlpha: number;
  tint: string;
  energy: number;
  pulse: number;
  wave: number;
  slats: SubBar[];
};

type Flare = { end: number; born: number; width: number };
type OrbitBead = { r: number; a: number; size: number };

type Scene = {
  w: number; h: number; light: boolean;
  cx: number; cy: number; R: number; ringIn: number; ringOut: number; span: number; maxRay: number;
  ringSize: number;
  groups: Group[]; outerBars: OuterBar[]; flares: Flare[];
  rand: () => number; turn: number; nextOn: number; untilLetter: number;
  heads: Float32Array; tails: Float32Array; wakes: Float32Array;
};

const SPIN = -0.27; // the ring's resting speed, radians per second (negative: it turns the other way round)

/** How the ring turns: not at one speed, and not the same way each time. Mostly it goes up, sweeping or cruising,
 *  sometimes in a quick flick; now and then it slows to look, drops back down a little, drifts down for a few
 *  seconds, or (rarely) swings down fast, before it goes up again. The speed eases from one scenario to the next, so
 *  there is never a jerk, and the slow ones are short. */
export class Gaze {
  private mood = 1;
  private left = 2.5;
  private speed = SPIN;
  private target = SPIN;
  constructor(private rand: () => number) {}

  // [speed as a share of the resting speed (negative share = the other way), seconds it lasts (min, spread),
  //  how lively the lights are, weight]
  private static MOODS: [number, number, number, number, number][] = [
    [1.7, 1.6, 1.8, 1.0, 0.26],   // 0 sweep up
    [1.0, 2.0, 2.2, 0.8, 0.30],   // 1 cruise up
    [2.5, 0.6, 0.7, 1.0, 0.09],   // 2 flick up
    [0.3, 1.0, 1.1, 0.55, 0.11],  // 3 slow: reading
    [0.06, 0.5, 0.6, 0.4, 0.04],  // 4 almost still, briefly
    [-0.55, 0.35, 0.4, 0.5, 0.07], // 5 a little down
    [-0.95, 1.6, 2.0, 0.7, 0.09], // 6 drifting down
    [-1.6, 1.0, 1.0, 0.9, 0.04],  // 7 a fast swing down
  ];
  private static DOWN = [5, 6, 7];

  /** The speed to turn at for the next `dt` seconds. */
  next(dt: number): number {
    this.left -= dt;
    if (this.left <= 0) this.pick();
    // ease towards the target speed (about a second to settle), never snap
    this.speed += (this.target - this.speed) * (1 - Math.exp(-dt / 0.7));
    return this.speed;
  }

  /** 0.4 to 1: how lively the lights are while the ring does this. */
  energy(): number {
    return Gaze.MOODS[this.mood][3];
  }

  private pick() {
    const was = this.mood;
    const afterDown = Gaze.DOWN.includes(was);
    const afterSlow = was === 3 || was === 4;
    // after going down it mostly goes back up; after slowing it mostly goes on up, sometimes down; never the same twice
    const weights = Gaze.MOODS.map(([, , , , w], i) => {
      if (i === was) return 0;
      if (afterDown) return Gaze.DOWN.includes(i) ? w * 0.5 : i === 3 || i === 4 ? w * 0.4 : w * 1.6;
      if (afterSlow) return Gaze.DOWN.includes(i) ? w * 1.3 : w;
      return w;
    });
    let r = this.rand() * weights.reduce((a, b) => a + b, 0);
    let next = 0;
    for (let i = 0; i < weights.length; i++) {
      r -= weights[i];
      if (r <= 0) { next = i; break; }
    }
    this.mood = next;
    const [k, min, spread] = Gaze.MOODS[next];
    this.target = SPIN * k;
    this.left = min + this.rand() * spread;
  }
}
const TRAVEL = 0.78, TRAVEL_MIN = 0.52, DRAIN = 0.66, PERSIST = 0.45;

const DARK_TINTS = [
  "255,255,255",
  "255,255,255",
  "252,254,255",
  "240,248,255",
  "248,242,255",
  "255,250,244",
];

const LIGHT_TINTS = [
  "0,0,0",
  "0,0,0",
  "6,8,10",
  "10,14,20",
  "14,12,18",
  "16,14,12",
];

export function mulberry32(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function cubic(p0: Pt, p1: Pt, p2: Pt, p3: Pt, n: number): { pts: Float32Array; cum: Float32Array; len: number } {
  const pts = new Float32Array((n + 1) * 2);
  const cum = new Float32Array(n + 1);
  let len = 0;
  for (let i = 0; i <= n; i++) {
    const t = i / n, u = 1 - t;
    const x = u * u * u * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t * t * t * p3[0];
    const y = u * u * u * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t * t * t * p3[1];
    pts[i * 2] = x;
    pts[i * 2 + 1] = y;
    if (i) len += Math.hypot(x - pts[(i - 1) * 2], y - pts[(i - 1) * 2 + 1]);
    cum[i] = len;
  }
  return { pts, cum, len };
}

/** A fibre that bends on its way and then arrives straight: the last stretch is a straight line along the radius,
 *  so every light enters the rim the same way (no curl at the end). */
function straightEnd(p0: Pt, p1: Pt, p3: Pt, tx: number, ty: number, R: number, pinch: number, n: number) {
  const stretch = R * 0.045; // short: only the very end is straight
  const q: Pt = [p3[0] - tx * stretch, p3[1] - ty * stretch];
  const hold = Math.max(R * 0.07, (pinch - stretch) * 0.6);
  const p2: Pt = [q[0] - tx * hold, q[1] - ty * hold];
  const bend = cubic(p0, p1, p2, q, n);
  const m = 5;
  const pts = new Float32Array((n + 1 + m) * 2);
  const cum = new Float32Array(n + 1 + m);
  pts.set(bend.pts);
  cum.set(bend.cum);
  let len = bend.len;
  for (let i = 1; i <= m; i++) {
    const k = (n + i) * 2;
    pts[k] = q[0] + (p3[0] - q[0]) * (i / m);
    pts[k + 1] = q[1] + (p3[1] - q[1]) * (i / m);
    len += Math.hypot(pts[k] - pts[k - 2], pts[k + 1] - pts[k - 1]);
    cum[n + i] = len;
  }
  return { pts, cum, len };
}

function buildGroup(rand: () => number, R: number, centre: number, slot: number): Group {
  const kind: GroupKind = rand() < 0.62 ? "tributary" : "wide";
  const count = kind === "tributary" ? 9 + Math.floor(rand() * 4) : 10 + Math.floor(rand() * 4);
  const riseScale = kind === "wide" ? 1.0 + rand() * 0.14 : 0.92 + rand() * 0.14;
  const rEnd = R * 0.996;
  const sideBias = rand() < 0.5 ? 1 : -1;
  const paths: Path[] = [];

  for (let i = 0; i < count; i++) {
    const f = count === 1 ? 0 : (i / (count - 1)) * 2 - 1;
    const endA = centre + f * ((count - 1) * 0.45) * slot + (rand() - 0.5) * slot * 0.35;
    const p3: Pt = [Math.cos(endA) * rEnd, Math.sin(endA) * rEnd];
    const tx = Math.cos(endA), ty = Math.sin(endA);
    const nx = -ty, ny = tx;

    let p0: Pt;
    let p1: Pt;
    let p2: Pt;
    let pinchUsed = R * 0.25;

    if (kind === "tributary") {
      const upperBranch = i < Math.ceil(count * 0.45);
      const branchSign = upperBranch ? -sideBias : sideBias;
      const startA = endA + branchSign * (0.34 + rand() * 0.44) + (rand() - 0.5) * 0.12;
      const startR = R * (0.28 + rand() * 0.38);
      p0 = [Math.cos(startA) * startR, Math.sin(startA) * startR];
      const pinch = R * (0.2 + rand() * 0.16);
      pinchUsed = pinch;
      const lat = (upperBranch ? -1 : 1) * sideBias * (0.045 + rand() * 0.065) * R;
      p2 = [p3[0] - tx * pinch + nx * lat, p3[1] - ty * pinch + ny * lat];
      p1 = [
        p0[0] + (p2[0] - p0[0]) * 0.48 + nx * branchSign * (0.06 + rand() * 0.09) * R,
        p0[1] + (p2[1] - p0[1]) * 0.48 + ny * branchSign * (0.06 + rand() * 0.09) * R,
      ];
    } else {
      const startA = endA + f * (0.34 + rand() * 0.24) + (rand() - 0.5) * 0.18;
      const startR = R * (0.24 + rand() * 0.42);
      p0 = [Math.cos(startA) * startR, Math.sin(startA) * startR];
      const bow = (f * 0.095 + (rand() - 0.5) * 0.08) * R;
      const pinch = R * (0.18 + rand() * 0.16);
      pinchUsed = pinch;
      p2 = [p3[0] - tx * pinch + nx * bow * 0.45, p3[1] - ty * pinch + ny * bow * 0.45];
      p1 = [
        p0[0] + (p3[0] - p0[0]) * 0.35 + nx * bow,
        p0[1] + (p3[1] - p0[1]) * 0.35 + ny * bow,
      ];
    }

    const tail = 92 + rand() * 88;
    const lag = (rand() - 0.5) * 0.13;
    paths.push({ ...straightEnd(p0, p1, p3, tx, ty, R, pinchUsed, 18), tail, lag });
  }

  return { paths, centre, kind, riseScale, on: -10, rise: TRAVEL, size: 1, burst: false };
}

/** Builds one sweeping non-intersecting parallel canopy bundle emerging vertically from the TOP or BOTTOM vertices
 *  of V-I-X-A-N-A. Every letter stays in its own strictly ordered parallel lane (leftmost V outermost, rightmost A
 *  innermost) with generous spacing so fibers never cross or pinch into a tight clump. */
function buildWordmarkBundle(
  rand: () => number,
  R: number,
  wordCenterX: number,
  anchorsX: number[],
  edge: "top" | "bottom",
  centre: number,
  _slot: number,
  archHeight: number,
): Group {
  const count = anchorsX.length;
  const riseScale = 0.92 + rand() * 0.14;
  const rEnd = R * 0.996;
  const dir = edge === "top" ? -1 : 1; // -1 = launch upward from top serifs; +1 = launch downward from bottom serifs
  const anchorY = dir * 17; // exact top/bottom edge of 36px VIXANA wordmark centered at cy
  const laneSlot = 4.1 / R; // lanes close together (little gap) and the bundle a little wider at the rim
  const paths: Path[] = [];

  for (let i = 0; i < count; i++) {
    // lane = 1 for leftmost V (outermost arch), 0 for rightmost A (innermost arch) -> strictly monotonic, zero crossings
    const lane = count === 1 ? 0.5 : 1 - i / (count - 1);
    const endA = centre + dir * (lane - 0.5) * (count - 1) * laneSlot;
    const p3: Pt = [Math.cos(endA) * rEnd, Math.sin(endA) * rEnd];
    const tx = Math.cos(endA), ty = Math.sin(endA);

    const lx = wordCenterX + anchorsX[i];
    const p0: Pt = [lx, anchorY];

    // Strictly monotonic arch height & vertical separation keep all lanes parallel beside each other
    const stemRise = archHeight * (0.34 + 0.82 * lane);
    const p1: Pt = [
      lx + (p3[0] - lx) * (0.1 + 0.08 * (1 - lane)),
      anchorY + dir * stemRise,
    ];
    const pinch = R * (0.28 + 0.06 * lane);
    const laneLift = dir * archHeight * (0.12 + 0.34 * lane);
    const p2: Pt = [
      p3[0] - tx * pinch,
      p3[1] - ty * pinch + laneLift * 0.55,
    ];

    const tail = 108 + rand() * 72;
    const lag = (rand() - 0.5) * 0.09;
    paths.push({ ...straightEnd(p0, p1, p3, tx, ty, R, pinch, 20), tail, lag });
  }

  return { paths, centre, kind: "tributary", riseScale, on: -10, rise: TRAVEL, size: 1, burst: false };
}

function buildOuterBars(rand: () => number, ringOut: number, maxRay: number, light: boolean): OuterBar[] {
  const bars: OuterBar[] = [];
  const tints = light ? LIGHT_TINTS : DARK_TINTS;
  let a = 0;
  let idx = 0;
  while (a < Math.PI * 2 - 0.025) {
    const r = rand();
    const widthRad = r < 0.28
      ? 0.024 + rand() * 0.02
      : r < 0.7
        ? 0.046 + rand() * 0.036
        : 0.085 + rand() * 0.065;
    const endA = Math.min(Math.PI * 2, a + widthRad);
    const actualW = endA - a;
    if (actualW < 0.014) break;
    const centre = a + actualW * 0.5;
    const halfW = actualW * 0.5;

    const tall = idx % 3 === 0 || rand() < 0.42;
    const baseLen = maxRay * (tall ? 0.52 + rand() * 0.36 : 0.28 + rand() * 0.3);
    const growLen = maxRay * (0.28 + rand() * 0.24);
    const baseAlpha = tall ? 0.11 + rand() * 0.09 : 0.055 + rand() * 0.075;
    const tint = tints[Math.floor(rand() * tints.length)];

    const arcPx = actualW * ringOut;
    // Dense individual hairlines (no solid rectangle fill) with organic varied lengths like the reference
    const slatCount = Math.max(8, Math.min(34, Math.round(arcPx / 2.6)));
    const slats: SubBar[] = [];
    for (let s = 0; s < slatCount; s++) {
      const f = slatCount === 1 ? 0 : (s / (slatCount - 1)) * 2 - 1;
      const sa = centre + f * halfW * 0.96 + (rand() - 0.5) * (actualW / slatCount) * 0.4;
      const edgeFade = 1 - 0.24 * f * f;
      slats.push({
        cos: Math.cos(sa),
        sin: Math.sin(sa),
        lenF: (0.34 + rand() * 0.72) * edgeFade,
        combLen: 12 + rand() * 26,
        tipOff: rand(),
        tipLen: 12 + rand() * 30,
      });
    }

    bars.push({
      centre,
      cos: Math.cos(centre),
      sin: Math.sin(centre),
      halfW,
      baseLen,
      growLen,
      baseAlpha,
      tint,
      energy: 0,
      pulse: 0,
      wave: 0,
      slats,
    });

    a = endA;
    idx++;
  }
  return bars;
}

function buildScene(
  bgEl: HTMLCanvasElement,
  ringEl: HTMLCanvasElement,
  w: number,
  h: number,
  light: boolean,
): Scene {
  const rand = mulberry32(4207);
  const R = 0.8 * h;
  const ringIn = 1.02 * R;
  const ringOut = 1.25 * R;
  // Shift the sphere + outer rays right so the rays sweep cleanly to the right edge with no black gap
  const cx = 0.52 * w - ringOut;
  const cy = 0.5 * h;
  const span = Math.asin(Math.min(0.95, (h * 0.54) / R));
  const maxRay = Math.max(w * 0.62, h * 0.78);

  const web: Thread[] = Array.from({ length: 680 }, (_, idx) => {
    const curved = rand() < 0.68;
    return {
      a: rand() * Math.PI * 2,
      b: rand() * Math.PI * 2,
      b1: curved ? (rand() - 0.5) * 1.15 : 0,
      b2: curved ? (rand() - 0.5) * 1.15 : 0,
      hi: idx < 130,
    };
  });

  const beads: OrbitBead[] = [];
  for (let arc = 0; arc < 9; arc++) {
    const r = R * (0.48 + rand() * 0.42);
    const a0 = -span + rand() * span * 2;
    const n = 5 + Math.floor(rand() * 7);
    const stepA = (0.013 + rand() * 0.009) * (rand() < 0.5 ? 1 : -1);
    for (let j = 0; j < n; j++) {
      beads.push({ r, a: a0 + j * stepA, size: 1.2 + rand() * 0.8 });
    }
  }

  const slot = 1.8 / R;
  // Exact horizontal anchor offsets for the 6 letters of V-I-X-A-N-A (36px Wordmark centered at left: 19%, top: 50%)
  const wordCenterX = 0.19 * w - cx;
  // Cleanly spaced non-overlapping letter anchors (1 per letter/tine so parallel lanes stay crisp and never collide)
  const topHighAnchors = [-102, -80, -62, -34, -1, 48, 90]; // V(L), V(R), I, X, A, N, A
  const topMidAnchors = [-80, -62, -34, -1, 48, 90];
  const botLowAnchors = [-91, -62, -34, 4, 48, 90]; // V apex, I, X, A, N, A
  const botMidAnchors = [-91, -62, -34, 4, 48, 90];

  const letterGroups: Group[] = [
    // Sweeping upper parallel arches from top of VIXANA -> upper-right rim
    buildWordmarkBundle(rand, R, wordCenterX, topHighAnchors, "top", -0.56 * span, slot, R * 0.34),
    buildWordmarkBundle(rand, R, wordCenterX, topHighAnchors, "top", -0.32 * span, slot, R * 0.26),
    buildWordmarkBundle(rand, R, wordCenterX, topMidAnchors, "top", -0.1 * span, slot, R * 0.18),
    // Sweeping lower parallel arches from bottom of VIXANA -> lower-right rim
    buildWordmarkBundle(rand, R, wordCenterX, botMidAnchors, "bottom", 0.14 * span, slot, R * 0.19),
    buildWordmarkBundle(rand, R, wordCenterX, botLowAnchors, "bottom", 0.38 * span, slot, R * 0.28),
    buildWordmarkBundle(rand, R, wordCenterX, botLowAnchors, "bottom", 0.6 * span, slot, R * 0.36),
  ];

  const ambientCount = 20;
  const ambientGroups: Group[] = Array.from({ length: ambientCount }, (_, i) => {
    const centre = ((i + 0.5) / ambientCount - 0.5) * 2 * span * 0.95;
    return buildGroup(rand, R, centre, slot);
  });
  const groups: Group[] = [...letterGroups, ...ambientGroups];

  const outerBars = buildOuterBars(rand, ringOut, maxRay, light);
  paintStaticBackdrop(bgEl, w, h, cx, cy, R, web, beads, groups, light);
  const ringSize = paintStaticRing(ringEl, ringIn, ringOut, maxRay, outerBars, rand, light);

  return {
    w, h, light, cx, cy, R, ringIn, ringOut, span, maxRay, ringSize,
    groups, outerBars, flares: [],
    rand, turn: 0, nextOn: 0.15, untilLetter: 1 + Math.floor(rand() * 2),
    heads: new Float32Array(20),
    tails: new Float32Array(20),
    wakes: new Float32Array(20 * 2),
  };
}

// ------------------------------------------------------------------------------------------------ motion
const screenAngle = (s: Scene, a: number) => Math.atan2(Math.sin(a + s.turn), Math.cos(a + s.turn));

function turnOn(s: Scene, t: number) {
  const active = s.groups.filter((g) => t - g.on >= 0 && t - g.on < g.rise + DRAIN);
  const free = s.groups.filter((g) => t - g.on > g.rise + DRAIN + 0.15);
  if (!free.length) return;
  const spaced = free.filter((g) => active.every((a) => Math.abs(g.centre - a.centre) > 0.14));
  const candidates = spaced.length ? spaced : free;
  const letterPool = candidates.filter((g) => s.groups.indexOf(g) < 6);
  const ambientPool = candidates.filter((g) => s.groups.indexOf(g) >= 6);
  const letterActive = active.some((g) => s.groups.indexOf(g) < 6);

  let pool: Group[];
  if (s.untilLetter <= 0 && !letterActive && letterPool.length) {
    // Fire one random VIXANA letter arm, then enforce 3..5 random ambient arms so random passes clearly outnumber VIXANA passes
    pool = letterPool;
    s.untilLetter = 3 + Math.floor(s.rand() * 3);
  } else {
    pool = ambientPool.length ? ambientPool : candidates;
    if (s.untilLetter > 0) s.untilLetter -= 1;
  }
  const g = pool[Math.floor(s.rand() * pool.length)];
  g.on = t;
  g.rise = (TRAVEL_MIN + s.rand() * (TRAVEL - TRAVEL_MIN)) * g.riseScale;
  g.size = 0.85 + s.rand() * 0.32;
  g.burst = false;
}

function activateOuterBars(s: Scene, screenImpactA: number) {
  let best: OuterBar | null = null;
  let bestD = Infinity;
  for (const ob of s.outerBars) {
    const d = Math.abs(Math.atan2(Math.sin(ob.centre + s.turn - screenImpactA), Math.cos(ob.centre + s.turn - screenImpactA)));
    if (d < bestD) {
      bestD = d;
      best = ob;
    }
  }
  if (!best) return;
  best.energy = 1;
  best.pulse = 1;
  best.wave = 0.001;
  const idx = s.outerBars.indexOf(best);
  const n = s.outerBars.length;
  for (const offset of [-1, 1]) {
    const nb = s.outerBars[(idx + offset + n) % n];
    if (nb) {
      nb.energy = Math.max(nb.energy, 0.56);
      nb.pulse = Math.max(nb.pulse, 0.5);
      if (nb.wave <= 0 || nb.wave > 0.55) nb.wave = 0.04;
    }
  }
}

function step(s: Scene, t: number, dt: number, activity: number) {
  const active = s.groups.filter((g) => t - g.on >= 0 && t - g.on < g.rise + DRAIN).length;
  // Keep 3-4 parallel arms in flight so 2-3 streams are visibly travelling and hitting the rim simultaneously
  const want = 3 + Math.round(activity * 1.4);
  if (t >= s.nextOn && active < want) {
    turnOn(s, t);
    s.nextOn = t + Math.max(0.18, 0.44 - activity * 0.22) * (0.65 + s.rand() * 0.6);
  }
  for (const g of s.groups) {
    if (!g.burst && t >= g.on + g.rise && t < g.on + g.rise + 0.25) {
      g.burst = true;
      s.flares.push({ end: g.centre - s.turn, born: t, width: 0.042 + s.rand() * 0.025 });
      activateOuterBars(s, g.centre);
    }
  }
  for (const ob of s.outerBars) {
    if (ob.energy > 0) ob.energy = Math.max(0, ob.energy - dt * 0.44);
    if (ob.pulse > 0) ob.pulse = Math.max(0, ob.pulse - dt * 1.05);
    if (ob.wave > 0) {
      ob.wave += dt * 1.25;
      if (ob.wave >= 1) ob.wave = 0;
    }
  }
  for (let i = s.flares.length - 1; i >= 0; i--) {
    if (t - s.flares[i].born > 1.0) s.flares.splice(i, 1);
  }
}

// ------------------------------------------------------------------------------------------------ dynamic FX drawing
const CORE_FRACS = [1.0, 0.62, 0.28];
const BAND = 0.55; // seconds the bright band stays where a bundle touches the rim
const BAND_PAD = 3; // a little wider than the fibres themselves

function drawFx(ctx: CanvasRenderingContext2D, s: Scene, t: number) {
  const { w, h, light, cx, cy, ringOut, ringIn } = s;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, w, h);

  const glowOp: GlobalCompositeOperation = light ? "source-over" : "lighter";
  const ink = light ? "0,0,0" : "255,255,255";
  const aura = light ? "0,0,0" : "255,255,255";

  // 1) Active interior glowing fiber streams (2-3 groups max)
  ctx.save();
  ctx.translate(cx, cy);
  ctx.globalCompositeOperation = glowOp;
  ctx.lineCap = "butt";
  const heads = s.heads;
  const tails = s.tails;
  const wakes = s.wakes;

  for (const g of s.groups) {
    const age = t - g.on;
    if (age < 0 || age >= g.rise + DRAIN) continue;
    const u = age / g.rise;
    const u1 = u < 1 ? u : 1;
    const over = age > g.rise ? age - g.rise : 0;
    const drainFade = over <= 0 ? 1 : Math.pow(Math.max(0, 1 - over / DRAIN), 0.72);
    const wakeFade = Math.min(1, age / 0.1) * (over <= 0 ? 1 : Math.pow(Math.max(0, 1 - over / DRAIN), 0.9));
    const intensity = (0.58 + 0.72 * Math.pow(u1, 0.8)) * drainFade;
    const invRise = 1 / g.rise;

    const paths = g.paths;
    const plen = paths.length;
    for (let k = 0; k < plen; k++) {
      const p = paths[k];
      const vEnter = Math.max(130, Math.min(195, 0.26 * invRise * p.len * 0.86));
      const uf = u + p.lag;
      if (uf <= 0) {
        heads[k] = 0;
      } else if (uf <= 1) {
        heads[k] = (0.26 * uf + 0.74 * (1 - Math.pow(1 - uf, 1.85))) * p.len;
      } else {
        heads[k] = p.len + vEnter * (uf - 1) * g.rise;
      }
      const uf1 = uf < 0 ? 0 : uf > 1 ? 1 : uf;
      tails[k] = p.tail * g.size * (1 - 0.3 * uf1 * uf1);

      const base = k * 2;
      for (let wi = 0; wi < 2; wi++) {
        const pf = wi === 0 ? 0.85 : 0.72;
        const uw = (age - PERSIST * pf) * invRise + p.lag;
        if (uw <= 0) wakes[base + wi] = 0;
        else if (uw <= 1) wakes[base + wi] = (0.26 * uw + 0.74 * (1 - Math.pow(1 - uw, 1.85))) * p.len;
        else wakes[base + wi] = p.len + vEnter * (uw - 1) * g.rise;
      }
    }

    ctx.lineWidth = light ? 3.4 : 3.0;
    ctx.strokeStyle = `rgba(${aura},${((light ? 0.065 : 0.022) * wakeFade).toFixed(3)})`;
    ctx.beginPath();
    for (let k = 0; k < plen; k++) traceLocal(ctx, paths[k], heads[k], wakes[k * 2]);
    ctx.stroke();

    ctx.lineWidth = light ? 1.05 : 0.85;
    ctx.strokeStyle = `rgba(${ink},${((light ? 0.28 : 0.12) * wakeFade).toFixed(3)})`;
    ctx.beginPath();
    for (let k = 0; k < plen; k++) traceLocal(ctx, paths[k], heads[k], wakes[k * 2 + 1]);
    ctx.stroke();

    // where the bundle touches the rim: one wide bright band, cut flat against the edge, that fades inward
    const since = (u - 1) * g.rise;
    if (since >= 0 && since < BAND) {
      const a = since < 0.05 ? since / 0.05 : Math.pow(1 - (since - 0.05) / (BAND - 0.05), 1.7);
      let dx = 0, dy = 0;
      for (let k = 0; k < plen; k++) {
        const pts = paths[k].pts, e = pts.length - 2;
        dx += pts[e];
        dy += pts[e + 1];
      }
      const dl = Math.hypot(dx, dy) || 1;
      dx /= dl;
      dy /= dl; // the direction of the rim point, from the centre
      const tx = -dy, ty = dx;
      let lo = 1e9, hi = -1e9, r0 = 0;
      for (let k = 0; k < plen; k++) {
        const pts = paths[k].pts, e = pts.length - 2;
        const along = pts[e] * tx + pts[e + 1] * ty;
        if (along < lo) lo = along;
        if (along > hi) hi = along;
        r0 += pts[e] * dx + pts[e + 1] * dy;
      }
      r0 /= plen;
      const half = (hi - lo) / 2 + BAND_PAD, mid = (hi + lo) / 2;
      const len = half * 2 * (1.25 + 0.5 * a);
      const rx = r0 * dx + mid * tx, ry = r0 * dy + mid * ty; // the middle of the band's end, on the rim
      const gx = rx - dx * len, gy = ry - dy * len;
      const grad = ctx.createLinearGradient(rx, ry, gx, gy);
      const hot = light ? "0,0,0" : "255,255,255";
      grad.addColorStop(0, `rgba(${hot},${((light ? 0.92 : 0.96) * a).toFixed(3)})`);
      grad.addColorStop(0.35, `rgba(${hot},${((light ? 0.55 : 0.6) * a).toFixed(3)})`);
      grad.addColorStop(1, `rgba(${hot},0)`);
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.moveTo(rx + tx * half, ry + ty * half);
      ctx.lineTo(rx - tx * half, ry - ty * half);
      ctx.lineTo(gx - tx * half * 0.86, gy - ty * half * 0.86);
      ctx.lineTo(gx + tx * half * 0.86, gy + ty * half * 0.86);
      ctx.closePath();
      ctx.fill();
    }

    ctx.lineWidth = light ? 6.8 : 6.2;
    ctx.strokeStyle = `rgba(${aura},${((light ? 0.09 : 0.056) * intensity).toFixed(3)})`;
    ctx.beginPath();
    for (let k = 0; k < plen; k++) traceLocal(ctx, paths[k], heads[k], Math.max(0, heads[k] - tails[k] * 1.2));
    ctx.stroke();

    ctx.lineWidth = light ? 4.2 : 3.6;
    ctx.strokeStyle = `rgba(${ink},${((light ? 0.24 : 0.115) * intensity).toFixed(3)})`;
    ctx.beginPath();
    for (let k = 0; k < plen; k++) traceLocal(ctx, paths[k], heads[k], Math.max(0, heads[k] - tails[k] * 0.85));
    ctx.stroke();

    ctx.lineWidth = light ? 1.9 : 1.6;
    ctx.strokeStyle = `rgba(${ink},${((light ? 0.54 : 0.2) * intensity).toFixed(3)})`;
    for (const frac of CORE_FRACS) {
      ctx.beginPath();
      for (let k = 0; k < plen; k++) traceLocal(ctx, paths[k], heads[k], Math.max(0, heads[k] - tails[k] * frac));
      ctx.stroke();
    }
  }
  ctx.restore();

  // 2) Active outer bar flares + rim combs + ring sector flash ONLY (resting ring & bars are GPU-rotated in Layer 2)
  ctx.save();
  ctx.translate(cx, cy);
  ctx.rotate(s.turn);
  ctx.globalCompositeOperation = glowOp;
  ctx.lineCap = "butt";
  const visSpan = s.span * 1.16;

  for (const ob of s.outerBars) {
    if (ob.energy < 0.04 || Math.abs(screenAngle(s, ob.centre)) > visSpan) continue;
    const curLen = ob.baseLen + ob.energy * ob.growLen;
    // Pure feathered radial lines (zero solid background rectangle):
    // 2 layered stroke passes (longer dim outer pass + denser bright inner pass) for smooth organic fade
    ctx.lineWidth = light ? 1.35 : 1.3;
    ctx.strokeStyle = `rgba(${ob.tint},${((light ? 0.38 : 0.25) * ob.energy).toFixed(3)})`;
    ctx.beginPath();
    for (const sl of ob.slats) {
      const rr = ringOut + curLen * sl.lenF;
      ctx.moveTo(sl.cos * ringOut, sl.sin * ringOut);
      ctx.lineTo(sl.cos * rr, sl.sin * rr);
    }
    ctx.stroke();

    ctx.lineWidth = light ? 1.2 : 1.15;
    ctx.strokeStyle = `rgba(${ob.tint},${((light ? 0.68 : 0.5) * ob.energy).toFixed(3)})`;
    ctx.beginPath();
    for (const sl of ob.slats) {
      const rr = ringOut + curLen * sl.lenF * 0.56;
      ctx.moveTo(sl.cos * ringOut, sl.sin * ringOut);
      ctx.lineTo(sl.cos * rr, sl.sin * rr);
    }
    ctx.stroke();

    if (ob.wave > 0 && ob.wave < 0.42) {
      const combFade = 1 - ob.wave / 0.42;
      const combGrow = 0.35 + 0.65 * Math.sin(Math.min(1, ob.wave / 0.2) * Math.PI * 0.5);
      ctx.lineWidth = light ? 1.25 : 1.15;
      ctx.strokeStyle = `rgba(${ink},${(0.95 * combFade * combFade).toFixed(3)})`;
      ctx.beginPath();
      for (const sl of ob.slats) {
        const len = sl.combLen * combGrow;
        ctx.moveTo(sl.cos * (ringOut + 1), sl.sin * (ringOut + 1));
        ctx.lineTo(sl.cos * (ringOut + 1 + len), sl.sin * (ringOut + 1 + len));
      }
      ctx.stroke();
    }

    if (ob.wave > 0.04) {
      const wEase = 1 - Math.pow(1 - ob.wave, 2.2);
      const tipFade = Math.sin(Math.min(1, ob.wave / 0.16) * Math.PI * 0.5) * Math.pow(1 - ob.wave, 0.72);
      ctx.lineWidth = light ? 1.2 : 1.15;
      ctx.strokeStyle = `rgba(${ink},${(0.94 * tipFade).toFixed(3)})`;
      ctx.beginPath();
      for (const sl of ob.slats) {
        const maxR = curLen * sl.lenF;
        const front = maxR * (0.24 + 0.76 * wEase);
        const rStart = Math.max(3, front - sl.tipOff * 46);
        const rEnd = Math.min(maxR + 12, rStart + sl.tipLen);
        if (rEnd > rStart + 2) {
          ctx.moveTo(sl.cos * (ringOut + rStart), sl.sin * (ringOut + rStart));
          ctx.lineTo(sl.cos * (ringOut + rEnd), sl.sin * (ringOut + rEnd));
        }
      }
      ctx.stroke();
    }
  }

  const ringMid = (ringIn + ringOut) * 0.5;
  const ringDepth = ringOut - ringIn;
  for (const f of s.flares) {
    const p = (t - f.born) / 1.0;
    if (p < 0 || p > 1) continue;
    const ease = Math.sin(Math.min(1, p / 0.14) * Math.PI * 0.5) * Math.pow(1 - p, 1.45);
    ctx.strokeStyle = `rgba(${ink},${((light ? 0.24 : 0.18) * ease).toFixed(3)})`;
    ctx.lineWidth = ringDepth * 0.85;
    ctx.beginPath();
    ctx.arc(0, 0, ringMid, f.end - f.width, f.end + f.width);
    ctx.stroke();

    ctx.strokeStyle = `rgba(${ink},${((light ? 0.8 : 0.7) * ease).toFixed(3)})`;
    ctx.lineWidth = light ? 2.2 : 1.8;
    ctx.beginPath();
    ctx.arc(0, 0, ringOut + 0.5, f.end - f.width * 0.9, f.end + f.width * 0.9);
    ctx.stroke();
  }
  ctx.restore();
}

function traceLocal(ctx: CanvasRenderingContext2D, p: Path, head: number, tail: number) {
  const from = tail < 0 ? 0 : tail;
  const to = head > p.len ? p.len : head;
  if (to <= from + 1.5) return;
  const cum = p.cum, pts = p.pts, last = cum.length - 1;
  let started = false;
  for (let i = 1; i <= last; i++) {
    const d0 = cum[i - 1], d1 = cum[i];
    if (d1 <= from) continue;
    if (d0 >= to) break;
    const span = d1 - d0 || 1;
    const x0 = pts[(i - 1) * 2], y0 = pts[(i - 1) * 2 + 1];
    const x1 = pts[i * 2], y1 = pts[i * 2 + 1];
    if (!started) {
      const f = Math.max(0, (from - d0) / span);
      ctx.moveTo(x0 + (x1 - x0) * f, y0 + (y1 - y0) * f);
      started = true;
    }
    if (d1 >= to) {
      const f = Math.min(1, (to - d0) / span);
      ctx.lineTo(x0 + (x1 - x0) * f, y0 + (y1 - y0) * f);
      break;
    }
    ctx.lineTo(x1, y1);
  }
}

// ------------------------------------------------------------------------------------------------ one-time static layers
function paintStaticBackdrop(
  canvas: HTMLCanvasElement,
  w: number,
  h: number,
  cx: number,
  cy: number,
  R: number,
  web: Thread[],
  beads: OrbitBead[],
  groups: Group[],
  light: boolean,
) {
  const g = canvas.getContext("2d", { alpha: false });
  if (!g) return;
  g.fillStyle = light ? "#fafafa" : "#040404";
  g.fillRect(0, 0, w, h);

  g.save();
  g.translate(cx, cy);
  g.beginPath();
  g.arc(0, 0, R, 0, Math.PI * 2);
  g.clip();

  const innerGrad = g.createRadialGradient(0, 0, R * 0.1, 0, 0, R);
  if (light) {
    innerGrad.addColorStop(0, "rgba(255,255,255,0.75)");
    innerGrad.addColorStop(0.76, "rgba(250,250,250,0.18)");
    innerGrad.addColorStop(1, "rgba(0,0,0,0.08)");
  } else {
    innerGrad.addColorStop(0, "rgba(18,18,18,0.18)");
    innerGrad.addColorStop(0.75, "rgba(6,6,6,0.08)");
    innerGrad.addColorStop(1, "rgba(0,0,0,0.45)");
  }
  g.fillStyle = innerGrad;
  g.fillRect(-R, -R, R * 2, R * 2);

  const ink = light ? "0,0,0" : "255,255,255";
  g.lineWidth = light ? 0.72 : 0.6;
  for (const pass of [false, true]) {
    g.strokeStyle = `rgba(${ink},${pass ? (light ? 0.25 : 0.11) : (light ? 0.115 : 0.048)})`;
    g.beginPath();
    for (const th of web) {
      if (th.hi !== pass) continue;
      const x0 = Math.cos(th.a) * R, y0 = Math.sin(th.a) * R;
      const x1 = Math.cos(th.b) * R, y1 = Math.sin(th.b) * R;
      g.moveTo(x0, y0);
      if (th.b1 === 0) g.lineTo(x1, y1);
      else {
        const mx = (x0 + x1) * 0.5, my = (y0 + y1) * 0.5;
        const dx = x1 - x0, dy = y1 - y0;
        g.bezierCurveTo(
          mx - dy * th.b1 * 0.42, my + dx * th.b1 * 0.42,
          mx - dy * th.b2 * 0.42, my + dx * th.b2 * 0.42,
          x1, y1,
        );
      }
    }
    g.stroke();
  }

  g.strokeStyle = `rgba(${ink},${light ? 0.42 : 0.19})`;
  g.lineWidth = light ? 1.0 : 0.85;
  for (const bd of beads) {
    g.beginPath();
    g.arc(Math.cos(bd.a) * bd.r, Math.sin(bd.a) * bd.r, bd.size, 0, Math.PI * 2);
    g.stroke();
  }

  g.strokeStyle = `rgba(${ink},${light ? 0.15 : 0.075})`;
  g.lineWidth = light ? 0.8 : 0.7;
  g.beginPath();
  for (const grp of groups) {
    for (const p of grp.paths) {
      const pts = p.pts;
      g.moveTo(pts[0], pts[1]);
      for (let i = 2; i < pts.length; i += 2) g.lineTo(pts[i], pts[i + 1]);
    }
  }
  g.stroke();

  g.strokeStyle = light ? "rgba(0,0,0,0.72)" : "rgba(255,255,255,0.28)";
  g.lineWidth = light ? 2.0 : 1.5;
  g.beginPath();
  g.arc(0, 0, R, 0, Math.PI * 2);
  g.stroke();
  g.restore();
}

function paintStaticRing(
  ring: HTMLCanvasElement,
  ringIn: number,
  ringOut: number,
  maxRay: number,
  outerBars: OuterBar[],
  rand: () => number,
  light: boolean,
): number {
  let maxBase = 0;
  for (const ob of outerBars) if (ob.baseLen > maxBase) maxBase = ob.baseLen;
  const maxOuter = ringOut + Math.max(maxBase, maxRay * 0.52) + 8;
  const size = Math.ceil(maxOuter * 2);
  ring.width = size;
  ring.height = size;
  const g = ring.getContext("2d");
  if (!g) return size;
  g.clearRect(0, 0, size, size);
  g.translate(size / 2, size / 2);

  // Pre-bake pure dense feathered radial lines (ZERO rectangular wedge background fills!) onto GPU texture
  // Light mode: crisp bold black ink sweeps; Dark mode: brighter, whiter radial lines
  g.lineCap = "butt";
  for (const ob of outerBars) {
    const baseA = light
      ? Math.min(0.66, ob.baseAlpha * 3.45)
      : Math.min(0.52, ob.baseAlpha * 2.55);
    const r0 = ringOut;
    const rMax = ringOut + ob.baseLen;
    const grad = g.createLinearGradient(ob.cos * r0, ob.sin * r0, ob.cos * rMax, ob.sin * rMax);
    grad.addColorStop(0, `rgba(${ob.tint},${Math.min(0.95, baseA * 1.25).toFixed(3)})`);
    grad.addColorStop(0.45, `rgba(${ob.tint},${(baseA * 0.72).toFixed(3)})`);
    grad.addColorStop(0.85, `rgba(${ob.tint},${(baseA * 0.22).toFixed(3)})`);
    grad.addColorStop(1, `rgba(${ob.tint},0)`);
    g.strokeStyle = grad;
    g.lineWidth = light ? 1.25 : 1.2;
    g.beginPath();
    for (const sl of ob.slats) {
      const r1 = ringOut + ob.baseLen * sl.lenF;
      g.moveTo(sl.cos * ringOut, sl.sin * ringOut);
      g.lineTo(sl.cos * r1, sl.sin * r1);
    }
    g.stroke();

    // Secondary crisp glint dashes scattered along taller resting lines (matches reference shimmer texture)
    g.strokeStyle = `rgba(${ob.tint},${Math.min(0.88, baseA * (light ? 1.1 : 1.05)).toFixed(3)})`;
    g.lineWidth = light ? 1.05 : 1.0;
    g.beginPath();
    for (let si = 0; si < ob.slats.length; si += 3) {
      const sl = ob.slats[si];
      const rs = ringOut + ob.baseLen * sl.lenF * (0.45 + sl.tipOff * 0.35);
      const re = rs + sl.tipLen * 0.72;
      g.moveTo(sl.cos * rs, sl.sin * rs);
      g.lineTo(sl.cos * re, sl.sin * re);
    }
    g.stroke();
  }

  g.beginPath();
  g.arc(0, 0, ringOut, 0, Math.PI * 2);
  g.arc(0, 0, ringIn, 0, Math.PI * 2, true);
  const fill = g.createRadialGradient(0, 0, ringIn, 0, 0, ringOut);
  if (light) {
    fill.addColorStop(0, "#ededeb");
    fill.addColorStop(0.5, "#ffffff");
    fill.addColorStop(1, "#ececea");
  } else {
    fill.addColorStop(0, "#030303");
    fill.addColorStop(0.5, "#0a0a0a");
    fill.addColorStop(1, "#040404");
  }
  g.fillStyle = fill;
  g.fill();

  const ink = light ? "0,0,0" : "255,255,255";
  // Crisp high-contrast inner & outer rim bezels (bold jet-black edges in White Mode)
  for (const r of [ringIn, ringIn + 3.5, ringOut - 2.5, ringOut]) {
    const outerEdge = r === ringIn || r === ringOut;
    g.strokeStyle = `rgba(${ink},${outerEdge ? (light ? 0.84 : 0.34) : (light ? 0.32 : 0.14)})`;
    g.lineWidth = outerEdge ? (light ? 1.9 : 1.2) : 0.9;
    g.beginPath();
    g.arc(0, 0, r, 0, Math.PI * 2);
    g.stroke();
  }

  // Fine inner micro-ruler ticks
  const innerTicks = 720;
  g.strokeStyle = `rgba(${ink},${light ? 0.56 : 0.22})`;
  g.lineWidth = light ? 0.85 : 0.75;
  g.beginPath();
  for (let i = 0; i < innerTicks; i++) {
    const a = (i / innerTicks) * Math.PI * 2;
    const major = i % 12 === 0;
    const c = Math.cos(a), s = Math.sin(a);
    g.moveTo(c * ringIn, s * ringIn);
    g.lineTo(c * (ringIn + (major ? 4.5 : 2.3)), s * (ringIn + (major ? 4.5 : 2.3)));
  }
  g.stroke();

  // Grouped outer sprocket / vernier tick clusters along the outer rim (matches reference edge marks)
  const depth = ringOut - ringIn;
  const tickR0 = ringOut - depth * 0.075;
  const tickR1 = ringOut - 2.2;
  const clusterStep = (Math.PI * 2) / 160;
  g.lineWidth = light ? 1.0 : 0.85;
  g.strokeStyle = `rgba(${ink},${light ? 0.74 : 0.36})`;
  g.beginPath();
  for (let ci = 0; ci < 160; ci++) {
    const baseA = ci * clusterStep;
    const count = ci % 3 === 0 ? 4 : 3;
    for (let ti = 0; ti < count; ti++) {
      const a = baseA + (ti - (count - 1) * 0.5) * 0.0055;
      const c = Math.cos(a), s = Math.sin(a);
      g.moveTo(c * tickR0, s * tickR0);
      g.lineTo(c * tickR1, s * tickR1);
    }
  }
  g.stroke();

  // Two balanced equal-width radial lanes with equal-sized cells filled densely with mixed text & visual shapes
  const lanes = [
    { r0: ringIn + depth * 0.08, r1: ringIn + depth * 0.485 },
    { r0: ringIn + depth * 0.515, r1: ringIn + depth * 0.91 },
  ];
  const midR = (ringIn + ringOut) * 0.5;
  const cells = Math.round((Math.PI * 2 * midR) / (depth * 0.47));
  const stepA = (Math.PI * 2) / cells;

  // In light mode, boost pure black ink contrast so ring details read like crisp engraving on white paper.
  const tone = (darkA: number) => `rgba(${ink},${Math.min(0.96, light ? darkA * 1.45 + 0.14 : darkA).toFixed(3)})`;

  const drawCellShape = (kind: number, across: number, along: number) => {
    // Subtle uniform cell backing so every slot sits cleanly inside an equal-sized box
    g.fillStyle = `rgba(${ink},${light ? 0.045 : 0.028})`;
    g.fillRect(0, 0, across, along);

    if (kind === 0) {
      // Text 0: Ragged-right code/manuscript block with crisp L-bracket spine
      g.strokeStyle = tone(0.34);
      g.lineWidth = light ? 0.95 : 0.85;
      g.beginPath();
      g.moveTo(0.8, along - 1);
      g.lineTo(0.8, 0.8);
      g.lineTo(across * (0.58 + rand() * 0.34), 0.8);
      g.stroke();
      const rows = Math.max(4, Math.floor((along - 3) / 2.5));
      for (let r = 0; r < rows; r++) {
        if (r > 1 && rand() < 0.09) continue;
        const y = 2.6 + (r * (along - 4.2)) / rows;
        const indent = rand() < 0.28 ? 3.5 + rand() * 3.5 : 2;
        const lineEnd = across * (0.38 + rand() * 0.58);
        let x = indent;
        while (x < lineEnd) {
          const wSeg = Math.min(1.6 + rand() * 6.8, lineEnd - x);
          if (wSeg < 1) break;
          g.fillStyle = tone(0.3 + rand() * 0.5);
          g.fillRect(x, y, wSeg, 1.15);
          x += wSeg + 1.1 + rand() * 1.6;
        }
      }
    } else if (kind === 1) {
      // Text 1: Dense multi-column table (2-3 aligned columns with staggered lengths)
      const cols = rand() < 0.55 ? 2 : 3;
      const colW = (across - 3) / cols;
      g.strokeStyle = tone(0.34);
      g.lineWidth = light ? 0.9 : 0.8;
      g.beginPath();
      g.moveTo(1, 1);
      g.lineTo(across - 1, 1);
      g.stroke();
      for (let c = 0; c < cols; c++) {
        const cx0 = 1.6 + c * colW;
        const colReach = along * (0.62 + rand() * 0.34);
        const rows = Math.max(4, Math.floor(colReach / 2.35));
        for (let r = 0; r < rows; r++) {
          const y = 2.8 + r * 2.25;
          if (y > along - 2) break;
          const bw = Math.max(1.6, (colW - 2.4) * (0.42 + rand() * 0.55));
          g.fillStyle = tone(0.3 + rand() * 0.52);
          g.fillRect(cx0, y, bw, 1.1);
        }
      }
    } else if (kind === 2) {
      // Text 2: Split-column telemetry card (narrow index key + hairline divider + value tokens)
      const splitX = across * (0.28 + rand() * 0.1);
      g.strokeStyle = tone(0.32);
      g.lineWidth = light ? 0.85 : 0.75;
      g.beginPath();
      g.moveTo(1, 1);
      g.lineTo(across - 1, 1);
      g.moveTo(splitX, 2);
      g.lineTo(splitX, along - 2);
      g.stroke();
      const rows = Math.max(4, Math.floor((along - 4) / 2.6));
      for (let r = 0; r < rows; r++) {
        const y = 3 + (r * (along - 5)) / rows;
        g.fillStyle = tone(0.48 + rand() * 0.34);
        g.fillRect(2, y, Math.max(2, (splitX - 4) * (0.5 + rand() * 0.48)), 1.1);
        let x = splitX + 2.4;
        const xLim = across * (0.68 + rand() * 0.28);
        while (x < xLim) {
          const wSeg = Math.min(1.4 + rand() * 4.6, xLim - x);
          g.fillStyle = tone(0.26 + rand() * 0.48);
          g.fillRect(x, y, wSeg, 1.05);
          x += wSeg + 1.4;
        }
      }
    } else if (kind === 3) {
      // Text 3: Dual stacked mini-text paragraphs with crisp header rules
      const splitY = along * (0.44 + rand() * 0.12);
      const subBlocks = [
        { y0: 1, h: splitY - 2.5, w: across * (0.72 + rand() * 0.24) },
        { y0: splitY + 1.5, h: along - splitY - 2.5, w: across * (0.78 + rand() * 0.2) },
      ];
      for (const sb of subBlocks) {
        if (sb.h < 4) continue;
        g.strokeStyle = tone(0.32);
        g.lineWidth = light ? 0.85 : 0.75;
        g.beginPath();
        g.moveTo(1, sb.y0);
        g.lineTo(sb.w, sb.y0);
        g.stroke();
        const rows = Math.max(2, Math.floor(sb.h / 2.5));
        for (let r = 0; r < rows; r++) {
          const y = sb.y0 + 2.2 + (r * (sb.h - 3)) / rows;
          let x = 1.6;
          const rowLim = sb.w * (0.62 + rand() * 0.38);
          while (x < rowLim) {
            const wSeg = Math.min(1.4 + rand() * 5.2, rowLim - x);
            g.fillStyle = tone(0.3 + rand() * 0.48);
            g.fillRect(x, y, wSeg, 1.1);
            x += wSeg + 1.25;
          }
        }
      }
    } else if (kind === 4) {
      // Text 4: Full dense manuscript paragraph block with solid mini header bar
      g.fillStyle = tone(0.58);
      g.fillRect(1.5, 1.5, across * (0.45 + rand() * 0.35), 1.6);
      const rows = Math.max(4, Math.floor((along - 5) / 2.6));
      for (let r = 0; r < rows; r++) {
        const y = 4.6 + (r * (along - 6)) / rows;
        let x = 1.5;
        const rowLim = r === rows - 1 ? across * (0.35 + rand() * 0.4) : across - 2;
        while (x < rowLim) {
          const wSeg = Math.min(1.5 + rand() * 6.2, rowLim - x);
          if (wSeg < 1) break;
          g.fillStyle = tone(0.34 + rand() * 0.52);
          g.fillRect(x, y, wSeg, 1.2);
          x += wSeg + 1.1 + rand() * 1.5;
        }
      }
    } else if (kind === 5) {
      // Visual 5: Compact square QR / micro-glyph mosaic with finder corners
      const sq = Math.min(across - 3, along - 3);
      const ox = (across - sq) * 0.5;
      const oy = (along - sq) * 0.5;
      g.strokeStyle = tone(0.38);
      g.lineWidth = light ? 0.95 : 0.85;
      g.strokeRect(ox + 0.5, oy + 0.5, 4.2, 4.2);
      g.strokeRect(ox + sq - 4.7, oy + 0.5, 4.2, 4.2);
      g.strokeRect(ox + 0.5, oy + sq - 4.7, 4.2, 4.2);
      const cell = 2.1;
      for (let x = 1; x < sq - 1.4; x += cell) {
        for (let y = 1; y < sq - 1.4; y += cell) {
          if (rand() < 0.48) {
            const mw = rand() < 0.24 ? cell * 1.45 : 1.35;
            const mh = rand() < 0.22 ? cell * 1.4 : 1.35;
            g.fillStyle = tone(0.28 + rand() * 0.58);
            g.fillRect(ox + x, oy + y, Math.min(mw, sq - x), Math.min(mh, sq - y));
          }
        }
      }
    } else if (kind === 6) {
      // Visual 6: Radial spectrum / histogram waveform bars
      const bars = Math.max(6, Math.floor((along - 2) / 2.0));
      const peakPos = 0.22 + rand() * 0.56;
      const fromRight = rand() < 0.35;
      for (let b = 0; b < bars; b++) {
        const f = b / Math.max(1, bars - 1);
        const env = Math.exp(-Math.pow((f - peakPos) / 0.34, 2));
        const len = (across - 3) * (0.16 + 0.82 * env * (0.52 + rand() * 0.48));
        const y = 1.2 + (b * (along - 2.4)) / bars;
        g.fillStyle = tone(0.28 + env * 0.54);
        g.fillRect(fromRight ? across - 1.5 - len : 1.5, y, len, 1.15);
      }
    } else if (kind === 7) {
      // Visual 7: Corner-bracketed sparse data matrix
      g.strokeStyle = tone(0.36);
      g.lineWidth = light ? 0.9 : 0.8;
      g.beginPath();
      g.moveTo(1, 5.5); g.lineTo(1, 1); g.lineTo(6, 1);
      g.moveTo(across - 6, 1); g.lineTo(across - 1, 1); g.lineTo(across - 1, 5.5);
      g.moveTo(1, along - 5.5); g.lineTo(1, along - 1); g.lineTo(6, along - 1);
      g.moveTo(across - 6, along - 1); g.lineTo(across - 1, along - 1); g.lineTo(across - 1, along - 5.5);
      g.stroke();
      const step = 2.4;
      for (let x = 2.6; x < across - 2.6; x += step) {
        for (let y = 2.6; y < along - 2.6; y += step) {
          if (rand() < 0.42) {
            const pw = rand() < 0.32 ? 2.2 : 1.2;
            g.fillStyle = tone(0.26 + rand() * 0.56);
            g.fillRect(x, y, pw, 1.2);
          }
        }
      }
    } else if (kind === 8) {
      // Visual 8: Multi-column vertical barcode / equalizer strips
      const strips = 3 + Math.floor(rand() * 2);
      const sw = (across - 4) / strips;
      for (let s = 0; s < strips; s++) {
        const sx = 2 + s * sw;
        const sh = along * (0.55 + rand() * 0.38);
        const sy0 = (along - sh) * 0.5;
        g.strokeStyle = tone(0.28);
        g.lineWidth = light ? 0.8 : 0.7;
        g.beginPath();
        g.moveTo(sx, sy0); g.lineTo(sx + sw - 2, sy0);
        g.moveTo(sx, sy0 + sh); g.lineTo(sx + sw - 2, sy0 + sh);
        g.stroke();
        const rows = Math.max(3, Math.floor(sh / 2.2));
        for (let r = 0; r < rows; r++) {
          const y = sy0 + 1.4 + (r * (sh - 2.8)) / rows;
          const bw = Math.max(1.2, (sw - 2.4) * (0.35 + rand() * 0.65));
          g.fillStyle = tone(0.3 + rand() * 0.5);
          g.fillRect(sx + (sw - 2 - bw) * 0.5, y, bw, 1.05);
        }
      }
    } else {
      // Visual 9: Layered micro-sparkline / neural activation wave strip with crisp top & bottom metric lines
      g.fillStyle = tone(0.56);
      g.fillRect(1.5, 1.5, across * (0.42 + rand() * 0.28), 1.3);
      g.fillStyle = tone(0.36);
      g.fillRect(1.5, 3.8, across * (0.26 + rand() * 0.22), 1.0);
      // Two fine oscillating telemetry traces across the middle band
      const yTop = 6.5;
      const yBot = along - 5.5;
      const midY = (yTop + yBot) * 0.5;
      const amp = Math.max(2, (yBot - yTop) * 0.36);
      const phase1 = rand() * Math.PI * 2;
      const freq1 = 2.2 + rand() * 2.5;
      for (let wi = 0; wi < 2; wi++) {
        g.strokeStyle = tone(wi === 0 ? 0.72 : 0.32);
        g.lineWidth = wi === 0 ? (light ? 1.15 : 1.0) : (light ? 0.85 : 0.75);
        g.beginPath();
        const steps = 14;
        for (let s = 0; s <= steps; s++) {
          const u = s / steps;
          const x = 1.5 + u * (across - 3);
          const y = midY + Math.sin(u * Math.PI * freq1 + phase1 + wi * 1.4) * amp * (0.45 + 0.55 * Math.sin(u * Math.PI))
            + (rand() - 0.5) * amp * 0.35;
          if (s === 0) g.moveTo(x, y);
          else g.lineTo(x, y);
        }
        g.stroke();
      }
      // Crisp micro-dots along the bottom metric baseline
      let bx = 1.5;
      while (bx < across - 2.5) {
        const bw = 1.4 + rand() * 3.8;
        g.fillStyle = tone(0.3 + rand() * 0.42);
        g.fillRect(bx, along - 3, Math.min(bw, across - 2 - bx), 1.1);
        bx += bw + 1.4;
      }
    }
  };

  let lastLaneKind = [-1, -1];
  const pickDistinct = (minK: number, maxK: number, prev: number) => {
    const span = maxK - minK + 1;
    let k = minK + Math.floor(rand() * span);
    if (k === prev) k = minK + ((k - minK + 1 + Math.floor(rand() * (span - 1))) % span);
    return k;
  };

  for (let i = 0; i < cells; i++) {
    const a = (i + 0.5) * stepA;

    // Periodic crisp full-width seismograph seam line every ~9 cells (between boxes, zero empty gaps)
    if (i > 0 && i % 9 === 0) {
      const seamA = i * stepA;
      g.save();
      g.rotate(seamA);
      g.translate(lanes[0].r0, -2.5);
      const fullW = lanes[1].r1 - lanes[0].r0;
      g.fillStyle = tone(0.36);
      for (let x = 1; x < fullW - 1; x += 1.6) {
        if (rand() < 0.72) {
          const hSeg = 1 + rand() * 3.8;
          g.fillRect(x, (5 - hSeg) * 0.5, 1.0, hSeg);
        }
      }
      g.restore();
    }

    // Decide lane pairing: 35% both lanes = varied text boxes, 65% swap 1 text box + 1 visual shape across inner/outer
    const modeRoll = rand();
    let k0: number;
    let k1: number;
    if (modeRoll < 0.35) {
      k0 = pickDistinct(0, 4, lastLaneKind[0]);
      k1 = pickDistinct(0, 4, k0);
    } else if (modeRoll < 0.68) {
      k0 = pickDistinct(0, 4, lastLaneKind[0]); // inner = text
      k1 = pickDistinct(5, 9, lastLaneKind[1]); // outer = visual
    } else {
      k0 = pickDistinct(5, 9, lastLaneKind[0]); // inner = visual
      k1 = pickDistinct(0, 4, lastLaneKind[1]); // outer = text
    }
    lastLaneKind = [k0, k1];
    const kinds = [k0, k1];

    for (let li = 0; li < 2; li++) {
      // Keep ~95% density in BOTH lanes (only rare 5% breathing box so there are no big empty holes)
      if (rand() < 0.05) continue;
      const lane = lanes[li];
      const laneMid = (lane.r0 + lane.r1) * 0.5;
      const along = stepA * laneMid * 0.84;
      const across = lane.r1 - lane.r0;
      g.save();
      g.rotate(a);
      g.translate(lane.r0, -along / 2);
      drawCellShape(kinds[li], across, along);
      g.restore();
    }
  }
  return size;
}
