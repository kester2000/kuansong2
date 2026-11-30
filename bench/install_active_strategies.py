"""Install the retained strategies under their official names using the exact tournament ELFs."""
import argparse
import hashlib
import os
from pathlib import Path
import tarfile
import tempfile

from runtime.strategy_names import ACTIVE


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "bench/evolution_history/2026-11-29-verified-games/players.tar.gz"
OUTPUT = ROOT / "build/linux-players/long_night"


def install(output, requested=None):
    output.mkdir(parents=True, exist_ok=True)
    if requested and not any(requested in entry["names"] for entry in ACTIVE.values()):
        raise ValueError(f"unknown active strategy: {requested}")
    installed = []
    with tarfile.open(ARCHIVE, "r:gz") as archive:
        for legacy, entry in ACTIVE.items():
            names = [n for n in entry["names"] if not requested or n == requested]
            if not names:
                continue
            data = archive.extractfile("players/" + legacy).read()
            if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                raise ValueError(f"archived binary differs from the registered version: {legacy}")
            for name in names:
                path = output / name
                if not path.exists():
                    with tempfile.NamedTemporaryFile(dir=output, delete=False) as tmp:
                        pending = Path(tmp.name)
                    try:
                        pending.write_bytes(data)
                        pending.chmod(0o755)
                        try:
                            if os.name == "nt":
                                pending.rename(path)  # Windows refuses an existing destination.
                            else:
                                os.link(pending, path)
                        except FileExistsError:
                            pass
                    finally:
                        pending.unlink(missing_ok=True)
                if path.read_bytes() != data:
                    raise ValueError(f"another binary already uses {path}")
                installed.append(name)
    return installed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--name", help="install just this canonical name")
    args = parser.parse_args()
    print("\n".join(install(args.output, args.name)))
