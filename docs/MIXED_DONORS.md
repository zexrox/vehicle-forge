# Experimental Schafter3 and Itali RSX profiles

For title 1.0.2.1. Phoenix remains the default. Deviant keeps its existing moving-panel and retained-glass requirements.

## Try a mixed set

1. Prepare an authorized local title in Studio. Start with a separate test workspace.
2. Import a fixed-body model with native wheels. Choose **Schafter3** or **Itali RSX** in the donor selector. Studio prepares missing tiers on demand and retains previously prepared families. Use distinct, non-stock model IDs.
3. Keep independent handling enabled. Start without handling overrides. Remove incompatible panel assignments, retained donor glass, seat offsets and Phoenix attachment filters before switching. Rebuild all three tiers.
4. Compile each project and check the window warnings. An unmatched pane has no breakable glass. Install both packages into the same test profile. Inspect the startup index for the expected model-to-donor mapping.
5. In a fresh game session verify both vehicles, their original donors and stock Phoenix. Check seating, wheel direction, collisions, lamps, glass, damage and handling separately.

## Implementation

The startup compiler uses the existing per-model donor map. Schafter3 has seven handling children and Itali RSX has eight. The handling writer checks the source coefficients before applying per-model changes. The component linker checks donor-specific root, part and slot counts. Itali RSX shifts pool indices after the fourth pool and has a shorter linked directory. Each additional catalog is read from the matching local levels archive once per donor per compilation and checked against its pinned digest. No external catalog variables are needed.

Studio uses a fixed body for the two additional profiles. Animated custom packages from earlier experiments require a separate port with explicit panel ownership. Do not remove panel validation to load an old build. Donor selection alone does not validate occupant fit, gameplay or the maximum number of simultaneous add-ons.

## Compatibility checks

Studio enables native occupant anchor compilation for Phoenix and Deviant. The two fixed-body profiles reject native seat edits. Schafter3 accepts `fMass`, `fSteeringLock` and `fBrakeForce`. Itali RSX also accepts `fEngineInertia`. A donor switch validates the original overrides on a copy before preparing resources. Clear incompatible fields explicitly.

Schafter3 places `indicator_rf` under `headlight_hi_r`. Both detected targets are absolute. The shared joint writer subtracts the inherited displacement before applying the inverse parent rotation. The lamp callback permits this specific pair. Occupant translation retains the default rejection of nested targets.

To check the startup path locally, compile two fixed-body copies of the panel fixture with distinct IDs and private masses. Stage them in an isolated profile. Then add the fitted Phoenix and Deviant fixtures from [DEVIANT.md](DEVIANT.md) and stage again. Check the following before running a session.

- The donor map in `index.json` matches each model. Both original handling overrides survive.
- The resource names and numeric hashes in `resources.tsv` are unique and the first pair retains its mappings.
- Every file listed in `stagedFiles` matches its SHA-256 digest. The local stock input still contains 327 IDs.

This checks startup assembly only. Audio isolation, spawning, native panel motion and collision behavior require independent runtime checks. Review glass and hinge warnings on each fitted model.

## Rollback

Remove the extra packages from the test profile, rebuild the remaining set on the new version and switch back to the previous checkout. Keep the source projects. Older versions can reject the new donor IDs. There is no package version, runner ABI or VISE change.
