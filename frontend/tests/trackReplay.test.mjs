import test from "node:test";
import assert from "node:assert/strict";
import { advanceReplay, createLapDistanceLookup, sampleTrack } from "../lib/trackReplay.ts";

const point = (d, speed = 100) => ({ d, x: d, y: 0, elevation: d / 10, speed, throttle: 50, brake: 0, lateral_g: 1, curvature: 0, sector: 1, drs: 0 });
const uniform = [point(0), point(25), point(50), point(75)];
const close = (a, b) => assert.ok(Math.abs(a - b) < 1e-6, `${a} should equal ${b}`);

test("uniform speed retains uniform distance and wraps negative race gaps", () => {
  const distance = createLapDistanceLookup(uniform, 100);
  close(distance(0), 0); close(distance(0.25), 25); close(distance(-0.25), 75);
  close(distance(1), 0); close(distance(4.5), 50);
});

test("a slow sector consumes more replay time than a fast sector", () => {
  const distance = createLapDistanceLookup([point(0, 50), point(25, 50), point(50, 200), point(75, 200)], 100);
  // First 25 m takes 1.8 s of this 4.5 s lap; the constant-speed mapping would show 40 m.
  close(distance(0.4), 25);
  close(distance(0.9), 90);
});

test("distance is monotonic for all samples within a lap", () => {
  const distance = createLapDistanceLookup([point(0, 50), point(25, 50), point(50, 200), point(75, 200)], 100);
  let previous = -1;
  for (let i = 0; i < 1000; i++) {
    const next = distance(i / 1000);
    assert.ok(next >= previous && next < 100);
    previous = next;
  }
});

test("track interpolation closes the final segment and keeps channels synchronized", () => {
  const middle = sampleTrack(uniform, 100, 37.5);
  close(middle.x, 37.5); close(middle.elevation, 3.75);
  const seam = sampleTrack(uniform, 100, 87.5);
  close(seam.x, 37.5); close(seam.elevation, 3.75);
  assert.deepEqual(sampleTrack(uniform, 100, -12.5), seam);
  close(sampleTrack(uniform, 100, 100).x, 0);
});

test("missing speed trace uses the existing proportional replay", () => {
  const distance = createLapDistanceLookup([], 100);
  close(distance(0.5), 50); close(distance(-0.1), 90);
});

test("the final lap plays in full and stops at the finish", () => {
  assert.ok(advanceReplay(51, 0.1, 1, 52) > 51);
  close(advanceReplay(51.99, 0.1, 10, 52), 52);
  close(advanceReplay(52, 0.1, 10, 52), 52);
});

test("resuming a suspended tab cannot skip a whole race", () => {
  close(advanceReplay(0, 60, 1, 52), 1 / 30);
  close(advanceReplay(5, -1, 1, 52), 5);
});
