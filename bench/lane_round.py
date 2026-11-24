"""Run independently selected duel, trio and four-player strategy pools."""
import argparse
import hashlib
import random
import subprocess
import sys
import time
from pathlib import Path

from bench.adaptive_round import balanced_sample, read, write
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
    for size, limit, factor, games in ((2,6,8,384),(3,4,1,32),(4,3,1,24)):
        latest = []
        lower_half = {}
        for path in history:
            report = read(path)
            rows = report["lanes"][str(size)]["rows"] if "lanes" in report else report["rows"]
            latest = sorted(rows,key=lambda row: (-row["by_size"][str(size)],row["name"]))
            lower_half.update({r["name"]: i>=len(latest)//2 for i,r in enumerate(latest)})
        names = [r["name"] for r in latest[:4]]
        rng = random.Random(2026112400+10*number+size)
        names += rng.sample(sorted(n for n,v in lower_half.items() if v and n in archive and n not in names),2)
        players = [archive[name] for name in names]
        players += [dict(name=p.name,path=p.as_posix(),sha256=hashlib.sha256(p.read_bytes()).hexdigest())
                    for p in candidates]
        if len({p["sha256"] for p in players}) != 8:
            raise ValueError(f"duplicate strategies in {size}-player lane")
        rng.shuffle(players)
        seed = 11300000+10000*number+1000*size
        write(output/f"lane-{size}"/"manifest.json",dict(players=players,table_sizes=[size],
              seeds=list(range(seed,seed+units*factor)),batches_per_seed={str(size):limit},
              games={str(size):units*games}))


def run(output, units):
    started = time.time()
    write(output/"started.json",{"epoch":started})
    lanes = [output/f"lane-{n}" for n in (2,3,4)]
    worker_counts = [(20,3),(4,2),(4,2)]
    processes = []
    for lane,(jobs,shards) in zip(lanes,worker_counts):
        processes.append(subprocess.Popen(["timeout","-k","5s","3475",sys.executable,"-u","-m",
            "bench.historical_league","--manifest",str(lane/"manifest.json"),"--output",str(lane),
            "--jobs",str(jobs),"--shards",str(shards)]))
    for process in processes:
        status = process.wait()
        if status not in (0,124,137):
            raise RuntimeError(f"lane failed with exit code {status}")
    sample_units = units
    reports = {}
    for lane,per_unit in zip(lanes,(384,32,24)):
        result = read(lane/"progress.json")
        size = next(iter(result["games"]))
        sample_units = min(sample_units,result["games"][size]//per_unit)
    if not sample_units:
        raise RuntimeError("no all-lane balanced sample")
    winners = []
    for lane in lanes:
        manifest = read(lane/"manifest.json")
        rows,games = balanced_sample(lane,manifest,sample_units)
        size = str(manifest["table_sizes"][0])
        rows.sort(key=lambda row:(-row["by_size"][size],row["name"]))
        winner = next(p for p in manifest["players"] if p["name"] == rows[0]["name"])
        winners.append(Path(winner["path"]))
        reports[size] = dict(rows=rows,games=games[size],winner=winner)
    name = f"kuansong_{output.parent.name.removeprefix('adaptive-')}_lanes_{output.name}"
    executable = output/name
    build(executable,winners)
    while time.time() < started+3000:
        time.sleep(min(15,started+3000-time.time()))
    write(output/"report.json",dict(metric="lgtbot_zero_sum",complete=True,lanes=reports,
          winner=dict(name=name,path=executable.as_posix(),sha256=hashlib.sha256(executable.read_bytes()).hexdigest())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--number",type=int,required=True)
    parser.add_argument("--units",type=int,default=12)
    parser.add_argument("--candidates",type=Path,nargs=2)
    parser.add_argument("--run",action="store_true")
    args = parser.parse_args()
    if args.run:
        run(args.output,args.units)
    else:
        prepare(args.output,args.candidates,args.number,args.units)
