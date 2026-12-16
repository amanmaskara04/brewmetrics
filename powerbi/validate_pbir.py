"""Validate every PBIR JSON file of the report against Microsoft's published JSON schemas.

Run:  python powerbi/validate_pbir.py powerbi/RGM_Simulator.Report
Schemas are fetched from github.com/microsoft/json-schemas and cached in powerbi/.schema_cache.
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

from jsonschema import Draft7Validator
from referencing import Registry, Resource

CACHE = Path(__file__).parent / ".schema_cache"
PREFIX = "https://developer.microsoft.com/json-schemas/"
RAW = "https://raw.githubusercontent.com/microsoft/json-schemas/main/"


def fetch(uri: str) -> dict:
    CACHE.mkdir(exist_ok=True)
    p = CACHE / uri.replace(PREFIX, "").replace("/", "__")
    if not p.exists():
        p.write_bytes(urllib.request.urlopen(uri.replace(PREFIX, RAW), timeout=30).read())
    return json.loads(p.read_text(encoding="utf-8"))


def retrieve(uri: str) -> Resource:
    return Resource.from_contents(fetch(uri.split("#")[0]))


def validate_file(path: Path, registry: Registry) -> list[str]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    schema_uri = doc.get("$schema")
    if not schema_uri:
        return [f"{path}: missing $schema"]
    schema = fetch(schema_uri)
    v = Draft7Validator(schema, registry=registry)
    return [f"{path.name}: {'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message[:300]}"
            for e in sorted(v.iter_errors(doc), key=lambda e: list(map(str, e.absolute_path)))]


def main(root: str) -> int:
    registry = Registry(retrieve=retrieve)
    errors, n = [], 0
    for p in sorted(Path(root).rglob("*.json")):
        if "StaticResources" in p.parts or ".pbi" in p.parts:
            continue
        n += 1
        errors += validate_file(p, registry)
    for pbir in Path(root).glob("*.pbir"):
        n += 1
        errors += validate_file(pbir, registry)
    for e in errors:
        print("  x", e)
    print(f"validated {n} files: {'OK' if not errors else f'{len(errors)} error(s)'}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).parent / "RGM_Simulator.Report")))
