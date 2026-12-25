# First change in Vehicle Forge

Choose this repository for editor logic, import, native linking or runtime state. Choose Vise Forge for the in-game menu, optional host adapter and VFS. Start with [the pinned Windows environment](BUILD.md). Launch the environment interpreter with studio/main.py. Open Kiri ’86 and run Validate project. The [tour](WORKSPACE.md) identifies the expected offline result.

## Small test-driven change

Add a synthetic log line to studio/test_release.py. Assert that an event containing a made-up private path produces a known category and that the path never appears in the JSON. Add a fixed category in studio/support_report.py if needed. Run python tools/regression.py. Reopen the preview to verify the change, then rebuild using tools/Build.ps1. Do not add a user-provided string to a report.

## Follow one import

Start at studio/project.py and step through new, validate_with_output and export. Geometry parsing is in compiler/glb_geometry.py. An exchange contains vehicle.json and source assets. The runtime validates the compiled package separately. Trace the profile-specific index writer in vehicle_runtime/library.py and session compilation in vehicle_runtime/startup.py. Helpers shared by Studio and the runtime live in vehicle_runtime/core.py, so vehicle_runtime never imports from studio. Use [the developer interfaces](API.md) and [architecture](ARCHITECTURE.md) before changing schemas.

Reproduce failures with a small synthetic asset and keep logs local. Document each migration and add a negative test for unsupported versions. Submit focused changes using the [contribution checklist](../CONTRIBUTING.md).
