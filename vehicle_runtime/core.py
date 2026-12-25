# SPDX-License-Identifier: GPL-3.0-only
"""Primitives shared by Studio and vehicle_runtime. Import no editor, importer or GUI module here."""
import hashlib
import json
from pathlib import Path
import sys

import mmh3

from .platform_support import local_app_data

ROOT = Path(__file__).resolve().parents[1]
# The runtime uses top-level modules from these folders, with or without Studio.
for _folder in (".", "research", "compiler"):
    if str(ROOT/_folder) not in sys.path:
        sys.path.insert(0, str(ROOT/_folder))
HOME = local_app_data()/"VehicleForge"
HOME.mkdir(parents=True, exist_ok=True)


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8-sig"))


def save(p, obj):
    tmp = p.with_suffix(p.suffix+".tmp")
    tmp.write_text(json.dumps(obj, indent=2), encoding="utf8")
    tmp.replace(p)


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def fingerprint(file):
    """The same SHA-256 as digest, streamed for large files."""
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def model_hash(name):
    return "%016x" % mmh3.hash64(name.encode(), signed=False)[0]


def display_name(identity):
    make = " ".join(identity["manufacturer"].split())
    name = " ".join(identity["name"].split())
    if not make or (name+" ").casefold().startswith((make+" ").casefold()):
        return name
    return make+" "+name
