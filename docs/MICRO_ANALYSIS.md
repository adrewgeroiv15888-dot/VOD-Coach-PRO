# CS2 micro-mechanics analysis

VOD Coach now preserves the parser's 16 Hz player movement samples separately from the lighter replay HUD snapshots and exposes a per-player `micro_analysis` object in the analysis result.

## Measured from DEM

- Horizontal player speed at each recorded weapon-fire event, using the nearest preceding movement sample.
- A conservative weapon-normalized movement threshold to flag shots fired above the movement threshold.
- A measurable braking pattern when speed falls from above to below the threshold between adjacent recorded samples shortly before a shot.
- Observed firing cadence grouped into tap, short-burst and spray-sequence labels.\n- View yaw/pitch and eye-position provenance captured at each shot for future target-alignment analysis.

These are telemetry findings, not a verdict that the player made a bad decision. The system does not call every moving shot an error, nor does it claim a spray was wrong without target distance, target exposure, weapon state, and tactical context.

## Not inferable from DEM alone

- Raw mouse movement, keyboard presses, or exact counter-strafe input.
- Which enemy the player intended to aim at.
- Whether an enemy was visible to the player from their actual POV.
- Whether a tap, burst or spray was optimal in a particular duel.\n- Whether the view angle was aligned with the intended target: shot-time angles alone do not identify target intent or visibility.
- The cause of a miss from kill/shot events alone.

POV video can add visual evidence for camera/crosshair placement and target selection, but it does not recover raw input. Input capture, when legitimately available, is a separate optional source.

## Data contract

`Match.micro_frames` contains compact per-player 16 Hz movement samples (position, view angles, velocity, stance and alive state). It is persisted in the safe JSON cache; cache schema version is incremented so old entries are rebuilt.

`AnalysisResult.micro_analysis` contains:
- `summary`: counts and rates;
- `shots`: per-shot measured speed, threshold, sample age and braking evidence;
- `sequences`: observed firing cadence;
- `limitations`: explicit constraints on interpretation.

## Next technical layers

The architecture can add independently testable analyzers for angular alignment against temporally synchronized enemy positions, duel geometry, weapon-specific recoil/accuracy state, and POV alignment. Each must preserve evidence level and avoid claiming visibility or intent without a valid source.
