# Silverstone 3D replay prototype

Open `/replay` and select Silverstone. The circuit table defaults to 3D and offers a 2D toggle. Other circuits remain in 2D while their geometry is reviewed.

## Controls

- Drag the scene to orbit; scroll or pinch to zoom.
- Use Reset view, Top view, or Follow driver for camera presets.
- Click a driver marker, a focus button, or the timing tower to select a driver.
- Click the road, choose a corner, or scrub the distance slider to inspect reference telemetry.
- Choose Follow selected driver to return the inspection cursor to the driver's position.
- Speed, Braking, and Sectors colour the road using existing model output.
- Space plays/pauses; left/right arrows step laps; R resets and pauses.

## Model boundaries

The track uses the API's authored centreline and elevation. Road width is illustrative. The prototype does not supply surveyed geometry, a pit-lane path, a physically optimised racing line, or precise overtaking trajectories.

Car locations remain a reconstruction from lap-end gaps. The replay now integrates the reference speed profile to map fractional lap time to distance, giving speed variation through corners. The selected-point readout and speed chart show **reference model telemetry**, not driver-specific measured telemetry. Race playback remains compressed to three seconds per lap at the 1× setting.

Silverstone's small final elevation difference is joined by periodic interpolation over the final track segment. This does not correct the authored elevation profiles of the other circuits or modify the physics model.

## Implementation

- `frontend/components/circuit/ReplayCircuit.tsx` owns the viewer controls and inspection cursor.
- `frontend/components/circuit/CircuitScene.tsx` loads on demand and owns Three.js rendering, orbit controls, picking, camera focus and GPU resource cleanup. Renderer initialization failure or context loss returns the view to SVG.
- `frontend/lib/trackReplay.ts` contains periodic sample interpolation, the speed-to-distance lookup and a bounded replay clock.
- `frontend/lib/hooks/useRace.ts` optionally accepts a reference trace. Existing callers without one retain proportional interpolation.
- Replay uses one progress value and publishes React updates at up to 30 Hz. The Three.js render loop operates independently and skips rendering while the scene or document is hidden.

## Checks

From `frontend`, use `npm run test:replay` for the seven mathematical regression checks. This command uses native TypeScript stripping and requires Node.js 22.6+; it was verified with Node.js 24.15.0. `npm run build` checks compilation, types and lint.

Browser interaction and visual rendering still need a dedicated browser QA pass; build success alone does not establish GPU compatibility or visual quality.
