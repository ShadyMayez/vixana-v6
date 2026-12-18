import { describe, expect, it } from "vitest";
import { Gaze, mulberry32 } from "./NeuralSphere";

describe("the ring's gaze", () => {
  it("varies its speed like someone reading, and never jerks", () => {
    const gaze = new Gaze(mulberry32(90210));
    const dt = 1 / 60;
    const speeds: number[] = [];
    for (let i = 0; i < 60 * 900; i++) speeds.push(gaze.next(dt)); // fifteen minutes
    const abs = speeds.map(Math.abs);
    expect(Math.max(...abs)).toBeGreaterThan(0.36); // it sweeps faster than the resting 0.27
    expect(abs.filter((v) => v < 0.08).length).toBeGreaterThan(60 * 5); // and almost stops for a while
    // a glance back happens, but not at every slow-down: count the stretches where it turned the other way
    let backs = 0;
    speeds.forEach((v, i) => { if (v > 0.01 && !(speeds[i - 1] > 0.01)) backs++; });
    let slows = 0;
    abs.forEach((v, i) => { if (v < 0.1 && !(abs[i - 1] < 0.1)) slows++; });
    expect(backs).toBeGreaterThan(0);
    expect(backs).toBeLessThan(slows * 0.5);
    const jump = Math.max(...speeds.slice(1).map((v, i) => Math.abs(v - speeds[i])));
    expect(jump * 60).toBeLessThan(0.8); // acceleration stays gentle (rad/s per second)
    const net = speeds.reduce((a, v) => a + v * dt, 0);
    expect(net).toBeLessThan(-10); // and it still keeps turning on the whole
  });
});
