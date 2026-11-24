"""Run and score every two-, three- and four-player combination of eight binaries."""
import argparse
import itertools
import json
import shutil
import subprocess
import sys
from pathlib import Path

from bench.selection import binary_hash, compare


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("players", nargs="+", type=Path)
    parser.add_argument("--previous", type=Path, help="promote the preceding round's top four")
    parser.add_argument("--round", type=int, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--seeds", type=int, default=4)
    parser.add_argument("--jobs", type=int, default=15)
    args = parser.parse_args()
    if args.previous:
        previous = json.loads(args.previous.read_text())
        if previous["round"] != args.round - 1 or len(args.players) != 4:
            parser.error("require the previous round and four new binaries")
        paths = {Path(p).name: Path(p) for p in previous["roster"]}
        retained = []
        for row in previous["rows"][:4]:
            original = paths[row["name"]]
            if binary_hash(original) != row["sha256"]:
                raise ValueError(f"retained executable changed: {original}")
            retained.append(original)
        args.players = retained + args.players
    if len({p.name for p in args.players}) != 8 or args.seeds < 1 or args.round < 1:
        parser.error("require eight distinct names and positive round and seed count")
    folder = Path("results/evolution") / f"round-{args.round:04d}"
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder.parent / "binaries"
    archive.mkdir(exist_ok=True)
    frozen = []
    for path in args.players:
        target = archive / path.name
        if not target.exists():
            copy = target.with_suffix(".tmp")
            shutil.copy2(path, copy)
            copy.replace(target)
        if binary_hash(target) != binary_hash(path):
            raise ValueError(f"version name reused for a different executable: {target}")
        frozen.append(target)
    # Retain compatibility with a round started before immutable archival.
    if not (folder / "schedule.json").exists():
        args.players = frozen
    else:
        prior = json.loads((folder / "schedule.json").read_text())
        locations = {Path(path).name: Path(path) for row in prior["lineups"].values() for path in row}
        args.players = [locations[path.name] for path in frozen]
    lineups = {}
    for n in (2, 3, 4):
        for indices in itertools.combinations(range(8), n):
            name = "-".join(str(i + 1) for i in indices)
            lineups[name] = [args.players[i].as_posix() for i in indices]
    plan = dict(seed=args.seed, seeds=args.seeds, lineups=lineups,
                hashes={p.name: binary_hash(p) for p in args.players})
    schedule = folder / "schedule.json"
    if schedule.exists() and json.loads(schedule.read_text()) != plan:
        raise ValueError("round configuration conflicts with existing schedule")
    schedule.write_text(json.dumps(plan, indent=2))
    arena = folder / "arena"
    subprocess.run([sys.executable, "-u", "-m", "bench.campaign", "--schedule", str(schedule),
                    "--output", str(arena), "--seeds", str(args.seeds), "--jobs", str(args.jobs),
                    "--replay-every", "32" if args.round >= 3 else "1"], check=True)
    report = compare(arena, plan, args.players)
    expected = {2: 56, 3: 168, 4: 280}
    if report["seeds"] != args.seeds or report["games"] != {n: k*args.seeds for n,k in expected.items()}:
        raise ValueError("incomplete tournament")
    report["next_baselines"] = [r["name"] for r in report["rows"][:4]]
    report["roster"] = [str(p) for p in args.players]
    report["round"] = args.round
    temporary = folder / "selection.tmp"
    temporary.write_text(json.dumps(report, indent=2) + "\n")
    temporary.replace(folder / "selection.json")
    for row in report["rows"]:
        print(row["name"], round(row["points"], 3), "faults", row["faults"], flush=True)


if __name__ == "__main__":
    main()
