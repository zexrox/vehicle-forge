import hashlib
import struct
import numpy as np
from reference_fragment import ReferenceFragment
from native_preflight import verify_pose

def extract(path):
    f = ReferenceFragment(path)
    data = f.v
    def read(fmt, pos):
        return struct.unpack_from("<"+fmt, data, pos)
    sk = f.ptr(f.draw+24)
    count, = read("H", sk+108)
    start = f.ptr(sk+40)
    def matrices(field):
        return np.frombuffer(data,"<f4",count*16,f.ptr(sk+field)).reshape(count,4,4)[:,:,:3]
    local, inverse = matrices(56), matrices(48)
    parents = [read("H",start+80*j+70)[0] for j in range(count)]
    verify_pose(parents,local,inverse)
    world = np.tile(np.eye(4,dtype=np.float32),(count,1,1))
    world[:,:,:3] = local
    bones = []
    wheels = []
    for j,parent in enumerate(parents):
        pos = start+80*j
        loc = f.ptr(pos+48)
        end = data.find(b"\0",loc,loc+128)
        if end < 0 or read("H",pos+72)[0]!=j or read("H",pos+76)[0]!=j:
            raise ValueError("Invalid joint record")
        name = data[loc:end].decode("ascii")
        if j:
            world[j] = world[j] @ world[parent]
        pivot = world[j,3,:3].tolist()
        bones.append(dict(name=name,index=j,parent=parent if j else None,
                          translation=read("3f",pos+16),pivot=pivot,
                          bind_matrix=world[j].flatten().tolist()))
        if name in {"wheel_lf","wheel_rf","wheel_lr","wheel_rr"}:
            wheels.append(dict(bone=name,centre=pivot))
    if len({w["bone"] for w in wheels})!=4:
        raise ValueError("Expected four reference wheel joints")
    # Each wheel shares a pair of transforms with its brake. Disambiguate
    # repeated body transforms by matching the entire four-wheel sequence.
    rows = np.frombuffer(data, "<f4").reshape(-1,4)[:,:3]
    coords = np.array([w["centre"] for w in wheels])
    candidates = np.flatnonzero(np.all(np.isclose(rows,coords[0],rtol=0,atol=2e-6),axis=1))
    candidates = [i for i in candidates if i>=3 and i+24<len(rows)
                  and np.allclose(rows[i:i+25:8],coords,rtol=0,atol=2e-6)
                  and all(np.allclose(rows[k-3:k] @ rows[k-3:k].T,np.eye(3),atol=1e-4)
                          for k in range(i,i+25,8))]
    if len(candidates)!=1:
        raise ValueError("Incompatible reference wheel transform layout")
    for j,wheel in enumerate(wheels):
        wheel["centre"] = rows[candidates[0]+j*8].tolist()
    shaders = []
    table = f.ptr(f.group+16)
    size, capacity = read("HH", f.group+24)
    if not 0<size<=capacity or table+8*size>len(data):
        raise ValueError("Invalid material table")
    for j in range(size):
        record = f.ptr(table+8*j)
        info = f.ptr(record+32)
        slots = f.ptr(record+16) if data[info+1] else None
        constants, textures = [], []
        for k in range(data[info+4]):
            key, desc = read("II", info+8+8*k)
            if desc & 3 == 0:
                index = desc >> 2
                if index>=data[info+1]:
                    raise ValueError("Invalid texture slot")
                if read("Q", slots+index*8)[0] and read("I",f.ptr(f.ptr(slots+index*8)+48)+24)[0]:
                    textures.append(dict(param=index,param_hash=f"{key:08x}"))
            elif desc & 3 == 3:
                constants.append(dict(buffer=desc&255,offset=(desc>>8)&16383,
                                      count=desc>>22,hash=f"{key:08x}"))
        shaders.append(dict(record_off=record,name_hash=f"{read('I',record)[0]:08x}",
                            textures=textures,constants=constants))
    return dict(schema=1,source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                drawable=dict(skeleton=bones,shaders=shaders),wheel_mounts=wheels)

import json
import os
import tempfile
from pathlib import Path

from game_resources import cache_path as settings

def donor_records(source, donor):
    from donor_profiles import TIERS
    records = {}
    for suffix in TIERS:
        name = donor+suffix+".zft"
        path = source/name
        if not path.is_file() or path.resolve().parent != source or path.stat().st_size > 512*1024**2:
            raise ValueError(f"Missing, linked or oversized reference file {name}")
        records[name] = extract(path)
    layouts = [[(b["name"],b["parent"]) for b in item["drawable"]["skeleton"]]
               for item in records.values()]
    if layouts[1:] != layouts[:1]*2:
        raise ValueError(f"Reference skeletons differ between detail levels for {donor}")
    return records

def generate(folder):
    source = Path(folder).resolve(strict=True)
    records = donor_records(source, "phoenix")
    if (source/"deviant.zft").is_file():
        records.update(donor_records(source, "deviant"))
    return dict(schema=1,build="1.0.2.1",source=str(source),records=records)

def validated_input(path, expected, label):
    path = Path(path).resolve(strict=True)
    if not path.is_file() or path.stat().st_size > 1024**2:
        raise ValueError(f"Invalid {label} input")
    content = path.read_bytes()
    if isinstance(expected, str):
        expected = (expected,)
    if hashlib.sha256(content).hexdigest() not in expected:
        raise ValueError(f"Expected original {label} for build 1.0.2.1")
    return content

CATALOG_SHA = "4966ff27765109cc5ad07fb5fae402c86c26dfe7683676e1b3b277b7791b628a"
XML_SHA = "253d95d423ca04409c32dbcce99d3c261644f7c452341c07edbf5dc70dffb475"

XML_EXPORT_SHA = "419b78c9b4c1429e64c7a98a7303f0ea8d1565303641aa4dff642d84ec9738a3"

def catalog_checksums():
    from provider_inputs import PREFIX
    return {581576: CATALOG_SHA, 458752: PREFIX}


def changeset_checksums():
    # The stock export differs from the older SDK baseline only in whitespace.
    return {1590: XML_EXPORT_SHA, 1594: XML_SHA}

CHANGESET_NAMES = {"ccs_core_vehicle_nonrpf.meta", "ccs_core_vehicle_nonrpf.xml"}
CHANGESET_LIMIT = 16384
# Same parsed stock document from the 1590- and 1594-byte originals.
CHANGESET_CANONICAL_SHA = "261fb38cebc45c67f65cd5539e98b71be58b68b9fb60e618b3c480d6f070cad6"


def changeset_from_bytes(content):
    """Return original bytes or a canonical rendering of the same stock document."""
    from xml.etree import ElementTree as ET

    if not content or len(content)>CHANGESET_LIMIT:
        raise ValueError("Invalid vehicle changeset size")
    if hashlib.sha256(content).hexdigest() in changeset_checksums().values():
        return content

    try:
        text=content.decode("utf-8-sig")
        body=text.lstrip()
        if body.startswith("<?xml "):
            _, separator, body=body.partition("?>")
            if not separator:
                raise ValueError("Incomplete XML declaration")
        if "<!" in body or "<?" in body:
            raise ValueError("XML declarations, extensions and entities are not supported")
        root=ET.fromstring(text)
    except (UnicodeError, ET.ParseError) as exc:
        raise ValueError("Expected a UTF-8 stock vehicle changeset") from exc

    for element in root.iter():
        element.attrib=dict(sorted(element.attrib.items()))
        if element.text is not None and not element.text.strip():
            element.text=None
        if element.tail is not None and not element.tail.strip():
            element.tail=None
    canonical=ET.tostring(root, encoding="utf-8", xml_declaration=True, short_empty_elements=False)
    if hashlib.sha256(canonical).hexdigest()!=CHANGESET_CANONICAL_SHA:
        raise ValueError("Vehicle changeset declarations do not match stock build 1.0.2.1")
    return canonical


def validated_changeset(path):
    path=Path(path).resolve(strict=True)
    if not path.is_file():
        raise ValueError("Invalid vehicle changeset input")
    with path.open("rb") as stream:
        return changeset_from_bytes(stream.read(CHANGESET_LIMIT+1))


def find_inputs(directory):
    """Match unmodified loose resources by bytes, never by file extension."""
    root = Path(directory).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Select an authorized loose resource directory")
    changesets = changeset_checksums()
    catalogs = catalog_checksums()
    expected = {**catalogs, **changesets}
    found = {}
    compatible_xml = None
    for folder, dirs, files in root.walk(follow_symlinks=False):
        dirs[:] = [n for n in dirs if not (folder/n).is_junction() and not (folder/n).is_symlink()]
        for name in files:
            path = folder/name
            if path.is_symlink() or not path.is_file():
                continue
            digest = expected.get(path.stat().st_size)
            if digest and digest not in found:
                with path.open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() == digest:
                        found[digest] = path
            if compatible_xml is None and name.casefold() in CHANGESET_NAMES:
                try:
                    validated_changeset(path)
                except (OSError,ValueError):
                    pass
                else:
                    compatible_xml=path
            xml = next((found[key] for key in changesets.values() if key in found), compatible_xml)
            catalog = next((found[key] for key in catalogs.values() if key in found), None)
            if catalog is not None and xml is not None:
                return catalog, xml
    missing = []
    if not any(key in found for key in catalogs.values()):
        missing.append("component catalog")
    if compatible_xml is None and not any(key in found for key in changesets.values()):
        missing.append("original vehicle changeset")
    raise ValueError("Missing or incompatible for 1.0.2.1: " + ", ".join(missing) + ". Select a directory with authorized loose files. Packed archives cannot be used here.")

def environment(home, *, compile_only=False):
    active = settings(home)
    if not active.is_file():
        raise ValueError("Run Vehicle Forge > Local setup before compiling.")
    obj = json.loads(active.read_text(encoding="utf-8"))
    if obj.get("schema") != 1 or obj.get("build") != "1.0.2.1":
        raise ValueError("Incompatible reference cache. Regenerate in Game Data & Resources.")
    folder = Path(obj["source"]).resolve(strict=True)
    if folder.parent != (home/"References").resolve(strict=True):
        raise ValueError("Invalid local reference location")
    missing = [label for file, label in (("catalog.pso","original component catalog PSO"),
                                         ("changeset.meta","ccs_core_vehicle_nonrpf.meta"))
               if not (compile_only and file=="changeset.meta") and not (folder/file).is_file()]
    if missing:
        raise ValueError("Reference tiers prepared. Native setup still requires " +
                         " and ".join(missing) + ". Rescan the authorized game data folder.")
    validated_input(folder/"catalog.pso", catalog_checksums().values(), "component catalog")
    if not compile_only:
        validated_changeset(folder/"changeset.meta")
    import sys
    tools = Path(getattr(sys,"_MEIPASS",Path(__file__).resolve().parents[1]))/"tools"
    if not (tools/"vehicle-texture-dictionary.exe").is_file():
        raise ValueError("Build the texture encoder in tools before compiling")
    return dict(tools=str(tools),archive=str(Path(obj["title"]).parent/"packs.rpf"),
                catalog=str(folder/"catalog.pso"),changeset=None if compile_only else str(folder/"changeset.meta"))

def prepare(title, catalog, changeset, *, profile=None, allow_partial=False):
    from vehicle_runtime.compatibility import TITLE
    title = Path(title).resolve(strict=True)
    with title.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest()!=TITLE:
            raise ValueError("Expected the supported 1.0.2.1 title build")
    from resource_packer import ResourcePacker
    import shutil
    layout = json.loads(Path(__file__).with_name("streams.json").read_text())
    from game_resources import home, write_json, check_output
    if (not catalog or not changeset) and (not allow_partial or profile is None):
        raise ValueError("Full preparation requires the component catalog and startup XML.")
    if profile is not None and any(Path(profile.get(k,"")).resolve() != Path(value).resolve()
                                   for k,value in (("title",title),("catalog",catalog),("changeset",changeset))):
        raise ValueError("Profile paths changed. Reopen Game Data & Resources.")
    for name in ("packs.rpf", "levels.rpf"):
        if not (title.parent/name).is_file():
            raise ValueError(f"Missing {name} beside the selected title.")
    catalog_bytes = validated_input(catalog, catalog_checksums().values(), "component catalog") if catalog else None
    xml_bytes = validated_changeset(changeset) if changeset else None
    root = home()/"References"
    check_output(root)
    root.mkdir(exist_ok=True,parents=True)
    folder = Path(tempfile.mkdtemp(dir=root))
    try:
        for name, spec in layout.items():
            # Keep the extra archive reads opt-in for Phoenix-only profiles.
            if name.startswith("deviant") and os.getenv("VEHICLE_FORGE_DEVIANT") != "1":
                continue
            if Path(name).name != name or spec["archive"] not in {"levels.rpf","packs.rpf"}:
                raise ValueError("Invalid local resource profile")
            _, sections = ResourcePacker.extract_streams(title.parent/spec["archive"],spec)
            if name.endswith(".zft"):
                payload = ResourcePacker.stored_vehicle_fragment(
                    b"".join(sections[:2]), b"".join(sections[2:]))
            else:
                payload = b"".join(sections)
            (folder/name).write_bytes(payload)
        if catalog_bytes:
            (folder/"catalog.pso").write_bytes(catalog_bytes)
        if xml_bytes:
            (folder/"changeset.meta").write_bytes(xml_bytes)
        result = generate(folder)
        result["stock"] = stock_index(title.parent/"packs.rpf")
        result["title"] = str(title)
        result["startupInputsComplete"] = bool(catalog_bytes and xml_bytes)
        write_json(settings(row=profile), result)
    except BaseException:
        shutil.rmtree(folder)
        raise

def reference(name="phoenix.zft"):
    if not settings().is_file():
        raise ValueError("Open Vehicle Forge > Game Data & Resources to select local fragments.")
    obj = json.loads(settings().read_text(encoding="utf8"))
    if obj.get("schema")!=1 or obj.get("build")!="1.0.2.1":
        raise ValueError("Unsupported reference schema. Prepare references again.")
    if name not in obj["records"]:
        hint = " with VEHICLE_FORGE_DEVIANT=1" if name.startswith("deviant") else ""
        raise ValueError(f"Missing local reference {name}. Scan and prepare again{hint}.")
    path = Path(obj["source"])/name
    data = obj["records"][name]
    if (not path.is_file() or path.is_symlink() or path.stat().st_size>512*1024**2
            or json.loads(json.dumps(extract(path),allow_nan=False))!=data):
        raise ValueError(f"Reference data changed for {name}. Prepare references again.")
    return path,data

def stock_index(archive):
    from late_vehicle_package import directory,system,string_bytes,u,BASE_SHA
    from metadata_control import ENTRY,STORED,PLAIN
    import zlib,mmh3
    with archive.open('rb') as stream:
        stream.seek(ENTRY)
        body=zlib.decompressobj().decompress(stream.read(STORED),PLAIN+1)
    if len(body)!=PLAIN or hashlib.sha256(body).hexdigest()!=BASE_SHA:
        raise ValueError("Unsupported vehicle metadata archive")
    blocks=directory(body)
    names=[]
    for kind,n,ptr in blocks:
        if kind==0xe59aa857:
            if n%1152: raise ValueError("Invalid vehicle definition size")
            for offset in range(0,n,1152):
                key=string_bytes(body,blocks,u("Q",body,system(ptr)+offset+8))
                names.append("%x"%mmh3.hash64(key.lower(),signed=False)[0])
    if len(names)!=327 or len(set(names))!=327:
        raise ValueError("Invalid vehicle identity count")
    return names
def stock_ids(home):
    config = settings(home)
    if config.exists():
        return json.loads(config.read_text(encoding="utf8"))["stock"]
    raise ValueError("Run Vehicle Forge > Local setup to prepare the stock identity list.")
