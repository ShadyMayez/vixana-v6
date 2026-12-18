import { describe, expect, it } from "vitest";
import { Gaze, mulberry32 } from "./NeuralSphere";

describe("the ring's gaze", () => {
  const run = (seed: number, minutes: number) => {
    const gaze = new Gaze(mulberry32(seed));
    const dt = 1 / 60;
    const speeds: number[] = [];
    for (let i = 0; i < 60 * 60 * minutes; i++) speeds.push(gaze.next(dt));
    return { speeds, dt };
  };

  it("mostly goes one way, with variety, short slow spells and no jerks", () => {
    const { speeds, dt } = run(90210, 15);
    const abs = speeds.map(Math.abs);
    expect(Math.max(...abs)).toBeGreaterThan(0.4); // quick flicks
    const slow = abs.filter((v) => v < 0.1).length / abs.length;
    expect(slow).toBeLessThan(0.14); // slow spells are a small share of the time
    expect(slow).toBeGreaterThan(0.01); // but they happen
    const down = speeds.filter((v) => v > 0.02).length / speeds.length;
    expect(down).toBeGreaterThan(0.05); // it does go the other way sometimes
    expect(down).toBeLessThan(0.3); // but mainly up
    const jump = Math.max(...speeds.slice(1).map((v, i) => Math.abs(v - speeds[i])));
    expect(jump / dt).toBeLessThan(1.5); // acceleration stays gentle (rad/s per second)
    expect(speeds.reduce((a, v) => a + v * dt, 0)).toBeLessThan(-30); // and it keeps turning up overall
  });

  it("does not follow the same script each time", () => {
    const a = run(1, 3).speeds;
    const b = run(2, 3).speeds;
    expect(a.some((v, i) => Math.abs(v - b[i]) > 0.1)).toBe(true);
  });
});
