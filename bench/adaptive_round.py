"""Prepare and finalize one eight-strategy timed evolution round."""
import argparse
import hashlib
import json
import random
import sqlite3
import struct
import subprocess
import sys
import time
from pathlib import Path


WEIGHTS = {"2": .8, "3": .1, "4": .1}


def score(row):
    return sum(row["by_size"][size] * weight for size, weight in WEIGHTS.items())


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def prepare(previous, historical, candidates, output, number, units):
    ranked = sorted(read(previous)["rows"], key=lambda row: (-score(row), row["name"]))
    names = [row["name"] for row in ranked[:4]]
    rng = random.Random(2026112400 + number)
    archive = {row["name"]: row for row in read(historical)["players"]}
    prior_manifest = previous.with_name("manifest.json")
    if prior_manifest.exists():
        archive.update({row["name"]: row for row in read(prior_manifest)["players"]})
    for manifest in sorted(output.parent.glob("round-*/manifest.json")):
        if (manifest.parent / "report.json").exists():
            archive.update({row["name"]: row for row in read(manifest)["players"]})
    history = {}
    reports = [Path("results/representative-8-20261124/final.json")]
    reports.extend(p.parent / "report.json" for p in sorted(output.parent.glob("round-*/manifest.json")))
    if previous not in reports:
        reports.append(previous)
    for path in reports:
        if path.exists():
            rows = sorted(read(path)["rows"], key=lambda row: (-score(row), row["name"]))
            for position, row in enumerate(rows):
                history[row["name"]] = position >= (len(rows)+1)//2
    lower_half = sorted(name for name in archive.keys() - set(names) if history.get(name))
    if len(lower_half) < 2:
        raise ValueError("need at least two eligible historical lower-half strategies")
    names += rng.sample(lower_half, 2)
    entrants = [archive[name] for name in names]
    entrants += [dict(name=p.name, path=p.as_posix(), sha256=hashlib.sha256(p.read_bytes()).hexdigest())
                 for p in candidates]
    if len({p["sha256"] for p in entrants}) != 8:
        raise ValueError("expected eight different strategy binaries")
    rng.shuffle(entrants)
    seed = 11300000 + number * 10000
    write(output / "manifest.json", dict(players=entrants, seeds=list(range(seed, seed + 8*units)),
          batches_per_seed={"2": 6, "3": 4, "4": 3},
          seed_counts={"2": 8*units, "3": units, "4": units},
          games={"2": 384*units, "3": 32*units, "4": 24*units}))


def finalize(output):
    report = read(output / "final.json")
    manifest = read(output / "manifest.json")
    if not report["complete"] or report["games"] != manifest["games"]:
        raise ValueError("round is incomplete")
    for row in report["rows"]:
        if row["appearances"] != {n: int(n)*g//8 for n, g in report["games"].items()}:
            raise ValueError("unbalanced appearances")
        row["mean"] = score(row)
    report["rows"].sort(key=lambda row: (-row["mean"], row["name"]))
    report["weights"] = WEIGHTS
    report["winner"] = next(p for p in manifest["players"] if p["name"] == report["rows"][0]["name"])
    write(output / "report.json", report)


def balanced_sample(output, manifest, units=None):
    from bench.historical_league import seat_batches
    from bench.zero_sum import zero_sum_scores

    sizes = [str(n) for n in manifest.get("table_sizes",(2,3,4))]
    per_size = {"2":48,"3":4,"4":3}
    available = {n: [] for n in sizes}
    for shard in sorted(output.glob("shard-*/league.sqlite3")):
        with sqlite3.connect(shard) as db:
            for n, seed, idx, raw in db.execute("SELECT n,seed,base,raw FROM batches"):
                available[str(n)].append((seed, idx, raw))
    capacity = min(len(available[n]) // per_size[n] for n in sizes)
    units = capacity if units is None else min(units,capacity)
    if units == 0:
        return [], {}
    rows = [dict(name=p["name"],by_size={},appearances={}) for p in manifest["players"]]
    counts = {}
    seed_indices = {seed: index for index, seed in enumerate(manifest["seeds"])}
    for key in sizes:
        per_unit = per_size[key]
        n = int(key)
        bases = seat_batches(8,n)
        limit = manifest["batches_per_seed"][key]
        sums = [0]*8
        for seed,idx,raw in sorted(available[key])[:units*per_unit]:
            offset = seed_indices[seed]*limit
            base = (0,*bases[(idx+offset)%len(bases)])
            for shift, game in enumerate(struct.iter_unpack(f"<{n}i",raw)):
                for pos,points in zero_sum_scores(dict(enumerate(game))).items():
                    sums[(base[pos]+shift)%8] += points
        counts[key] = 8*units*per_unit
        for i,row in enumerate(rows):
            appearances = n*units*per_unit
            row["by_size"][key] = sums[i]/appearances
            row["appearances"][key] = appearances
    return rows,counts


def finalize_partial(output, manifest):
    rows,counts = balanced_sample(output,manifest)
    if not rows:
        raise RuntimeError("no complete proportional sample before deadline")
    for row in rows:
        row["mean"] = score(row)
    rows.sort(key=lambda row: (-row["mean"],row["name"]))
    winner = next(p for p in manifest["players"] if p["name"] == rows[0]["name"])
    write(output/"report.json", dict(metric="lgtbot_zero_sum", complete=True, games=counts,
          expected=manifest["games"], weights=WEIGHTS, rows=rows, winner=winner, timed_sample=True))


def run_round(output, jobs, shards):
    manifest = read(output / "manifest.json")
    started_path = output / "started.json"
    if not started_path.exists():
        write(started_path, {"epoch": time.time()})
    started = read(started_path)["epoch"]
    if not (output / "final.json").exists():
        remaining = started + 58 * 60 - time.time()
        if remaining > 0:
            process = subprocess.run(["timeout", "-k", "5s", str(remaining),sys.executable,"-u","-m",
                "bench.historical_league","--manifest",str(output/"manifest.json"),"--output",str(output),
                "--jobs",str(jobs),"--shards",str(shards)])
            if process.returncode not in (0,124,137):
                process.check_returncode()
    while time.time() < started + 50 * 60:
        time.sleep(min(30, started + 50 * 60 - time.time()))
    if (output/"final.json").exists():
        finalize(output)
    else:
        finalize_partial(output,manifest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--historical", type=Path, default=Path("bench/evolution_history/2026-11-24-all-versions.json"))
    parser.add_argument("--number", type=int)
    parser.add_argument("--units", type=int, default=10)
    parser.add_argument("--candidates", type=Path, nargs=2)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--jobs", type=int, default=28)
    parser.add_argument("--shards", type=int, default=4)
    args = parser.parse_args()
    if args.previous:
        prepare(args.previous,args.historical,args.candidates,args.output,args.number,args.units)
    elif args.run:
        run_round(args.output, args.jobs, args.shards)
    else:
        finalize(args.output)
