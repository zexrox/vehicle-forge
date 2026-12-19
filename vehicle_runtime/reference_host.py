"""Optional deployment for a private, isolated 1.0.2.1 development copy."""
import hashlib,os,subprocess,sys,tempfile,zlib
from contextlib import ExitStack
from pathlib import Path
from reference_data import stock_ids, environment
from project import HOME,load,save
from .library import locked,refresh
from .startup import compile_set,ENTRY,STORED

def idle(profile):
    tasks=subprocess.check_output(["tasklist.exe","/fo","csv","/nh"],stderr=sys.stderr,creationflags=subprocess.CREATE_NO_WINDOW)
    if ('"'+profile["process"]+'"').lower().encode() in tasks.lower():
        raise ValueError("Close the test host first")

from . import runners

def stage(key=runners.REFERENCE):
    base=runners.require(key)
    path=base/"multi-host.json"
    cfg=load(path)
    root=Path(cfg["root"]).resolve(strict=True)
    target=(root/cfg["provider"]).resolve()
    archive=runners.isolated_archive(cfg["privateArchive"],environment(HOME)["archive"])
    if not target.is_relative_to(root/"data") or target.name!="vise_addons":
        raise ValueError("Unsafe startup resource provider path")
    with locked(), ExitStack() as staging:
        if runners.archive_in_use(archive,key):
            raise ValueError("A separate private game copy is required")
        idle(cfg)
        refresh(base)
        # Only the scratch directory belongs to this attempt. Keep restore-* for recovery.
        work=Path(staging.enter_context(tempfile.TemporaryDirectory(dir=target.parent,prefix=".vehicles-")))
        checksum=compile_set(work,base)
        idle(cfg)
        backup=Path(tempfile.mkdtemp(dir=HOME,prefix="restore-"))
        with archive.open("r+b") as f, ExitStack() as rollback:
            f.seek(ENTRY)
            previous=f.read(STORED)
            if len(previous)!=STORED or hashlib.sha256(zlib.decompress(previous)).hexdigest()!=cfg["lastBody"]:
                raise ValueError("Unknown private host state")
            (backup/"previous.deflate").write_bytes(previous)
            save(backup/"profile.json",cfg)
            new=(work/"startup.deflate").read_bytes()
            if len(new)!=STORED:raise ValueError("Invalid startup resource size")

            def write_payload(payload):
                f.seek(ENTRY)
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())

            # Undo completed moves in reverse order even if another rollback step fails.
            if target.exists():
                prior=target.rename(backup/"provider")
                rollback.callback(prior.rename,target)
            work.rename(target)
            rollback.callback(target.rename,work)
            if new!=previous:
                rollback.callback(write_payload,previous)
                write_payload(new)
            f.seek(ENTRY)
            if f.read(STORED)!=new:raise IOError("Private readback failed")
            save(path,dict(cfg,lastBody=checksum))
            rollback.pop_all()
    return backup

if __name__=="__main__":print(stage())


def launch(key=runners.REFERENCE):
    """Launch a locally configured reference host with the current snapshot."""
    base=runners.require(key)
    cfg=load(base/"multi-host.json")
    root=Path(cfg["root"]).resolve(strict=True)
    provider=root/cfg["provider"]
    with locked():
        idle(cfg)
        index=load(provider/"index.json")
        rows=refresh(base)
        if index["models"]!=sorted(row["modelId"] for row in rows) or index["body"]!=cfg["lastBody"]:
            raise ValueError("Installed set changed. Rebuild startup before launch.")
        expected={r["modelId"]:r.get("handlingOverrides",{}) for r in rows if r.get("privateHandlingInfo")}
        if (expected and index.get("handlingRevision")!=2) or index.get("handling",{})!=expected or (expected and
                index.get("handlingDigest")!=hashlib.sha256((provider/"sdk_addons/vehiclehandling.zmt").read_bytes()).hexdigest()):
            raise ValueError("Handling catalog changed or missing. Rebuild startup before launch.")
        env=os.environ.copy()
        env.update(cfg["environment"])
        if key!=runners.REFERENCE:
            env["LOCALAPPDATA"]=str(base.parent)
            env.pop("LARP_MODS_DIR",None)
        if rows:
            env["VISE_PRIVATE_STARTUP_ADDONS"]="1"
            env["VISE_VEHICLE_LABELS"]=str(provider/"vehicles.lang")
            env["VISE_STARTUP_RESOURCES"]=str(provider/"resources.tsv")
        else:
            for key in ("VISE_STARTUP_RESOURCES","VISE_PRIVATE_STARTUP_ADDONS","VISE_PRIVATE_EARLY_FRAGMENTS"):
                env.pop(key,None)
        logs=root/"logs"
        check=logs/"studio-session.check"
        check.write_text("\n".join(stock_ids(HOME)+[r["modelHash"] for r in rows])+"\n",encoding="ascii")
        env["VEHICLE_SDK_WORLD_CONTROL"]=str(check)
        env["VEHICLE_SDK_LOAD_GATE"]=str(logs/"studio-session.disabled")
        env["VISE_PRIVATE_EARLY_INFO"]="1"
        with (logs/"studio-session.log").open("wb") as stream:
            child=subprocess.Popen([str(runners.executable(key)),*cfg["arguments"]],
                         cwd=root,env=env,creationflags=subprocess.CREATE_NO_WINDOW,stdout=stream,stderr=subprocess.STDOUT)
        return child.pid
