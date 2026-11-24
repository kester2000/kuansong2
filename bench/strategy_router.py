"""Build one Linux deployment executable containing three separate strategy ELFs."""
import argparse
import subprocess
import tempfile
from pathlib import Path


def build(output, strategies):
    source = Path("players/long_night/route.cpp")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as directory:
        assembly = Path(directory) / "strategies.S"
        lines = [".section .rodata"]
        for role, strategy in zip(("duel","trio","multi"), strategies, strict=True):
            path = strategy.resolve(strict=True)
            escaped = str(path).replace("\\","\\\\").replace('"','\\"')
            lines += [f".global {role}_start, {role}_end",f"{role}_start:",
                      f'.incbin "{escaped}"',f"{role}_end:"]
        lines.append('.section .note.GNU-stack,"",@progbits')
        assembly.write_text("\n".join(lines)+"\n")
        subprocess.run(["c++","-O2","-std=c++20","-Ithird_party",str(source),str(assembly),
                        "-o",str(output)],check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("strategies",type=Path,nargs=3,metavar="ELF")
    args = parser.parse_args()
    build(args.output,args.strategies)
