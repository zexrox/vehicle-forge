"""Private local installation catalog. Nothing here writes into a game directory."""
from project import *
from contextlib import contextmanager
import msvcrt
import stat

def ordinary_path(path, *, missing=False):
    """Reject Windows reparse points along a local package path."""
    path = path.absolute()
    for part in reversed((path, *path.parents)):
        try:
            info = part.lstat()
        except FileNotFoundError:
            if missing and part == path:
                return
            raise
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Linked vehicle package path")


def check_build(path):
    manifest = path/"package.json"
    ordinary_path(manifest)
    if not manifest.is_file() or manifest.stat().st_size > 4 * 1024**2:
        raise ValueError("Invalid resource manifest")
    item=load(manifest)
    from donor_profiles import package_profile
    package_profile(item)
    import handling_catalog
    handling_catalog.validate(item.get("handlingOverrides",{}),item.get("privateHandlingInfo",False))
    model=item["modelId"]
    if not re.fullmatch("[a-z][a-z0-9_]{1,47}",model) or model_hash(model)!=item["modelHash"]:
        raise ValueError("Invalid native identity")
    expected={model+s for s in (".zft","_hi.zft","_mid.zft","_vehicleinfostr.zmt")}
    if ("handlingRevision" in item and (type(item["handlingRevision"]) is not int
            or item["handlingRevision"]!=2 or item.get("privateHandlingInfo") is not True)):
        raise ValueError("Invalid handling profile revision")
    if item.get("handlingOverrides") and item.get("handlingRevision")!=2:
        raise ValueError("Recompile to apply private handling overrides")
    if item.get("privateHandlingInfo"):expected.add(model+"_handlinginfo.zmt")
    if set(item["files"])!=expected:raise ValueError("Missing or unexpected native resources")
    for name,value in {**item["files"],"startup.body":item["startupBody"]}.items():
        resource = path/name
        try:
            ordinary_path(resource)
        except FileNotFoundError as exc:
            raise ValueError("Missing native resource: "+name) from exc
        if not resource.is_file() or resource.stat().st_size > 1024**3:
            raise ValueError("Invalid resource size or type: "+name)
        if digest(resource)!=value:raise ValueError("Invalid resource: "+name)
    return item

def discover(base=None):
    base=base or HOME
    hashes=set()
    for path in (base/"Installed").glob("*/package.json"):
        if path.parent.name.startswith("."):continue
        row=check_build(path.parent)
        if path.parent.name!=row["modelId"]:raise ValueError("Invalid installation folder")
        if row["modelHash"] in hashes:raise ValueError("Duplicate installed vehicle identity")
        hashes.add(row["modelHash"])
        yield row

@contextmanager
def locked():
    lock = HOME/"library.lock"
    ordinary_path(lock, missing=True)
    with lock.open("a+b") as f:
        f.seek(0)
        msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        try:yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def publish(model,source=None,base=None):
    base=base or HOME
    folder=base/"Installed"
    if not re.fullmatch("[a-z][a-z0-9_]{1,47}",model):raise ValueError("Bad model ID")
    if source:
        from native_preflight import check_package
        metadata=check_build(source)
        if metadata["modelId"]!=model:raise ValueError("Identity mismatch")
        if metadata.get("retainDonorWindows"):
            from donor_profiles import check_inputs
            from reference_data import environment
            check_inputs(metadata["donor"],environment(HOME,compile_only=True)["archive"])
        check_package(source,model)
    with locked():
        target=folder/model
        backup=folder/(".previous-"+model)
        ordinary_path(target, missing=True)
        ordinary_path(backup, missing=True)
        if backup.exists():raise ValueError("Recover previous installation first: "+str(backup))
        with tempfile.TemporaryDirectory(dir=folder,prefix=".incoming-") as work:
            pending=Path(work)/model
            if source:
                meta=check_build(source)
                if meta["modelId"]!=model:raise ValueError("Identity mismatch")
                pending.mkdir()
                for key in [*meta["files"],"package.json","startup.body"]:
                    shutil.copyfile(source/key,pending/key)
                check_build(pending)
                from native_preflight import check_package
                check_package(pending,model)
            if target.exists():target.rename(backup)
            try:
                if source:pending.rename(target)
                refresh(base)
            except Exception:
                if target.exists():target.rename(pending)
                if backup.exists():backup.rename(target)
                raise
            if backup.exists():shutil.rmtree(backup)

def refresh(base=None):
    base=base or HOME
    rows=list(discover(base))
    catalog = [dict(model=row["modelId"],hash=row["modelHash"],
                    name=row["identity"]["name"],version=row["identity"]["version"])
               for row in rows]
    records=[]
    for row in rows:
        meta=row["identity"]
        name=display_name(meta)
        records.append(row["modelId"]+"\t"+row["modelHash"]+"\t"+name[:100]+"\n")
    catalog_path = base/"catalog.json"
    index_path = base/"addons.tsv"
    ordinary_path(catalog_path, missing=True)
    ordinary_path(index_path, missing=True)
    with tempfile.TemporaryDirectory(dir=base, prefix=".index-") as work:
        pending = Path(work)
        staged_catalog = pending/"catalog.json"
        staged_index = pending/"addons.tsv"
        save(staged_catalog, catalog)
        staged_index.write_text("".join(records),encoding="utf8")
        prior = pending/"prior.json"
        if catalog_path.exists():
            shutil.copyfile(catalog_path, prior)
        staged_catalog.replace(catalog_path)
        try:
            staged_index.replace(index_path)
        except OSError:
            if prior.exists():
                prior.replace(catalog_path)
            else:
                catalog_path.unlink()
            raise
    return rows
