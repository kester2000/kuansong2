"""Extend a frozen multiplayer challenge by exchanging both policies on each direct rotation."""
import argparse
from pathlib import Path

from bench.adaptive_round import read
from bench.field_challenge import challenge
from bench.selection import binary_hash


def extend(directory, referee, jobs):
    cfg = read(directory/"manifest.json")
    if cfg["size"] < 3 or "seat_order" in cfg:
        raise ValueError("expected an original single-orientation multiplayer challenge")
    if binary_hash(referee.parent/"plugins/long_night/libgame.so") != cfg["environment"]["plugin_sha256"]:
        raise ValueError("the reference judge must match the original comparison")
    challenge(Path(cfg["candidate"]), Path(cfg["incumbent"]), list(map(Path, cfg["rivals"])),
              cfg["size"], cfg["first_seed"], cfg["seeds"], jobs, directory/"paired-order",
              referee=referee, original=directory)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--referee", type=Path, default=Path("build/linux/kuansong_cli"))
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    extend(args.directory, args.referee, args.jobs)
