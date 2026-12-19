"""Non-interactive Studio jobs. All compiler output goes to a single live log."""
import ctypes
import io
import re
import sys
import traceback

import build_events
import project
from reference_data import stock_ids
from game_resources import has_index
from vehicle_runtime import library, reference_host, runners


def contain_children():
    # A non-inheritable kernel handle owned by this process until process exit.
    # Killing the worker also closes the last job handle and ends descendants.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = ctypes.c_void_p
    job = ctypes.c_void_p(kernel.CreateJobObjectW(None, None))
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    # JOBOBJECT_EXTENDED_LIMIT_INFORMATION.BasicLimitInformation.LimitFlags
    info = ctypes.create_string_buffer(144 if ctypes.sizeof(ctypes.c_void_p) == 8 else 112)
    ctypes.c_uint32.from_buffer(info, 16).value = 0x2000
    if not kernel.SetInformationJobObject(job, 9, info, ctypes.sizeof(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not kernel.AssignProcessToJobObject(job, ctypes.c_void_p(-1)):
        raise ctypes.WinError(ctypes.get_last_error())


def run(work):
    stream = io.TextIOWrapper(open(work/"build.log", "ab", buffering=0),
                              encoding="utf8", write_through=True)
    sys.stdout = sys.stderr = stream
    try:
        job = project.load(work/"job.json")
        action, data = job["action"], job["data"]
        key = job.get("runner", runners.REFERENCE)
        base = runners.directory(key)
        if action in ("install", "copy", "remove"):
            if action == "install":
                from runner_status import format_status, unavailable_status
                try:
                    print(format_status(runners.inspect(key, display=True)), flush=True)
                except (OSError,ValueError,KeyError) as exc:
                    print(unavailable_status(str(exc)), flush=True)
            if key != runners.REFERENCE:
                info=runners.inspect(key)
                if not info["abi"] or info["missing"] or info["game"]=="unknown":
                    raise ValueError(info["error"])
            if (base/"multi-host.json").exists():
                reference_host.idle(project.load(base/"multi-host.json"))
        # The launched game must outlive the staging process.
        if action != "launch":
            contain_children()
        build_events.on_stage = lambda name: print("@@stage " + name)
        stage = build_events.stage
        if action == "validate":
            stage("Project validation")
            project.validate_with_output(data, source_only=True)
            if not has_index(project.HOME):
                print("Warning: offline source check only. Stock collisions require Local setup before compilation.")
            print("Source and project checked. Compile to verify serialized dependencies. Gameplay remains unverified.")
        elif action in ("compile", "install"):
            if action == "install":
                project.environment(project.HOME)
            path = project.compile_project(data)
            stage("Package validation")
            row = library.check_build(path)
            print("Package:", path)
            if action == "install":
                # Atomic race with Cancel. Never interrupt the library transaction.
                (work/"commit").touch(exist_ok=False)
                stage("Installation")
                library.publish(row["modelId"], path,base)
                print("Installed locally. Rebuild startup between sessions.")
                if not (base/"multi-host.json").exists():
                    print("Warning: local library only. Bind an isolated game copy before startup.")
        elif action == "copy":
            source=runners.directory(data["from"])
            model=data["model"]
            if source==base or not re.fullmatch("[a-z][a-z0-9_]{1,47}",model):
                raise ValueError("Choose another profile and a valid model")
            stage("Package validation")
            row=library.check_build(source/"Installed"/model)
            if row["build"]!=runners.BUILD:
                raise ValueError("Incompatible package for native profile "+runners.BUILD)
            if row["modelHash"] in {s.zfill(16) for s in stock_ids(project.HOME)}:
                raise ValueError("Stock identity collision")
            library.publish(model,source/"Installed"/model,base)
            print("Installed existing package without recompilation:", model)
            if not (base/"multi-host.json").exists():
                print("Warning: local library only. Bind an isolated game copy before startup.")
        elif action == "remove":
            stage("Uninstalling " + data)
            library.publish(data,base=base)
        elif action in ("stage", "launch"):
            stage("Preparing startup resources")
            print("Backup:", reference_host.stage(key))
            if action == "launch":
                stage("Launching host")
                print("Host PID:", reference_host.launch(key))
        else:
            raise ValueError("Unknown job: " + action)
        return 0
    except Exception as exc:
        with (work/"developer.log").open("w",encoding="utf8") as diagnostic:
            traceback.print_exc(file=diagnostic)
        print("Error:",str(exc) or type(exc).__name__)
        print("Developer diagnostics:",work/"developer.log")
        return 1
