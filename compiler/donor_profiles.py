"""Title 1.0.2.1 only. Reference order is high, medium, base, info and handling."""
import hashlib
from pathlib import Path

TIERS=("_hi","_mid","")
PINS={
    "phoenix": ("0fd9d27f85b227e739068ddb46714ad31b8b5e4b3121bbef2d0fd8c78bfe43ee",
                "926df76ca010d550c5a263c6b50d7a5a1517687b6a4bf3b8c005ef4be59ceef2",
                "3916a4c9ad1d2895df6ddf2d15dc09703413092404a65a82739e13886763a2ee",
                "1970d79241e6d528776d5c84b0a95a4d0c08be5c46143f958a2a3a46fd783718",
                "b557fd1a32d332aa91acda45444fd41a4e16cbb54eba9a70c1bfd16eebdd0daa"),
    "deviant": ("c9635f86d4c7bbb1d6fba7d49b575c79858e444ed17cc53fa1a80197059bd6ba",
                "b2e4844b54d2c3984600e0d5cf881cc6bdf22804527b6a672c178f740fa20356",
                "bd4868427c80f8a15b7384991a2e9b5bf32aba5b650d5fc48f091a79f4050340",
                "61ea4a3e03ca168e5db2667a662de6eb4322f0066f8abcbff9a9b7ed6cc8562b",
                "dd722e27452b19f4a89fde2f213c242e44a44099bedae9d89134e0fac95ad5e3"),
}

def require(donor):
    if not isinstance(donor,str) or donor not in PINS:
        raise ValueError(f"Unsupported native donor {donor!r}")
    return donor

def package_profile(row):
    donor=require(row.get("donor"))
    cat=row.get("componentCatalog")
    if (row.get("build")!="1.0.2.1" or type(row.get("version")) is not int or row["version"]!=1
            or not isinstance(cat,dict) or cat.get("binding")!="startup"
            or cat.get("profile")!=donor or type(cat.get("variants")) is not int or cat["variants"]!=1):
        raise ValueError("Wrong native build, version or component profile for "+donor)
    retain=row.get("retainDonorWindows",False)
    if type(retain) is not bool:
        raise ValueError("Invalid window mode")
    if donor=="deviant":
        if not retain or row.get("privateHandlingInfo") is not True or row.get("handlingRevision")!=2:
            raise ValueError("Deviant requires retained windows and current private handling")
        if any(row.get(k) for k in ("handlingOverrides","omitVisuals","occupantLayout","paintRGB")):
            raise ValueError("Unqualified Deviant fit overrides")
    if retain:
        groups=row.get("panelSections",{})
        if not isinstance(groups,dict) or len(groups)!=3 or any(
                not isinstance(g,dict) or set(g)!={"hood","trunk","door_left","door_right"} for g in groups.values()):
            raise ValueError("Retained windows require all four moving panels at every tier")
    return donor

def pinned_reference(donor,suffix,ref):
    if ref["source_sha256"]!=PINS[require(donor)][TIERS.index(suffix)]:
        raise ValueError("Unexpected donor fragment "+donor+suffix)

def info_path(folder,donor):
    return folder/("vehicle-info.bin" if require(donor)=="phoenix" else "deviant-info.bin")

def check_inputs(donor,archive):
    from reference_data import reference
    from handling_info import clone
    from handling_catalog import original
    for suffix in TIERS:
        path,ref=reference(require(donor)+suffix+".zft")
        pinned_reference(donor,suffix,ref)
    info=info_path(path.parent,donor)
    if (not info.is_file() or info.is_symlink() or info.stat().st_size>1024**2
            or hashlib.sha256(info.read_bytes()).hexdigest()!=PINS[donor][3]):
        raise ValueError("Missing or incompatible "+info.name)
    clone(Path(archive),"vf_dependency_check",donor)
    data=Path(archive).with_name("data.rpf")
    if not data.is_file():
        raise ValueError("Missing data.rpf for private handling")
    original(data)
