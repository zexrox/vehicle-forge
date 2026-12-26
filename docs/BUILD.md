# Windows build

Studio uses the [active workspace](WORKSPACE.md#workspace-location) for managed build output. Choose it before preparing references or building a runner in Studio. The source checkout, Python environment, external toolchains and existing runner installations keep their own paths.

Use stable standard CPython 3.12 through 3.15 for Windows x64. Start at the repository root in PowerShell. Native builds also require MSVC with the C++ workload, CMake, Git and Rust with Cargo.

~~~powershell
./tools/Start-Studio.ps1 -VerifyOffline
./tools/Start-Studio.ps1
./tools/Start-Studio.ps1 -BuildEncoder
~~~

For first-time users, Scan and prepare in Studio offers the official tool installers and builds the missing local helper after authorization. The command above is also available for manual development builds. Close the editor before manually rebuilding. The final command compiles the encoder with the Cargo lockfile, copies it to tools and opens Studio. Dependency resolution may require network access. The Developer Preview is source only. A source ZIP does not require Git metadata for Vehicle Forge itself; the build report records SHA-256 fingerprints of its native build inputs. The upstream runner and Vise Forge still require Git checkouts for revision validation. Keep the local build output on your machine.

### Existing installations

Keep your workspace, runner and approval files in place. Start the updated checkout with the same launcher. Existing project and build locations remain available in the default workspace. For another drive, select a destination in **Settings → Workspace**, click **Save**, then **Copy existing data**. If the files have already been moved, use **Open existing workspace** instead. Reopen copied projects before editing.

Use the [runner selector](RUNNER_PROFILES.md) to check the installed executable. An unchanged verified pair needs no rebuild. If the game is unbound, prepare the authorized resources and use **Prepare** in the Runner Setup Wizard. Follow the [offline or native checklist](GETTING_STARTED.md) for the expected results.

### Windows path-length workaround

If Cargo cannot check out a Git dependency because a path is too long, set a short, writable `CARGO_HOME` in the same PowerShell session before retrying the encoder build. For example, on a writable E: drive:

~~~powershell
$env:CARGO_HOME = 'E:\ForgeCargo'
./tools/Start-Studio.ps1 -BuildEncoder
~~~

Cargo fetches the locked dependencies into the new location. Use an equivalent short path on a drive you can write to.

For the native runtime, place the companion repository in a sibling folder named vise-forge. Use a developer shell.

~~~powershell
cmake -S . -B build/runtime -A x64 -DVISE_INCLUDE_DIR=../vise-forge/sdk/include
cmake --build build/runtime --config Release
ctest --test-dir build/runtime -C Release --output-on-failure
~~~

Check the CMake output for the vehicle_runtime target. Absence of the include directory disables that target. See [local setup](GETTING_STARTED.md).

Add `-DENGINE_SOUND=ON` for the optional [engine sound](ENGINE_SOUND.md) synthesis and its tests.

## Native build prerequisite checks

The offline editor and source validation do not require Rust, Visual Studio, CMake
or native game inputs. A native vehicle compile checks the locally built encoder,
all three prepared fragment references, the vehicle info resource and the original
stock metadata before processing the source model. Compile and install also checks
the startup changeset and displays the runner compatibility diagnostics.

To check the encoder toolchain without building the encoder or opening the editor:

~~~powershell
.venv/Scripts/python tools/build_preflight.py encoder
~~~

The encoder's pinned OpenRage dependency requires Rust 1.95 or newer.
The check accepts stable standard CPython 3.12-3.15 x64, Git, Rust, Cargo and a small x64 MSVC
compile/link check. Start-Studio.ps1 -BuildEncoder invokes it automatically;
run Start-Studio.ps1 without -BuildEncoder for offline use.

For a runner build, append `--check-prerequisites` to the normal build command
(including `--components` or `--native-inputs` and `--profiles`). It checks the
selected Rust toolchain, the upstream manifest's declared minimum Rust version,
the x64 target and linker, and DXC where the runner compiles replacement shaders.
Source component builds additionally check CMake and CTest against the projects'
minimum versions, the MSVC C++20/Windows SDK toolchain, and the pinned external
headers and profiles. A prebuilt component set is checked against the existing
component fingerprints. The check-only command does not create the requested
output directory or launch a game. The normal runner build repeats checks in its
selected source checkout before compilation; if a check fails after the checkout
was created, fix the reported prerequisite and choose a new output directory.

## Local test pair

The component digests in vehicle_runtime/compatibility.py describe one local Windows Release build of Vise Forge f1256d0 (production binaries built before the documentation-only change) and the companion runtime. They identify binaries for acceptance testing. They do not certify gameplay. A different build must be reviewed and paired as a complete set. Never disable digest checks. Keep runner binaries and native profile files outside Git.

For a reproducible local pairing review, build both source checkouts in Release x64 with the same MSVC toolset. Import the verified Vise Forge headers and profiles through its preparation tools. Run both CTest suites and the cross-project plugin ABI smoke described in the Vise Forge build guide. Record the source commits, toolset version, test results and Get-FileHash SHA-256 for each of the five binaries and two profile JSON files. When comparing an already reviewed set, use dumpbin /HEADERS, /IMPORTS and /EXPORTS to localize differences and check section contents. Ignore only explained PE build metadata during comparison. The actual component check always uses full, unmodified file hashes. An ABI smoke result does not approve the host or enable production fingerprints.

For deployment, arrange a verified local component set in a folder with vise_core.dll and xinput1_4.dll at its root, the two JSONs under profiles, and vise-menu.asi, vise-vfs.asi and vehicle_runtime.asi under plugins. Use **Runner profiles → Install / repair Vise Forge** and select that folder. The selected files must match the pinned set and the runner executable must match a supported fingerprint. No reference installation is needed for this operation. Rebuilds with different hashes remain under review until validated with the matching adapter-enabled host.

## Regression suite

Run python tools/regression.py from the repository root with the documented dependencies. The command regenerates the rigid test mesh, runs the Studio security tests and the compiler and editor regressions in temporary application directories. On Windows the only optional case needs FORGE_TEST_DATA_ARCHIVE set to a locally authorized matching data.rpf. Without it the test reports a skip. Do not put that file in the checkout or CI. These tests do not start a game.

See [Game Data & Resources](RESOURCES.md) for per-user storage and validated deployment. Keep all private inputs and generated profile files outside Git.

## Reproduce the pinned Windows environment

For the full development toolchain including PyInstaller, use a new CPython 3.12 x64 environment. The Studio matrix covers runtime dependencies only. Examples using .venv below assume this manual setup or the equivalent selected interpreter printed by the launcher. The platform-specific lock covers direct and transitive wheels. Keep any wheel cache outside the checkout.

~~~powershell
py -3.12 -m venv .venv
.venv/Scripts/python -m pip install --only-binary=:all: --require-hashes -r studio/windows-py312.lock
.venv/Scripts/python -m pip check
.venv/Scripts/python tools/regression.py
./tools/Start-Studio.ps1 -BuildEncoder -Python .venv/Scripts/python.exe
~~~

The encoder uses the pinned OpenRage revision. The paired runtime build requires the external native headers in the Vise Forge source checkout. Set VISE_INCLUDE_DIR to the actual local sdk/include directory. Ordinary pull requests use only this repository. No workflow deploys a plugin or runs a game.

## Build a local ABI-1 reference runner

Use Python 3.12, Git, Rust with the `x86_64-pc-windows-msvc` target, and
Visual Studio C++ Build Tools with the Windows SDK. Check out the exact
upstream commit and prepare the local Vise Forge and Vehicle Forge Runtime
components using the build steps above.

| Script selector | Upstream | Commit |
|---|---|---|
| `larp-city` | [LARP City](https://github.com/larpcity/larp) | `cb5d7f63daea6511946979887c7ffceb70fa6669` |
| `vodka-072` | [Vodka](https://git.gtahub.st/skuza/vodka) | `eeb86aeed707beb080e1be68b2aec411ac8d9cbd` |

For VODKA 0.7.2–0.8.1 and PascalVODKA use the [runner matrix and upgrade guide](RUNNER_PROFILES.md).
The original pinned selectors above remain available.

From the Vehicle Forge checkout, run this with paths to your local checkouts,
component folder, and a new build directory outside those trees.

```powershell
python tools/build_runner.py vodka-072 --upstream C:\Forge\vodka-src --vise C:\Forge\vise-forge --components C:\Forge\local-components --output C:\Forge\vodka-abi1-build
```

The script uses a separate clone at the verified commit, checks and applies
the matching patch, and runs a locked Cargo Release build. The patch sources
under `tools/runner-patches/` are separate GPL-3.0-or-later runner patches.
The bundled startup dispatcher remains in Vise Forge.

Vodka also requires runtime files beside its executable. The selected revision's
Cargo build generates DXIL shaders and their binding sidecars in
`source/target/shader-replace` and stages them beside the Cargo executable.
The Forge build now copies the complete matching inventory into
`verified-pair` or `evaluation-pair`, including nested shader variants. Keep DXC
available as described in the upstream build guide. The build obtains the
revision's required x64 Agility SDK using the checked-out upstream
`scripts/get-runtimes.ps1 -Components D3D12` when needed. This uses the
publisher's official package, upstream SHA-256 pins and Authenticode checks.
For Vodka 0.7.2 this is Microsoft.Direct3D.D3D12 1.620.2 (SDK export 620);
other supported revisions must have their own reviewed runtime profile in
`vehicle_runtime/runner-dependencies.json`. Optional graphics runtimes are
still installed through the upstream tooling when desired.

If the matching Agility SDK is already available in a local folder containing
`D3D12/`, optionally pass `--runtime-source C:\Forge\local-runtimes`.
The build also checks the executable's build directory and upstream checkout.
Only files matching the selected upstream pins are reused. The pair includes
the publisher's license files and a local shader SHA-256 manifest. No runtime
binaries are distributed with Forge source.

To repair an existing approved pair without recompiling or changing its local
approval, close the runner and use its original build output and checkouts:

```powershell
python tools/build_runner.py vodka-072 --upstream C:\Forge\vodka-src --vise C:\Forge\vise-forge --output C:\Forge\vodka-abi1-build --repair-runtime
```

Add `--runtime-source` if you have the matching publisher runtime available
locally. Repair checks the existing host and component pairing and uses its
original Cargo shader outputs. It fills missing dependencies and preserves
already verified files, including optional local files. If a required file
conflicts, move that file aside and retry. If the Cargo shader outputs are
missing, build the original revision again with DXC and the same target
configuration. Studio preflights the required runtime inventory before
staging or starting an approved Vodka runner, including older pairs.


The component folder uses the deployment layout above. To build both component
sets automatically, replace `--components` with `--native-inputs` pointing
to the authorized upstream VISE checkout and add `--profiles` pointing to the
two prepared JSON files. Put CMake and CTest on PATH. The script prepares the
five verified headers in a local Vise Forge clone, builds both Release x64
projects, runs their CTest suites, and tests the resulting Vehicle Forge
Runtime against the resulting Vise Forge offline host.

After building, the script writes `pairing-report.json` with the full SHA-256
values, source revisions, Cargo lockfile and patch fingerprints, Rust
toolchain, target and compiler path-remapping flags. Use `--rust-toolchain`
to select an exact installed rustup toolchain. The build uses the runner
lockfile and remaps local paths in Rust compilation. Identical binaries
across different compiler and linker installations remain unverified.
Only a match against the existing host-specific pins produces `verified-pair`.
Earlier comparison of the LARP City and Vodka PE files found different
timestamps and different sizes and contents for both `.text` and `.rdata`,
with the same reported linker version 14.51. This establishes that metadata
alone cannot account for the differences. The old Rust code generation,
link settings and dependency artifacts were not isolated individually.

For local development on a listed revision, add `--local-evaluation` to the
full build in an interactive terminal. After the builds and tests pass, review
the displayed provenance and enter the displayed full host SHA-256 to authorize
that pair for native evaluation. Add the executable in `evaluation-pair` to
Studio and configure an isolated game copy as usual. The approval is stored in
your local Vehicle Forge application data and bound to the exact executable
path, host hash and complete component set. Studio still verifies all hashes
and checks the exact title executable and isolated game profile. Copying a
pairing report or moving the files does not carry the approval with them.
Remove the printed approval file to revoke it. Native evaluation is separate
from the build tests and from the shared reviewed pairings.

For a newer upstream revision, use `auto` with `--check-patch` on a clean VODKA checkout. Use `--candidate` with the normal build arguments to build an
unlisted revision for review. A candidate does not qualify for local approval.
Review the host's synchronous owner-thread event before changeset jobs,
record the exact revision and shader inventory in
`vehicle_runtime/runner-revisions.json`, then repeat
the build, ABI tests and isolated native validation. Vodka commit `6a4f304`
passed the patch applicability check. Native support for that commit is
unverified. The LARP City upstream URL currently reports a takedown, so its
listed revision requires an already authorized local checkout or restored
upstream access.

## Developer Preview source launcher

### Studio interpreter selection and recovery

Install [official CPython for Windows](https://www.python.org/downloads/windows/). Tested on Windows x64 with CPython 3.12.10, 3.13.17, 3.14.3 and 3.15.3 using the matching `studio/windows-runtime-py3NN.lock` and offline Studio startup. The launcher accepts stable standard builds of these four minor versions. Prereleases, free-threaded, ARM64, 32-bit and other minor versions have no verified runtime lock. The complete native runner build remains referenced to 3.12.

The launcher probes the actual executable, checks pinned versions, imports native dependencies and runs pip check. It reuses a verified checkout environment or a healthy local .venv. Otherwise it searches the launcher, install manager, registry, standard folders and PATH and prefers the newest compatible interpreter. Store aliases are skipped. No PATH edits or uninstalls are required.

- Use `./tools/Start-Studio.ps1 -Python 'C:\Python314\python.exe' -VerifyOffline` to select an actual executable. Explicit selection fails visibly rather than choosing an unrelated Python. Omit -Python to allow fallback.
- Managed environments live in ignored `build/studio-envs`. A new environment receives its own directory. The current pointer changes only after installation and dependency checks succeed. Interrupted environments without a verification marker are ignored. Retry after fixing network access or supplying the matching wheels. Prior environments, projects and runner libraries are retained.
- For a broken environment, check the selected path and dependency error, restore the tracked lock, then rerun the launcher. Use `-WheelDirectory` for a complete offline wheel folder. Never remove hashes or install into an unrelated environment.
- Run `python tests/studio_update_fixture.py` with a supported interpreter to exercise fresh setup, reuse, a failed lock update with an empty wheel directory, recovery and replacement in a temporary checkout. It needs official wheel access. CI also runs real Studio startup and regressions for each supported minor.

Use the [official Microsoft x64 runtime](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist) if Windows lacks the runtime DLLs. You can use the offline editor with Python and the runtime wheels.

~~~powershell
./tools/Start-Studio.ps1 -VerifyOffline
./tools/Start-Studio.ps1
~~~

The locked wheels, including [PySide6 Essentials](https://pypi.org/project/PySide6-Essentials/6.12.1/) and [Shiboken6](https://pypi.org/project/shiboken6/6.12.1/), are installed directly from PyPI. For a disconnected machine use -WheelDirectory with wheels previously downloaded using the runtime lock. Keep the venv and wheel cache out of source archives. See the [Qt binding license information](https://doc.qt.io/qtforpython-6/licenses.html) for the separately installed packages. A standalone DLL bundle is a separate build output.

For native resource compilation, install [Rust](https://rustup.rs/) and the [Visual Studio C++ Build Tools](https://visualstudio.microsoft.com/downloads/), then run ./tools/Start-Studio.ps1 -BuildEncoder once. It builds the existing locked encoder locally. Use Game Data & Resources afterward for the authorized original resources. The launcher starts Studio.


For source builds on exFAT, let Studio create its managed checkouts. It uses exact repository-scoped Git trust only for validated locally recorded clones and keeps ordinary Git ownership checks for other repositories. A manually provided unowned checkout can be moved to an owned NTFS location or replaced with a new managed checkout in Studio. FAT32 workspaces are rejected before native preparation because of the per-file size limit.

## Optional launcher integration

The Windows Play helper is generated locally using the .NET Framework 4 compiler. Keep the Studio installation and its Python environment available. Follow [launcher setup and recovery](PERSISTENT_PLAY.md) after installation.
