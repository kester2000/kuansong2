"""Run independently selected duel, trio and four-player strategy pools."""
import argparse
import hashlib
import random
import subprocess
import sys
import time
from pathlib import Path

from bench.adaptive_round import WEIGHTS, balanced_sample, read, write
from bench.strategy_router import build


def prepare(output, candidates, number, units):
    root = output.parent
    history = [Path("results/representative-8-20261124/final.json"),
               *sorted(root.glob("round-*/report.json"))]
    records = read(Path("bench/evolution_history/2026-11-24-all-versions.json"))["players"]
    for parent in sorted(root.glob("round-*")):
        for path in [parent/"manifest.json",*parent.glob("lane-*/manifest.json")]:
            if path.exists():
                records.extend(read(path)["players"])
    archive = {p["name"]:p for p in records}
    lower_half = {}
    for path in history:
        report = read(path)
        scores = {}
        for size in WEIGHTS:
            rows = report["lanes"][size]["rows"] if "lanes" in report else report["rows"]
            ranked = sorted(rows, key=lambda row: (-row["by_size"][size], row["name"]))
            for index, row in enumerate(ranked):
                name = row["name"]
                scores.setdefault(name, {})[size] = row["by_size"][size]
                lower_half.setdefault(name, {})[size] = index >= len(ranked) // 2
    ranked = sorted((name for name, values in scores.items() if values.keys() == WEIGHTS.keys()),
                    key=lambda name: (-sum(scores[name][size] * weight for size, weight in WEIGHTS.items()), name))
    if len(ranked) < 4:
        raise ValueError("latest report must score four strategies at every table size")
    names = ranked[:4]
    rng = random.Random(2026112400 + number)
    weaker = sorted(name for name, results in lower_half.items()
                    if name in archive and name not in names and sum(results.values()) * 2 >= len(results))
    names += rng.sample(weaker, 2)
    players = [archive[name] for name in names]
    players += [dict(name=p.name, path=p.as_posix(), sha256=hashlib.sha256(p.read_bytes()).hexdigest())
                for p in candidates]
    if len({p["sha256"] for p in players}) != 8:
        raise ValueError("expected eight distinct strategy binaries")
    for size, limit, factor, games in ((2,6,8,384),(3,4,1,32),(4,3,1,24)):
        seating = players.copy()
        rng.shuffle(seating)
        seed = 11300000+10000*number+1000*size
        write(output/f"lane-{size}"/"manifest.json",dict(players=seating,table_sizes=[size],
              seeds=list(range(seed,seed+units*factor)),batches_per_seed={str(size):limit},
              games={str(size):units*games}))


def run(output):
    write(output/"started.json", {"epoch": time.time()})
    practice_seconds = 55 * 60
    budgets = {2: practice_seconds * 8 // 10, 3: practice_seconds // 10,
               4: practice_seconds // 10}
    reports = {}
    winners = []
    for size, budget in budgets.items():
        lane = output / f"lane-{size}"
        started = time.monotonic()
        process = subprocess.run([
            "timeout", "-k", "5s", str(budget), sys.executable, "-u", "-m",
            "bench.historical_league", "--manifest", str(lane / "manifest.json"),
            "--output", str(lane), "--jobs", "12", "--shards", "3",
        ])
        elapsed = time.monotonic() - started
        if process.returncode not in (0, 124, 137):
            raise RuntimeError(f"{size}-player lane failed with exit code {process.returncode}")
        if elapsed < budget:
            raise RuntimeError(f"{size}-player schedule exhausted before its practice budget")
        manifest = read(lane/"manifest.json")
        rows, games = balanced_sample(lane, manifest)
        if not rows:
            raise RuntimeError(f"{size}-player lane finished without a balanced sample")
        key = str(size)
        rows.sort(key=lambda row:(-row["by_size"][key],row["name"]))
        winner = next(p for p in manifest["players"] if p["name"] == rows[0]["name"])
        winners.append(Path(winner["path"]))
        reports[key] = dict(rows=rows, games=games[key], winner=winner,
                            budget_seconds=budget, elapsed_seconds=elapsed)
    name = f"kuansong_{output.parent.name.removeprefix('adaptive-')}_lanes_{output.name}"
    executable = output/name
    build(executable,winners)
    write(output/"report.json",dict(metric="lgtbot_zero_sum",complete=True,lanes=reports,
          winner=dict(name=name,path=executable.as_posix(),sha256=hashlib.sha256(executable.read_bytes()).hexdigest())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--number",type=int,required=True)
    parser.add_argument("--units",type=int,default=1024)
    parser.add_argument("--candidates",type=Path,nargs=2)
    parser.add_argument("--run",action="store_true")
    args = parser.parse_args()
    if args.run:
        run(args.output)
    else:
        prepare(args.output,args.candidates,args.number,args.units)
