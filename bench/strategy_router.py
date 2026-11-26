"""Build one Linux deployment executable containing three separate strategy ELFs."""
import argparse
import subprocess
import tempfile
from pathlib import Path


def build(output, strategies, exact=None):
    source = Path("players/long_night/route.cpp")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as directory:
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
        subprocess.run(["c++","-O2","-std=c++20","-Ithird_party",str(source),str(assembly),*extra,
                        "-o",str(output)],check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("strategies",type=Path,nargs=3,metavar="ELF")
    args = parser.parse_args()
    build(args.output,args.strategies)
