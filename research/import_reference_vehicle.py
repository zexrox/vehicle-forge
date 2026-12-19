"""Compile independent native detail tiers from a local model."""
import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("destination",type=Path,help="new private output directory")
    parser.add_argument("--config", type=Path, help="vehicle import JSON")
    parser.add_argument("--base-color-tools", type=Path,
                        help="embed the source body base-color texture using the experimental reference shader binding")
    parser.add_argument("--model-id", help="emit privately named fragments for independent registration")
    args = parser.parse_args()
    if not args.model_id or not args.base_color_tools:
        parser.error("Provide the independent model identity and the texture tool directory")
    config=json.loads(args.config.read_bytes()) if args.config else {}
    from donor_profiles import require
    donor=require(config.get("donor","phoenix"))
    source=args.source.resolve(strict=True)
    dest=args.destination.resolve()
    if dest.exists():
        raise FileExistsError(dest)
    manifest={"source":source.name,"sourceSHA256":hashlib.sha256(source.read_bytes()).hexdigest(),
              "reference":donor.title(),"physics":"retained reference","tiers":{}}
    manifest["configuration"]=config
    with TemporaryDirectory(dir=dest.parent) as temp:
        out=Path(temp)/"vehicle"
        out.mkdir()
        from material_sources import store_materials
        manifest["sourceAppearance"]=store_materials(source,out)
        materials=manifest["sourceAppearance"].get("materials",[])
        complex_materials=args.base_color_tools and (args.model_id or len(materials)>1 or any(
            "baseColorTexture" not in m.get("pbrMetallicRoughness",{}) for m in materials))
        if args.model_id:
            import re
            if (not complex_materials or not re.fullmatch(r"[a-z0-9_]+", args.model_id)
                    or args.model_id in ("phoenix","deviant")):
                raise ValueError("independent export requires a distinct model ID and the complex drawable writer")
            manifest["modelId"] = args.model_id
        binding=None
        if complex_materials:
            from reference_fragment import ReferenceFragment
            from complex_drawable import DrawableWriter
            from native_materials import MaterialCompiler
            from glb_geometry import read_geometry_source
            doc,binary=read_geometry_source(source)
            from automotive import plan
            rows=plan(doc,config.get("material_overrides"))
            if config.get("import_mode","auto")!="manual":
                from complex_drawable import compatible_samplers
                for index,row in enumerate(rows):
                    material,notes=compatible_samplers(doc["materials"][index],row)
                    doc["materials"][index]=material
                    manifest["sourceAppearance"]["materials"][index]=material
                    for note in notes:
                        row["notes"].append(note)
                        print("Warning:",row["name"],note,flush=True)
            manifest["sourceAppearance"]["automotive"]=rows
            for suffix,grid in (("_hi",0),("_mid",.025),("",.08)):
                name=donor+suffix+".zft"
                from reference_data import reference as load_reference
                path,reference=load_reference(name)
                fragment=ReferenceFragment(path)
                compiler=MaterialCompiler(fragment,reference["drawable"],out/"textures",
                    args.base_color_tools.resolve()/"vehicle-texture-dictionary.exe")
                import build_events
                tier = {"_hi":"High", "_mid":"Medium", "":"Base"}[suffix]
                build_events.stage(tier + " LOD · Materials and textures")
                base=compiler.compile(manifest["sourceAppearance"],out)
                build_events.stage(tier + " LOD · Geometry")
                writer=DrawableWriter(fragment,base)
                count=writer.replace(doc,binary,config,reference,grid)
                for role,(gap,edge) in writer.hinges.items():
                    # Advisory fit margins, independent of the native motion limits.
                    prefix="Warning: review" if gap>.02 or edge>.10 else "Checked"
                    print(f"{prefix} {tier} {role} hinge, bounds gap {gap:.4f}, "
                          f"edge offset {edge:.4f} vehicle units",flush=True)
                if writer.unmatched_windows:
                    from vehicle_glass import WINDOW_BONES
                    names=[WINDOW_BONES.get(child,str(child)) for child in writer.unmatched_windows]
                    print(f"Warning: {tier} LOD has no unique glass match for {', '.join(names)}. "
                          "Breakable glass disabled for these windows.",flush=True)
                if args.model_id:
                    original = Path(name).stem
                    target = args.model_id + suffix
                    fragment.rename_vehicle(original, target)
                    name = target + ".zft"
                if config.get("wheel_source", "imported") == "native":
                    from vehicle_fit import orient_right_wheels
                    fragment.v=bytearray(orient_right_wheels(fragment.v))
                payload=fragment.finish()
                (out/name).write_bytes(payload)
                manifest["tiers"][name]={"bytes":len(payload),"geometries":count,
                    "materialSlotBase":base,"sha256":hashlib.sha256(payload).hexdigest()}
                if writer.panel_sections:
                    manifest["tiers"][name]["panelSections"]=writer.panel_sections
            (out/"automotive.json").write_text(json.dumps(rows,indent=2))
        (out/"import.json").write_text(json.dumps(manifest,indent=2))
        out.rename(dest)
