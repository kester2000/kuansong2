"""Build one Linux deployment executable containing three separate strategy ELFs."""
import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path

from bench.selection import binary_hash
from runtime.strategy_names import BY_NAME, executable_name, strategy_name


def write_versions(output, strategies, exact):
    versions = {}
    checked = set()
    for size in range(2, 9):
        path = Path(exact.get(size, strategies[min(size, 4) - 2]))
        name = executable_name(path)
        if name in BY_NAME:
            if path not in checked and binary_hash(path) != BY_NAME[name]["sha256"]:
                raise ValueError(f"registered strategy digest differs: {path}")
            checked.add(path)
            versions[str(size)] = strategy_name(name, size)
        else:
            suffix = re.search(r"_(v[0-9]+(?:\.[0-9]+)?)$", name)
            versions[str(size)] = suffix[1] if suffix else name
    Path(str(output) + ".versions.json").write_text(json.dumps(versions) + "\n", encoding="utf-8")


def build(output, strategies, exact=None):
    source = Path("players/long_night/route.cpp")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        assembly = Path(directory) / "strategies.S"
        lines = [".section .rodata"]
        entries = list(zip(("duel","trio","multi"), strategies, strict=True))
        exact = exact or {}
        for size, strategy in sorted(exact.items()):
            if not isinstance(size,int) or not 4 <= size <= 8:
                raise ValueError("expected a four- to eight-seat override")
            entries.append((f"exact_{size}",strategy))
        for role, strategy in entries:
            path = strategy.resolve(strict=True)
            escaped = str(path).replace("\\","\\\\").replace('"','\\"')
            lines += [f".global {role}_start, {role}_end",f"{role}_start:",
                      f'.incbin "{escaped}"',f"{role}_end:"]
        lines.append('.section .note.GNU-stack,"",@progbits')
        assembly.write_text("\n".join(lines)+"\n")
        extra = []
        if exact:
            selector = Path(directory) / "selector.cpp"
            declarations = [f"extern const char exact_{n}_start[], exact_{n}_end[];" for n in sorted(exact)]
            cases = [f"case {n}: begin=exact_{n}_start; end=exact_{n}_end; break;" for n in sorted(exact)]
            selector.write_text("\n".join([*declarations, "void exact_policy(int size, const char*& begin, const char*& end){",
                                           "switch(size){",*cases,"}}",""]))
            extra = ["-DKUANSONG_EXACT_SEATS",str(selector)]
        pending = Path(directory) / "router"
        subprocess.run(["c++","-O2","-std=c++20","-Ithird_party",str(source),str(assembly),*extra,
                        "-o",str(pending)],check=True)
        write_versions(output, strategies, exact)
        pending.replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("strategies",type=Path,nargs=3,metavar="ELF")
    args = parser.parse_args()
    build(args.output,args.strategies)
