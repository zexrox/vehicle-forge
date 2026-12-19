# A second four-wheel donor on 1.0.2.1

Deviant is an experimental template for a fitted, two-door car. Phoenix remains the default. The vehicle class field changes classification only. Open the fitted project to choose its template. Changing the name of a Phoenix template alone leaves the wheelbase, seat positions, glass and hinges wrong.

## Reproduce the examples

Use a separate test library and the authorized inputs in [Game Data & Resources](RESOURCES.md). Keep the game closed during preparation. From a Windows source checkout with the [build prerequisites](BUILD.md), run these commands in PowerShell.

```powershell
$env:VEHICLE_FORGE_DEVIANT = '1'
.\tools\Start-Studio.ps1 -BuildEncoder
```

Use **Game Data & Resources → Scan and prepare** in that Studio session. An existing Phoenix-only cache needs a new scan. The switch adds three checked Deviant fragments from `levels.rpf` and its vehicle information from `packs.rpf`. Preparation checks the skeleton within each donor. Compiling requires the matching component catalog, title, packs, local encoder and original `data.rpf` handling catalog. Startup also requires the verified vehicle changeset and a compatible isolated runner.

Close Studio, then generate the projects in two **new** directories outside the checkout. The generator uses the local bind pose to place the hubs, seats and panel edges. It leaves the original Kestrel example intact.

```powershell
$pair = Join-Path $env:LOCALAPPDATA ("ForgeExamples-" + [guid]::NewGuid())
.\.venv\Scripts\python.exe examples/kestrel/fitted.py phoenix "$pair\Phoenix"
.\.venv\Scripts\python.exe examples/kestrel/fitted.py deviant "$pair\Deviant"
$pair
.\tools\Start-Studio.ps1
```

Open **forge_kestrel.vehicle** and **forge_kestrel_d.vehicle** in their respective folders. Opening the GLB on its own creates a fresh Phoenix project. Validate and compile each, then use the same isolated runner library for both. The first example uses the standard Kestrel ID. Use a fresh library to avoid replacing an existing Kestrel. Keep the generated files and native resources local.

### Phoenix hood clearance

The fitted Phoenix has a flat hood. Its generated project uses `fit.omit_visuals` to exclude `bonnet_mu_01b`, `bonnet_mu_01c`, `intakes_filter_01`, `intakes_manifold_01` and `induction_hrmu_base_a`. The last entry controls the optional blower assemblies. The compiler selects the existing empty choice for those assemblies. In Studio, **Phoenix blower assemblies** controls their retention. Existing projects keep their previous selection until edited. Regenerate the fitted project or uncheck these five items and recompile to apply the change.

Check the closed hood at close range and from a distance on several fresh spawns. Open and close the hood, then repeat after contact. The stock Phoenix should retain its original trim choices.

## Project and package contract

For Deviant, set both `template` and `config.donor` to `deviant`. The fitted Deviant requires `fit.private_handling_info: true` with stock coefficients. The fitted Phoenix uses stock Phoenix handling. To match this pair in an older fitted Phoenix project, clear **Independent handling profile** and recompile. Existing projects keep their settings until edited. The pair registers nine streamed add-on resources, four for Phoenix and five for Deviant.

Both examples keep native wheels and set `config.retain_donor_windows: true`. Each retained-window project needs all four panel roles. The examples use this `config.panels` object.

```json
{
  "door_left": [{"node": "DoorLeft"}],
  "door_right": [{"node": "DoorRight"}],
  "hood": [{"node": "Hood", "primitive": 0}],
  "trunk": [{"node": "Deck", "primitive": 0}]
}
```

Selectors name unique mesh instances. Omitting `primitive` assigns all surface primitives of that instance. An explicit primitive is the zero-based source index, including any skipped guides. Ambiguous instances, wheels, conflicting assignments, collapsed sections or implausible hinge locations fail validation. A small nonzero hinge gap can produce a warning. Inspect actual movement and glass clearance in game.

| Dependency | Deviant requirements |
| --- | --- |
| Skeleton and wheels | All three tiers share 290 joints. Use named wheel mounts with about 3.087 m between axles, native wheels, right-wheel orientation and the default 0.4 brake scale. Verify steering wheel motion and suspension. |
| Doors and lids | Bind to `door_dside_f`, `door_pside_f`, `bonnet_mesh` and `boot_mesh`. Preserve the droop parents and the bonnet mesh's approximately 0.00617-unit offset from its pivot. |
| Seating | Keep the donor driver and passenger markers, seat bases and movers. The driver sits about 0.188 m farther forward than in Phoenix. Custom seat placement and occupant layouts are unsupported. |
| Collision and windows | Retain the 53 groups and 54 collision children. Front door children are 42 and 45. Six pane children cover the rear sides (33, 34), windshields (35, 36) and front sides (44, 47). Fit the shell to those shapes. Collision is inherited. |
| Impact behavior | Each generated vertex borrows the full eight-byte slot 17 record from the nearest rigid donor vertex on the same part at the same detail level. The base Deviant uses the parent joints for its lids. This approximates the donor fit. Check that the body stays visible and each panel still moves independently after contact. |
| Lighting | Retain separable lamp sections with their original shader and joint masks. The base model combines lamps and body, so the compiler excludes that combined mesh. Check headlights, tail, brake and reverse lights up close and through detail changes. |
| Front trim | Two optional Deviant groups pair a damaged front bumper with matching grille trim. Use the existing empty choice on the add-on to avoid overlaying its own nose. Check repeated spawns and compare the original car separately. |
| Handling | Clone the donor's private handling map, eight components and two axle records. Keep its stock settings. Phoenix tuning ranges do not cover the Deviant steering default. Handling overrides, optional visual exclusions and native paint overrides are unsupported for this profile. |
| Startup | Each add-on has its own fragments, vehicle info and component links. Deviant also has a private handling key. Keep the donor hull link, all five Deviant body choices and the eligible fallback appearance. Each active drawable level needs its own geometry and buffer descriptors, including both medium levels. |

Project and package versions stay at 1. Packages record the component profile, optional `retainDonorWindows` and per-fragment `panelSections`. The startup index records the donor for each model. Rebuild older experimental packages. Default Phoenix projects need no new fields. The runner ABI is unchanged.

## In-game checks and rollback

1. Verify 327 stock registrations and both add-ons with distinct model IDs. Turn off deletion of the previous vehicle. Spawn the two add-ons in a clear area, leave both visible, enter each and drive each.
2. Check the driver's position, door movement, lids, steering, suspension and lights. Check a gentle front and side impact against solid scenery. Separate basic collision from the damage work in [#24](https://github.com/zexrox/vehicle-forge/issues/24).
3. Test the original Schyster Deviant and Imponte Phoenix separately. Record whether each appears and can be entered and driven, along with any menu timeout. A valid registry record alone cannot confirm this.
4. Record title, runner fingerprint, Startup ABI and pairing for [Vise Forge #9](https://github.com/zexrox/vise-forge/issues/9). Keep results specific to that pairing.

To roll back, remove the fitted examples from the isolated library using this version, rebuild startup without them and restore the previous private startup backup if needed. Clear the process switch with `Remove-Item Env:VEHICLE_FORGE_DEVIANT` before the next scan to prepare just Phoenix. Preserve the source projects and existing saves.
