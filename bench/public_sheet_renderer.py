#!/usr/bin/env python3
"""Record the printed labels in a local referee's public opening sheet."""
import base64
import json
import os
import re
import subprocess
import sys
from pathlib import Path


LABEL = re.compile(rb'<br><font color=red>(EXIT )?([0-9]+)</font></b>')
PLACEHOLDER = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+"
    "Av4N70a4AAAAAElFTkSuQmCC"
)


def main():
    args = sys.argv[1:]
    output = Path(args[args.index("--output") + 1])
    markup = sys.stdin.buffer.read()
    # v2.0.7 repeats some block titles below the pool to illustrate open doors.
    pool_markup = markup.partition("区块变化图例".encode())[0]
    labels = ["E" * bool(exit_label) + number.decode("ascii") for exit_label, number in LABEL.findall(pool_markup)]
    if len(labels) == 16 and len(set(labels)) == 16 and sum(x.startswith("E") for x in labels) == 4:
        output.with_suffix(".labels.json").write_text(json.dumps(labels),encoding="utf-8")
        return subprocess.run([os.environ["KUANSONG_ORIGINAL_RENDERER"], *args],input=markup).returncode
    # Preserve the message boundaries. The tournament strategies use the opening
    # labels and visible text, and do not analyze any of the other diagrams.
    output.write_bytes(PLACEHOLDER)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
