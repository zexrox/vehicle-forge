"""Build the startup inputs from installed packages, using only local reference data."""
import struct,zlib,hashlib,shutil
import xml.etree.ElementTree as ET
from reference_data import stock_ids, environment, validated_changeset
from project import HOME,load,digest,model_hash,save
from pathlib import Path
from metadata_control import ENTRY,STORED,hash32
from metadata_append import BASE_SHA,pad_deflate
from startup_family import extend
from component_catalog import link_donor_info
from .library import discover, installed
from .package_storage import storage_id

def original(env):
    with Path(env["archive"]).open("rb") as f:
        f.seek(ENTRY)
        data=f.read(STORED)
    body=zlib.decompress(data)
    if hashlib.sha256(body).hexdigest()!=BASE_SHA:raise ValueError("Unexpected local donor build")
    return body,data

def compile_set(out,profile=None):
    profile=profile or HOME
    env=environment(HOME)
    stock,packed=original(env)
    entries=sorted(discover(profile),key=lambda m:m["modelId"])
    identities={s.zfill(16) for s in stock_ids(HOME)}
    if len(identities)!=327:raise ValueError("Invalid local stock index")
    filters={m["modelId"]:m.get("omitVisuals",[]) for m in entries}
    layouts={m["modelId"]:m.get("occupantLayout") for m in entries}
    classes={m["modelId"]:m.get("vehicleClass") for m in entries}
    keys=set()
    years={m["modelId"]:m["modelYear"] for m in entries if "modelYear" in m}
    localized={}
    words={}
    from .library import verified_labels
    for m in entries:
        if "labelVersion" not in m:continue
        name=m["modelId"]
        meta=m["identity"]
        texts=verified_labels(m)
        localized[name]=bool(meta["manufacturer"].strip())
        for role in ("name","make"):
            token="vsdk_"+role+"_"+name
            key=hash32(token)
            if key in words:raise ValueError("Duplicate vehicle text hash")
            if texts[key]:words[key]=(token,texts[key])
    labels_data="".join(f"{token}\t{value}\n" for token,value in words.values()).encode()
    handling=set()
    overrides={}
    packages=[]
    resources=[]
    catalogs={}
    target=out/"sdk_addons"
    from donor_profiles import package_profile,check_inputs
    donors={r["modelId"]:package_profile(r) for r in entries}
    for donor in {r["donor"] for r in entries if r.get("retainDonorWindows")}:
        check_inputs(donor,env["archive"])
    staged={}
    catalog_data=None
    for row in entries:
        name=row["modelId"]
        donor=donors[name]
        source=installed(profile)/name
        # Older installations may pass their original file hashes but still
        # carry an undersized transform palette. Reject before staging.
        from native_preflight import check_package
        check_package(source,name)
        info=name+"_vehicleinfostr"
        suffixes=["","_hi","_mid","_vehicleinfostr"]
        if row.get("privateHandlingInfo"):
            from handling_info import clone
            if (source/(name+"_handlinginfo.zmt")).read_bytes()!=clone(Path(env["archive"]),name,donor):
                raise ValueError("Incompatible private handling dependency: "+name)
            handling.add(name)
            overrides[name]=row.get("handlingOverrides",{})
            suffixes.insert(3,"_handlinginfo")
        for suffix in suffixes:
            stem=name+suffix
            meta=suffix.endswith("info") or stem==info
            hashval=("%08x"%hash32(stem)) if meta else model_hash(stem)
            if hashval in identities or not int(hashval,16) or stem in keys:
                raise ValueError("Duplicate or reserved resource: "+stem)
            identities.add(hashval)
            keys.add(stem)
            filename=stem+(".zmt" if meta else ".zft")
            data=(source/filename).read_bytes()
            if data[:5]!=(b"RSC8\x03" if meta else b"RSC8b") or len(data)!=16+sum(x&~15 for x in struct.unpack_from("<II",data,8)):
                raise ValueError("Invalid resource: "+filename)
            if not meta:
                from fragment_names import name_fields,drawable_name_field
                section=data[16:16+(struct.unpack_from("<I",data,8)[0]&~15)]
                if any(fn(section)[0]!=stem for fn in (name_fields,drawable_name_field)):
                    raise ValueError("Internal fragment name mismatch: "+stem)
            elif stem==info and hashval!=row["infoKey"]:raise ValueError("Wrong linked info key")
            staged[filename]=(source/filename,row["files"][filename])
            if hashlib.sha256(data).hexdigest()!=row["files"][filename]:raise ValueError("Changed package during staging")
            resources.append((filename,hashval))
        if row.get("retainDonorWindows"):
            from startup_package import info_resource
            from donor_profiles import info_path
            if data!=info_resource(info_path(Path(env["catalog"]).parent,donor).read_bytes(),name,donor):
                raise ValueError("Wrong vehicle info clone for "+donor)
        from component_catalog import donor_catalog
        if donor not in catalogs:
            catalogs[donor]=donor_catalog(donor,Path(env["archive"]),Path(env["catalog"]))
        linked=link_donor_info(data,catalogs[donor],name,donor)
        from native_materials import srgb
        colors=[r["linear"][:3] for r in row.get("materials",[]) if r.get("nativePart")==36]
        rgb=row.get("paintRGB",[srgb(c) for c in colors[0]] if colors else None)
        arguments=dict(donor=donor,localized=localized,years=years,handling=handling & {name},layouts=layouts,filters=filters,classes=classes,vehicle_info=info,own_body=True,early_info=linked,paint_rgb=rgb)
        single=extend(stock,name,**arguments)
        if hashlib.sha256(single).hexdigest()!=row["startupBody"]:
            # Older installed packages retain their original verified metadata.
            # Reconstruct the exact legacy body solely for the integrity check.
            previous=extend(stock,name,**arguments,_legacy_plate_attachments=True)
            if hashlib.sha256(previous).hexdigest()!=row["startupBody"]:
                previous=extend(stock,name,**arguments,_legacy_plate=True)
                if hashlib.sha256(previous).hexdigest()!=row["startupBody"]:
                    if name not in handling or row.get("handlingOverrides") or row.get("handlingRevision"):
                        raise ValueError("Rebuilt metadata does not match package: "+name)
                    old=extend(stock,name,**arguments,_legacy_plate=True,_legacy_handling=True)
                    if hashlib.sha256(old).hexdigest()!=row["startupBody"]:
                        raise ValueError("Unknown legacy handling metadata: "+name)
        packages.append((name,info,linked,rgb))
    body=stock if not packages else extend(stock,packages[0][0],donor=donors,localized=localized,years=years,handling=handling,layouts=layouts,filters=filters,own_body=True,early_info=packages[0][2],_packages=packages,classes=classes)
    from handling_info import validate_binding,validate_presets
    for name,*_ in packages:
        validate_binding(body,name,name in handling)
        if name in handling:validate_presets(body,name)
    checksum=hashlib.sha256(body).hexdigest()
    if packages:
        import workspace_paths
        cache=workspace_paths.root(HOME)/"Compression"
        cache.mkdir(exist_ok=True)
        dest=cache/(checksum+".deflate")
        if not dest.exists():
            import zopfli.zlib
            for iterations in (2,5,12):
                encoded=zopfli.zlib.compress(body,numiterations=iterations)
                if len(encoded)<=STORED-25:break
            dest.write_bytes(pad_deflate(encoded,STORED))
        packed=dest.read_bytes()
    decoder=zlib.decompressobj()
    if len(packed)!=STORED or decoder.decompress(packed)!=body or not decoder.eof or decoder.unused_data:
        raise ValueError("Startup compression readback failed")
    base=validated_changeset(env["changeset"])
    tree=ET.fromstring(base)
    listing=tree.find("fileList")
    if tree.findtext("id")!="core_vehicle_nonrpf" or len(listing)!=7 or base.count(b"</fileList>")!=1:
        raise ValueError("Expected unmodified stock changeset")
    if handling:
        import handling_catalog
        from local_game_resources import LocalGameResources
        catalog_data=handling_catalog.extend(LocalGameResources(env["title"],home=HOME).handling(),handling,overrides,donors=donors)
        original_path=b"$(target)/data/vehiclehandling"
        if base.count(original_path)!=1 or not any(
            x.findtext("fileType")=="HANDLING_FILE" and
            x.findtext("filename")==original_path.decode() for x in listing):
            raise ValueError("Missing stock HANDLING_FILE declaration")
        base=base.replace(original_path,b"common:/sdk_addons/vehiclehandling")
    declarations=[]
    for n,h in resources:
        if n.endswith(".zft"):
            declarations.append(f"<Item><filename>common:/sdk_addons/{n}</filename><fileType>STREAMING_FILE</fileType></Item>".encode())
    xml=base.replace(b"</fileList>",b"\n".join(declarations)+b"</fileList>")
    if len(ET.fromstring(xml).find("fileList"))!=7+3*len(packages):raise ValueError("Wrong declaration count")
    # No package or startup output until the whole mixed set validates.
    target.mkdir(parents=True)
    for filename,(src,digest_expected) in staged.items():
        shutil.copyfile(src,target/filename)
        if digest(target/filename)!=digest_expected:
            raise ValueError("Package changed during copy: "+filename)
    if catalog_data is not None:
        (target/"vehiclehandling.zmt").write_bytes(catalog_data)
    (out/"vehicles.lang").write_bytes(labels_data)
    (out/"startup.deflate").write_bytes(packed)
    (out/"resources.tsv").write_text("".join(f"{n}\t{h}\n" for n,h in resources),encoding="ascii")
    (out/"changesets").mkdir()
    (out/"changesets/ccs_core_vehicle_nonrpf.meta").write_bytes(xml)
    from .package_status import revision
    staged_files={p.relative_to(out).as_posix():digest(p) for p in out.rglob("*") if p.is_file()}
    from startup_family import PLATE_POLICY
    save(out/"index.json",dict(platePolicy=PLATE_POLICY,donors=donors,packageStore=storage_id(profile),stagedFiles=staged_files,body=checksum,revisions={r["modelId"]:revision(r) for r in entries},models=[r["modelId"] for r in entries],handlingRevision=2 if handling else None,handling=overrides,handlingDigest=hashlib.sha256(catalog_data).hexdigest() if handling else None))
    return checksum
