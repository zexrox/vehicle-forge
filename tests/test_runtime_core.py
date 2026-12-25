"""Keep vehicle_runtime usable without Studio, with unchanged shared helpers."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import project
import project_library
from test_package_status import fixture
from vehicle_runtime import core, platform_support

ROOT = Path(__file__).resolve().parents[1]
WITHOUT_STUDIO = """
import importlib, json, pkgutil, sys
from pathlib import Path
from unittest.mock import patch
root = Path(sys.argv[1])
names = {p.stem for p in (root/"studio").glob("*.py")}

class NoStudio:
    def find_spec(self, name, path=None, target=None):
        if path is None and name in names:
            raise ModuleNotFoundError("Studio module requested: " + name, name=name)

sys.meta_path.insert(0, NoStudio())
sys.path.insert(0, str(root))
import vehicle_runtime
for module in pkgutil.iter_modules(vehicle_runtime.__path__):
    importlib.import_module("vehicle_runtime." + module.name)

from vehicle_runtime import core, library
source = Path(sys.argv[2])
row = core.load(source/"package.json")
with patch("native_preflight.check_package"):
    library.publish("example", source)
    assert list(library.discover()) == [row]
    index = (core.HOME/"addons.tsv").read_text("utf-8")
    library.publish("example")
assert not list(library.discover())
print(json.dumps([str(core.HOME), index]))
"""


class RuntimeCore(unittest.TestCase):
    def test_runtime_installs_and_removes_without_studio(self):
        with tempfile.TemporaryDirectory() as folder:
            row = fixture(Path(folder)/"native")
            env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
            env.update(LOCALAPPDATA=folder, APPDATA=folder)
            result = subprocess.run([sys.executable, "-B", "-c", WITHOUT_STUDIO, str(ROOT),
                                     str(Path(folder)/"native")], cwd=folder, env=env, capture_output=True,
                                    text=True, encoding="utf-8")
            self.assertEqual(result.returncode, 0, result.stderr)
            home, index = json.loads(result.stdout)
        self.assertEqual(Path(home), Path(folder)/"VehicleForge")
        self.assertEqual(index, f"example\t{row['modelHash']}\t{core.display_name(row['identity'])}\n")

    def test_studio_keeps_its_existing_names(self):
        for name in ("HOME", "load", "save", "digest", "model_hash", "display_name"):
            self.assertIs(getattr(project, name), getattr(core, name), name)
        self.assertIs(project_library.fingerprint, core.fingerprint)
        self.assertEqual(project.ROOT, core.ROOT)
        self.assertEqual(core.HOME, platform_support.local_app_data()/"VehicleForge")

    def test_file_formats_and_identities_are_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder)/"row.json"
            core.save(file, {"name": "Kiri \u201986", "n": [1]})
            expected = '{\n  "name": "Kiri \\u201986",\n  "n": [\n    1\n  ]\n}'.replace("\n", os.linesep).encode()
            self.assertEqual(file.read_bytes(), expected)
            self.assertEqual([p.name for p in Path(folder).iterdir()], ["row.json"])
            self.assertEqual(core.digest(file), hashlib.sha256(expected).hexdigest())
            self.assertEqual(core.fingerprint(file), core.digest(file))
            file.write_bytes(b"\xef\xbb\xbf{}")
            self.assertEqual(core.load(file), {})
        self.assertEqual(core.model_hash("kiri86"), "a6cb594baee54ecc")
        self.assertEqual(core.display_name({"manufacturer": " Kiri ", "name": "86  GT"}), "Kiri 86 GT")
        self.assertEqual(core.display_name({"manufacturer": "Kiri", "name": "KIRI 86"}), "KIRI 86")
        self.assertEqual(core.display_name({"manufacturer": "", "name": "Example"}), "Example")


if __name__ == "__main__":
    unittest.main()
