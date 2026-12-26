# Changelog

## Unreleased · Guided setup, independent storage and experimental Deviant donor

- Experimental [engine sound](docs/ENGINE_SOUND.md) calculated from engine data, with an optional external player and read-only telemetry. Validated offline only; native engine audio remains open.
- Shared GLB/glTF and GTA V lamp conversion preserves source light colors and channel assignments, qualifies neutral LED regions and improves dedicated DRL and reverse calibration. Full native light-state coverage remains open.
- Independent add-ons exclude inherited native license plate assemblies during startup, preserving imported plate meshes and stock vehicles. The corrected Enhanced Urus spawned successfully and the unwanted plate was absent in maintainer gameplay validation. Existing packages receive the policy on startup regeneration.

- First installation creates the selected runner's missing package library after confirmed preflight. Previously populated missing libraries remain protected.
- Launch Game reuses matching launcher player data and cache paths, preserves saved settings and protects divergent private saves. New runner binaries may require native pipeline preparation.
- Native preflight rejects inconsistent joint descriptor translations (PR #34). Per-owner chassis and selected panel deformation records are transferred per LOD during window remapping (PR #35); native damage validation remains open.

- Native driver and passenger reference poses with body scale and finger joints from locally prepared animation resources; captured poses remain separate from offline predictions.
- Editable native steering position and wheel plane orientation, with independent steering geometry bound to the rotating native joint across three LODs.
- Offline fixed-grip steering sequence preview and runtime-validated phase calculation from measured angle and range. Full motion blending, passenger heading and exact hand IK remain experimental research.

- Four-step Runner Setup Wizard detects runner folders, prepares missing tools, ABI-1 integration and runtime dependencies, and saves the ready configuration without launching the game.
- Integrated local resource preparation builds and reuses the SixNG helper, validates META/XML and prepares donor references from the authorized title.
- New runner builds use early startup archive redirection across filesystems. Only the private 4.47 GiB packs.rpf is copied; unchanged GameData is read directly with original file protection.
- Standalone source ZIP setup, secure scoped Git trust, reset/recovery, actionable diagnostics and a [beginner Quick Start](docs/QUICK_START.md). Independent Windows VM setup, installation and startup staging passed using a read-only GameData share; new overlay gameplay remains pending.
- Experimental [Deviant donor](docs/DEVIANT.md) selectable in Studio, with automatic local reference preparation, explicit moving panels, donor-aware materials, lighting, handling and mixed startup registration. Contributor and combined compiler evidence is documented separately from native acceptance.

- Choose a single [workspace](docs/WORKSPACE.md#workspace-location) for projects, builds, installed packages, references and recovery data. Optional migration verifies copies before switching and offers explicit cleanup of obsolete copies while protecting original game files.
- Studio remembers the manual runner target and shows conflicts with the selected executable. Missing runner and isolated game bindings now have specific recovery instructions.
- [Runner compatibility](docs/RUNNER_PROFILES.md) covers VODKA 0.7.2 through 0.8.1 and experimental PascalVODKA. Gameplay was validated on 0.7.2 and 0.8.1. Other revisions have narrower evidence.
- Startup staging detects changed package stores. A cross-drive switch keeps the live VFS swap on the runner volume.

## v0.1.0-dev.1 · Developer Preview

Desktop import, automatic wheel detection, material tools, three detail tiers, local package installation and per-vehicle handling.

Separated compilation from startup XML validation. Added a previewable support report and binary origin checks. Removed the unused image codec dependency. See [version scope, installation and recovery](docs/RELEASE.md).
