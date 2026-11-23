"""Validate the JSON Schema keywords used by the three local versioned contracts."""
import json
import math
import re
from pathlib import Path

SCHEMAS = {p.name:json.loads(p.read_text(encoding="utf-8")) for p in Path(__file__).parent.glob("*.schema.json")}
TYPES = {"object":dict,"string":str,"integer":int,"number":(float,int),"null":type(None),
         "boolean":bool,"array":list}


def validate(value, schema):
    if isinstance(schema,str):
        schema = SCHEMAS[schema]
    if "$ref" in schema:
        return validate(value,SCHEMAS[schema["$ref"]])
    if "oneOf" in schema:
        matches = 0
        for option in schema["oneOf"]:
            try:
                validate(value,option)
                matches += 1
            except ValueError:
                pass
        if matches != 1:
            raise ValueError("invalid message part")
        return
    if "const" in schema and (type(value) != type(schema["const"]) or value != schema["const"]):
        raise ValueError("invalid protocol constant")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError("unsupported enumeration")
    kind = schema.get("type")
    if kind:
        kinds = [kind] if isinstance(kind,str) else kind
        if not any(isinstance(value,TYPES[k]) and not (k in ("integer","number") and isinstance(value,bool)) for k in kinds):
            raise ValueError("invalid contract type")
    if isinstance(value,dict):
        props = schema.get("properties",{})
        if not set(schema.get("required",[])) <= value.keys() or (
                schema.get("additionalProperties") is False and not value.keys() <= props.keys()):
            raise ValueError("invalid contract fields")
        for key in value.keys() & props.keys():
            validate(value[key],props[key])
    elif isinstance(value,list) and "items" in schema:
        for item in value:
            validate(item,schema["items"])
    elif isinstance(value,str) and "pattern" in schema and not re.search(schema["pattern"],value):
        raise ValueError("invalid string format")
    elif type(value) in (int,float) and (not math.isfinite(value) or value < schema.get("minimum",value)):
        raise ValueError("invalid numeric value")
