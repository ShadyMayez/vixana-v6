import { describe, expect, it } from "vitest";
import { Gaze, mulberry32 } from "./NeuralSphere";

describe("the ring's gaze", () => {
  it("varies its speed like someone reading, and never jerks", () => {
    const gaze = new Gaze(mulberry32(90210));
    const dt = 1 / 60;
    const speeds: number[] = [];
    for (let i = 0; i < 60 * 240; i++) speeds.push(gaze.next(dt)); // four minutes
    const abs = speeds.map(Math.abs);
    expect(Math.max(...abs)).toBeGreaterThan(0.36); // it sweeps faster than the resting 0.27
    expect(abs.filter((v) => v < 0.08).length).toBeGreaterThan(60 * 5); // and almost stops for a while
    expect(speeds.some((v) => v > 0)).toBe(true); // a glance back
    const jump = Math.max(...speeds.slice(1).map((v, i) => Math.abs(v - speeds[i])));
    expect(jump * 60).toBeLessThan(0.6); // acceleration stays gentle (rad/s per second)
    const net = speeds.reduce((a, v) => a + v * dt, 0);
    expect(net).toBeLessThan(-10); // and it still keeps turning on the whole
  });
});
