"""Generate protocol type declarations from the v1 JSON Schemas."""
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1] / "contracts"
cpp = ["#pragma once", "#include <cstdint>", "#include <optional>", "#include <string>",
       "#include <vector>", "#include <nlohmann/json.hpp>", "namespace kuansong {"]
py = ["from __future__ import annotations","from typing import Any, NotRequired, TypedDict",""]
types = {"integer":("std::int64_t","int"),"number":("double","float"),
         "string":("std::string","str"),"boolean":("bool","bool")}


def shape(name, spec):
    if "$ref" in spec:
        target = spec["$ref"].split(".")[0].title()
        return target,target
    kind = spec.get("type")
    if "const" in spec:
        return types[{int:"integer",str:"string",bool:"boolean"}[type(spec["const"])]]
    if isinstance(kind,list):
        c,p=shape(name,{**spec,"type":next(k for k in kind if k!="null")})
        return f"std::optional<{c}>",f"{p} | None"
    if kind=="array":
        c,p=shape(name+"Item",spec["items"])
        return f"std::vector<{c}>",f"list[{p}]"
    if kind=="object":
        fields=[]
        for key,sub in spec["properties"].items():
            c,p=shape(name+key.title().replace("_",""),sub)
            required = key in spec["required"]
            if not required and not c.startswith("std::optional"):
                c=f"std::optional<{c}>"
            fields.append((key,c,p,required))
        cpp.append(f"struct {name} {{")
        py.append(f"class {name}(TypedDict):")
        for key,c,p,required in fields:
            cpp.append(f"    {c} {key};")
            py.append(f"    {key}: "+(p if required else f"NotRequired[{p}]"))
        cpp.append("};")
        cpp.append(f"inline void from_json(const nlohmann::json& source, {name}& value) {{")
        for key,c,_,required in fields:
            if c.startswith("std::optional<"):
                inner=c[len("std::optional<"):-1]
                cpp.append(f'    if (source.contains("{key}") && !source.at("{key}").is_null())')
                cpp.append(f'        value.{key} = source.at("{key}").get<{inner}>();')
                cpp.append(f'    else value.{key}.reset();')
            else:
                cpp.append(f'    source.at("{key}").get_to(value.{key});')
        cpp.extend(["}",""])
        py.append("")
        return name,name
    if "enum" in spec:
        return "std::string","str"
    return types.get(kind,("nlohmann::json","Any"))


for name in ("trace","action","view"):
    shape(name.title(),json.loads((root/f"{name}.schema.json").read_text(encoding="utf-8")))
dest=root/"gen"
dest.mkdir(exist_ok=True)
(dest/"protocol.hpp").write_bytes(("\n".join([*cpp,"}"])+"\n").encode())
(dest/"protocol.py").write_bytes(("\n".join(py)+"\n").encode())
