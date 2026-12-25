"""Compiled output and profile-specific installs. Session VFS stays with the runner."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import uuid

SETTINGS = "package-storage.json"


def config(home):
    import workspace_paths
    selection = workspace_paths.state(home)
    key = selection["active"]
    if key:
        folder = Path(selection["locations"][key])/"Builds"
        generation = ".vf-installed-"+key
        stores = {name: str(folder/generation/name)
                  for name in selection.get("stores", {}).get(key, [])}
        for name in selection.get("legacy", {}).get(key, []):
            if name not in stores:
                raise ValueError("Invalid legacy package store")
            base = folder.parent if name == "reference" else folder.parent/"Runners"/name/"VehicleForge"
            stores[name] = str(base/"Installed")
        return dict(schema=1, directory=str(folder), generation=generation, stores=stores)
    try:
        data = json.loads((home/SETTINGS).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("stores"), dict):
        raise ValueError("Invalid compiled package settings. Check " + str(home/SETTINGS))
    def local(value):
        return (isinstance(value, str) and Path(value).is_absolute()
                and not value.startswith(chr(92)*2) and ".." not in Path(value).parts)
    def generation(value):
        return isinstance(value, str) and re.fullmatch(r"[.]vf-installed-[0-9a-f]{32}", value)
    if not local(data.get("directory")) or not generation(data.get("generation")):
        raise ValueError("Invalid compiled package directory or generation")
    for key, value in data["stores"].items():
        if not re.fullmatch("reference|[0-9a-f]{24}", key) or not local(value):
            raise ValueError("Invalid installed package store")
        base = home if key == "reference" else home/"Runners"/key/"VehicleForge"
        path = Path(value)
        if path != base/"Installed" and not (generation(path.parent.name) and path.name == key):
            raise ValueError("Invalid installed package path")
    return data


def location(home):
    data = config(home)
    return Path(data["directory"]) if data else home/"Builds"


def check_folder(path, *, write=False, required=1):
    from .library import ordinary_path
    if not path.is_absolute() or str(path).startswith("\\\\") or ".." in path.parts:
        raise ValueError("Choose an absolute local package directory.")
    ordinary_path(path)
    if not path.is_dir():
        raise ValueError("Missing compiled package directory: " + str(path))
    if write:
        if shutil.disk_usage(path).free < required:
            raise ValueError("Insufficient free space on the compiled package drive.")
        with tempfile.NamedTemporaryFile(dir=path):
            pass
    return path


def builds(home, *, write=False):
    try:
        data = config(home)
        path = Path(data["directory"]) if data else home/"Builds"
        if data:
            check_folder(path/data["generation"])
        elif not path.exists():
            from .library import ordinary_path
            ordinary_path(path,missing=True)
            if not write:
                return path  # A fresh default library has no generated output yet.
            path.mkdir()
        return check_folder(path, write=write)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        reason = "check the folder and write permissions" if isinstance(exc, OSError) else str(exc)
        raise ValueError(f"Compiled packages unavailable: {reason}. Reconnect the drive or change Settings > Workspace.") from exc


def profile(base):
    if base.parent.parent.name == "Runners" and base.name == "VehicleForge":
        return base.parents[2], base.parent.name
    return base, "reference"


def runtime_data(base):
    """Generated runtime catalog under the currently selected workspace."""
    import workspace_paths
    home,key=profile(base)
    root=workspace_paths.root(home)
    if root==home:
        return base
    return root/"RunnerSessions"/key/"VehicleForge"


def installed(base, *, checked=True):
    home, key = profile(base)
    data = config(home)
    if not data:
        import workspace_paths
        selection = workspace_paths.state(home)
        returned = selection.get("returned")
        if returned and key in selection.get("returnedStores",[]):
            store = home/"Builds"/(".vf-installed-"+returned)/key
            if checked:
                check_folder(store)
            return store
        return base/"Installed"
    root = Path(data["directory"])/data["generation"]
    path = Path(data["stores"].get(key, root/key))
    if checked:
        import workspace_paths
        workspace_paths.root(home)  # Check the selected volume before creating a new store.
        # A newly registered runner has no package directory yet. Never
        # recreate a missing known store or substitute an empty library.
        if key not in data["stores"]:
            check_folder(root)
            path.mkdir(exist_ok=True)
        check_folder(path)
        next(path.iterdir(), None)
    return path


def storage_id(base):
    path = installed(base)
    if path == base/"Installed":
        return None
    return hashlib.sha256(str(path).casefold().encode()).hexdigest()


def validate(home, target, projects):
    target = check_folder(target, write=True).resolve(strict=True)
    if target == Path(target.anchor):
        raise ValueError("Select a dedicated folder, not a drive root.")
    if target != (home/"Builds").resolve() and (home.resolve().is_relative_to(target)
            or target.is_relative_to(home.resolve())):
        raise ValueError("Choose a folder outside Studio application data.")
    projects = projects.resolve()
    if projects.is_relative_to(target) or target.is_relative_to(projects):
        raise ValueError("Keep projects and compiled packages in separate directories.")
    return target


def configure(home, target, projects, *, migrate=False):
    """Copy verified package files only. Publish the new mapping last."""
    from .core import save
    from . import library
    target = validate(home, target, projects)
    with library.locked():
        old = location(home)
        if old.resolve() == target:
            return
        if migrate and (old.resolve().is_relative_to(target) or target.is_relative_to(old.resolve())):
            raise ValueError("Choose non-overlapping package folders.")
        generation = ".vf-installed-" + uuid.uuid4().hex
        stores = {}
        copies = []
        bases = [home]
        if (home/"Runners").exists():
            bases.extend(p for p in (home/"Runners").glob("*/VehicleForge")
                         if re.fullmatch("[0-9a-f]{24}", p.parent.name))
        for base in bases:
            _, key = profile(base)
            current = installed(base, checked=migrate)
            destination = target/generation/key
            if not migrate:
                # A nonempty or disconnected installation remains authoritative.
                if not current.is_dir() or any(current.iterdir()):
                    destination = current
            else:
                check_folder(current)
                for src in current.iterdir():
                    if src.name.startswith("."):
                        raise ValueError("Resolve pending installation backups before migration.")
                    if not src.is_dir():
                        raise ValueError("Unexpected installation entry: " + src.name)
                    copies.append((src, destination/src.name))
            stores[key] = str(destination)
        if migrate:
            for child in builds(home).iterdir():
                if child.is_dir() and (child/"native/package.json").is_file():
                    dest = target/child.name
                    if dest.exists():
                        raise ValueError("Build already exists at destination: " + child.name)
                    copies.append((child/"native", dest/"native"))
        files = []
        for src, dest in copies:
            row = library.check_build(src)
            if dest.parent.parent.name == generation and row["modelId"] != src.name:
                raise ValueError("Installed package identity mismatch: "+src.name)
            for name in ("package.json", "startup.body", *row["files"]):
                files.append((src/name, dest/name))
        check_folder(target, write=True, required=1+sum(src.stat().st_size for src,_ in files))
        with tempfile.TemporaryDirectory(dir=target, prefix=".vf-copy-") as work:
            stage = Path(work)
            (stage/generation).mkdir()
            for path in map(Path, stores.values()):
                if path.parent == target/generation:
                    (stage/generation/path.name).mkdir()
            for src, dest in files:
                pending = stage/dest.relative_to(target)
                pending.parent.mkdir(parents=True, exist_ok=True)
                copy_verified(src, pending)
            for src, dest in copies:
                if library.check_build(stage/dest.relative_to(target)) != library.check_build(src):
                    raise ValueError("Package changed during migration.")
            # Same-volume Windows rename refuses an existing destination.
            for child in list(stage.iterdir()):
                if (target/child.name).exists():
                    raise ValueError("Package destination already exists: " + child.name)
                child.rename(target/child.name)
        save(home/SETTINGS, dict(schema=1, directory=str(target), generation=generation, stores=stores))


def scan(source, relative):
    from .library import ordinary_path
    ordinary_path(source)
    if source.is_dir():
        yield source, relative, None
        for child in source.iterdir():
            yield from scan(child, relative/child.name)
    elif source.is_file():
        stat = source.stat()
        yield source, relative, (stat.st_size, stat.st_mtime_ns)
    else:
        raise ValueError("Unsupported workspace entry: " + str(source))


def copy_verified(src, dst):
    from .core import fingerprint
    with src.open("rb") as inp, dst.open("xb") as out:
        shutil.copyfileobj(inp, out)
    shutil.copystat(src, dst)
    if fingerprint(src) != fingerprint(dst):
        raise ValueError("Workspace copy verification failed: " + str(src))
