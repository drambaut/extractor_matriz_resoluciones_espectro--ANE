"""Valida todos los JSON del proyecto PBIP contra el esquema que declara cada uno ($schema)."""
import json, sys, pathlib, requests
from jsonschema import Draft7Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT7

ROOT = pathlib.Path(sys.argv[1])
cache = {}

def fetch(uri):
    uri = uri.split("#")[0]
    if uri not in cache:
        r = requests.get(uri, timeout=30)
        r.raise_for_status()
        cache[uri] = r.json()
    return cache[uri]

def retrieve(uri):
    return Resource.from_contents(fetch(uri), default_specification=DRAFT7)

registry = Registry(retrieve=retrieve)
errors = 0
files = [p for p in ROOT.rglob("*") if p.suffix in (".json", ".pbir", ".pbism", ".pbip") or p.name == ".platform"]
for p in sorted(files):
    data = json.loads(p.read_text(encoding="utf-8"))
    sch = data.get("$schema")
    if not sch:
        continue
    schema = fetch(sch)
    v = Draft7Validator(schema, registry=registry.with_resource(sch, Resource.from_contents(schema, default_specification=DRAFT7)))
    errs = list(v.iter_errors(data))
    if errs:
        errors += len(errs)
        print("XX", p.relative_to(ROOT))
        for e in errs[:5]:
            print("    ", "/".join(map(str, e.absolute_path)), "->", e.message[:300])
print("archivos:", len(files), "errores:", errors)
