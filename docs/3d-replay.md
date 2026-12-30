# 3D replay

Open `/replay`. Every circuit opens in 3D, with a 2D toggle. Heights are drawn three times larger than life so that climbs are visible.

## Controls

- Drag the scene to orbit; scroll or pinch to zoom.
- Use Reset view, Top view, or Follow driver for camera presets.
- Click a driver marker, a focus button, or the timing tower to select a driver.
- Click the road, choose a corner, or scrub the distance slider to inspect reference telemetry.
- Choose Follow selected driver to return the inspection cursor to the driver's position.
- Speed, Braking, and Sectors colour the road using existing model output.
- Space plays/pauses; left/right arrows step laps; R resets and pauses.

## Model boundaries

The track uses the API's authored centreline and elevation. Road width and vertical scale are illustrative. The view does not supply surveyed geometry, a pit-lane path, a physically optimised racing line, or precise overtaking trajectories.

Car locations remain a reconstruction from lap-end gaps. The replay now integrates the reference speed profile to map fractional lap time to distance, giving speed variation through corners. The selected-point readout and speed chart show **reference model telemetry**, not driver-specific measured telemetry. Race playback remains compressed to three seconds per lap at the 1× setting.

The authored elevation changes do not sum to exactly zero. The track builder spreads the difference over the lap, so every circuit ends at the height it started. Elevation does not affect lap times.

## Implementation

- `frontend/components/circuit/ReplayCircuit.tsx` owns the viewer controls and inspection cursor.
- `frontend/components/circuit/CircuitScene.tsx` loads on demand and owns Three.js rendering, orbit controls, picking, camera focus and GPU resource cleanup. Renderer initialization failure or context loss returns the view to SVG.
- `frontend/lib/trackReplay.ts` contains periodic sample interpolation, the speed-to-distance lookup and a bounded replay clock.
- `frontend/lib/hooks/useRace.ts` optionally accepts a reference trace. Existing callers without one retain proportional interpolation.
- Replay uses one progress value and publishes React updates at up to 30 Hz. The Three.js render loop operates independently and skips rendering while the scene or document is hidden.

## Checks

From `frontend`, use `npm test` for the seven mathematical regression checks. This command uses native TypeScript stripping and requires Node.js 22.6+; it was verified with Node.js 24.15.0. `npm run build` checks compilation, types and lint.
