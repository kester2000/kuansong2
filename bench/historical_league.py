"""Exhaustive ordered-seat league with 50 shared seeds and resumable, balanced batches."""
import argparse
import fcntl
import hashlib
import itertools
import json
import math
import random
import shutil
import sqlite3
import struct
import tempfile
import time
import traceback
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bench.selection import ENVIRONMENT_FIELDS, binary_hash
from bench.zero_sum import zero_sum_scores
from relay.session import run


def seat_batches(count, size):
    # Subtract the first seat modulo N. Each ordered table has exactly one
    # normalized tuple and one shift, including orders with reversed opponents.
    bases = list(itertools.permutations(range(1, count), size - 1))
    random.Random(20261124 + size).shuffle(bases)
    return bases


def atomic_json(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def planned_games(manifest, seeds):
    count = len(manifest["players"])
    limits = manifest.get("batches_per_seed")
    return {n: sum(seed in eligible_seeds(manifest,n) for seed in seeds)
            * (count * limits[str(n)] if limits else math.perm(count,n))
            for n in manifest.get("table_sizes",(2,3,4))}


def eligible_seeds(manifest, size):
    return manifest["seeds"][:manifest.get("seed_counts", {}).get(str(size), len(manifest["seeds"]))]


def league(manifest, output, jobs, shard=0, shards=1):
    entries, seeds = manifest["players"], manifest["seeds"]
    count = len(entries)
    if not seeds or len(set(seeds)) != len(seeds) or len({e["sha256"] for e in entries}) != count:
        raise ValueError("require unique entrants and distinct seeds")
    output.mkdir(parents=True, exist_ok=True)
    lock = (output/"league.lock").open("a+b")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    db = sqlite3.connect(output/"league.sqlite3")
    db.executescript("""
      CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS seating(n INTEGER,seed INTEGER,mapping TEXT,PRIMARY KEY(n,seed));
      CREATE TABLE IF NOT EXISTS batches(n INTEGER,seed INTEGER,base INTEGER,raw BLOB,
                                        PRIMARY KEY(n,seed,base)) WITHOUT ROWID;
      CREATE TABLE IF NOT EXISTS totals(n INTEGER,player INTEGER,points INTEGER,games INTEGER,
                                       PRIMARY KEY(n,player));
      CREATE TABLE IF NOT EXISTS pending(n INTEGER,seed INTEGER,base INTEGER,error TEXT,
                                        PRIMARY KEY(n,seed,base));
    """)
    def pin(key, value):
        encoded = json.dumps(value, sort_keys=True)
        db.execute("INSERT OR IGNORE INTO meta VALUES(?,?)", (key, encoded))
        if db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()[0] != encoded:
            raise ValueError(f"changed league input: {key}")
    with db:
        pin("manifest", manifest)
        pin("shard", [shard, shards])
    seeds = seeds[shard::shards]
    names = [p["name"] for p in entries]
    sizes = tuple(manifest.get("table_sizes",(2,3,4)))
    expected = planned_games(manifest,seeds)
    bases = {n: seat_batches(count,n) for n in sizes}
    limits = {n: manifest.get("batches_per_seed", {}).get(str(n),len(bases[n])) for n in sizes}
    eligible = {n: set(eligible_seeds(manifest,n)) for n in sizes}
    if any(not 1 <= limits[n] <= len(bases[n]) for n in sizes):
        raise ValueError("batch limit would repeat an ordered table on a seed")
    referee = Path("build/linux/kuansong_cli").resolve(strict=True)
    renderer = Path("bench/public_sheet_renderer.py").resolve(strict=True)
    files = [referee, referee.parent/"plugins/long_night/libgame.so", renderer,
             referee.parent/"libbot_core.so", referee.parent/"match_game_runner"]
    hashes = {k: binary_hash(p) for k,p in zip(ENVIRONMENT_FIELDS,files)}
    with db:
        pin("referee", hashes)
    def publish():
        rows = [dict(name=name, by_size={}, appearances={}) for name in names]
        games = dict.fromkeys(sizes,0)
        for n,i,points,played in db.execute("SELECT n,player,points,games FROM totals"):
            rows[i]["by_size"][n] = points/played
            rows[i]["appearances"][n] = played
            games[n] += played
        games = {n: total//n for n,total in games.items()}
        for row in rows:
            row["mean"] = sum(row["by_size"].values())/len(sizes) if len(row["by_size"])==len(sizes) else None
        rows.sort(key=lambda r: (r["mean"] is None,-(r["mean"] or 0),r["name"]))
        report = dict(metric="lgtbot_zero_sum",games=games,expected=expected,
                      complete=games==expected,rows=rows,
                      pending=db.execute("SELECT COUNT(*) FROM pending").fetchone()[0])
        atomic_json(output/"progress.json",report)
        if games == expected:
            atomic_json(output/"final.json",report)
        return report

    with tempfile.TemporaryDirectory(prefix="historical-league-") as tmp, ThreadPoolExecutor(jobs) as pool:
        scratch = Path(tmp)
        binaries = []
        for entry in entries:
            source = Path(entry["path"])
            target = scratch/entry["name"]
            shutil.copy2(source,target)
            target.chmod(0o555)
            if binary_hash(target) != entry["sha256"]:
                raise ValueError(f"unexpected binary: {source}")
            binaries.append(target)
        def play(order, seed):
            with tempfile.TemporaryDirectory(dir=scratch) as folder:
                r = run(referee,[binaries[i] for i in order],seed,Path(folder)/"game",360,renderer,
                        record_trace=False)
                if r["status"] != "settled" or r["faults"]:
                    raise RuntimeError(str((order,seed,r.get("error"),r["faults"])))
                if any(r[key] != value for key,value in hashes.items()):
                    raise ValueError("unexpected referee digest")
                for host,i in enumerate(order,1):
                    if r["strategies"][str(host)]["sha256"] != entries[i]["sha256"]:
                        raise ValueError("unexpected seat binary")
                return r
        def batch(n,seed,idx):
            mapping = db.execute("SELECT mapping FROM seating WHERE n=? AND seed=?",(n,seed)).fetchone()
            if mapping is None:
                trial = play(list(range(n)),seed)
                positions = trial["seat_positions"]
                if len(positions) < n-1:
                    reference = Path("build/linux-players/long_night/greedy_walk").resolve(strict=True)
                    with tempfile.TemporaryDirectory(dir=scratch) as folder:
                        calibration = run(referee,[reference]*n,seed,Path(folder)/"game",360,
                                          renderer,record_trace=False)
                    positions = calibration["seat_positions"]
                if len(positions) == n-1:
                    unmentioned, = {str(i+1) for i in range(n)} - positions.keys()
                    position, = set(range(n)) - set(positions.values())
                    positions[unmentioned] = position
                if len(positions) != n:
                    raise RuntimeError(f"could not calibrate every seat for seed {seed}")
                mapping = tuple(positions[str(i+1)] for i in range(n))
                if sorted(mapping) != list(range(n)):
                    raise ValueError("invalid opening seat assignment")
                with db:
                    db.execute("INSERT INTO seating VALUES(?,?,?)",(n,seed,json.dumps(mapping)))
            else:
                mapping = tuple(json.loads(mapping[0]))
            seed_offset = manifest["seeds"].index(seed)*limits[n] if "batches_per_seed" in manifest else 0
            base = (0, *bases[n][(idx+seed_offset)%len(bases[n])])
            def single(shift):
                desired = [(i+shift)%count for i in base]
                order = [desired[pos] for pos in mapping]
                r = play(order,seed)
                # An early settlement may omit a player's later introduction.
                # The calibration fixes the seat assignment for this seed.
                if any(mapping[int(host)-1] != pos for host,pos in r["seat_positions"].items()):
                    raise ValueError("actual seating differs from seed calibration")
                raw = [0]*n
                for host,pos in enumerate(mapping,1):
                    raw[pos] = r["scores"][str(host)]
                return desired,raw
            totals = [0]*count
            packed = bytearray()
            for desired,raw in pool.map(single,range(count)):
                points = zero_sum_scores(dict(enumerate(raw)))
                packed.extend(struct.pack(f"<{n}i",*raw))
                for pos,i in enumerate(desired):
                    totals[i] += points[pos]
            with db:
                db.execute("INSERT INTO batches VALUES(?,?,?,?)",(n,seed,idx,packed))
                db.executemany("""INSERT INTO totals VALUES(?,?,?,?)
                      ON CONFLICT(n,player) DO UPDATE SET points=points+excluded.points,games=games+excluded.games""",
                      [(n,i,p,n) for i,p in enumerate(totals)])
                db.execute("DELETE FROM pending WHERE n=? AND seed=? AND base=?",(n,seed,idx))
        while True:
            for idx in range(max(limits.values())):
                for seed in seeds:
                    for n in sizes:
                        if idx>=limits[n] or seed not in eligible[n] or db.execute(
                            "SELECT 1 FROM batches WHERE n=? AND seed=? AND base=?",(n,seed,idx)).fetchone():
                            continue
                        try:
                            batch(n,seed,idx)
                        except RuntimeError as error:
                            with db:
                                db.execute("INSERT OR REPLACE INTO pending VALUES(?,?,?,?)",
                                           (n,seed,idx,str(error)))
                            print(f"Pending {n}/{seed}/{idx}: {error}",flush=True)
                        report = publish()
                        if idx==0 and seed==seeds[0]:
                            print(report["games"],flush=True)
            if publish()["complete"]:
                break
            time.sleep(60)


def aggregate(manifest, output, directories):
    sizes = tuple(manifest.get("table_sizes",(2,3,4)))
    names = [p["name"] for p in manifest["players"]]
    totals = {name: Counter() for name in names}
    samples = {name: Counter() for name in names}
    games = Counter()
    pending = 0
    for path in directories:
        progress = path/"progress.json"
        if not progress.exists():
            continue
        part = json.loads(progress.read_text(encoding="utf-8"))
        for size,number in part["games"].items():
            games[int(size)] += number
        pending += part["pending"]
        for row in part["rows"]:
            for size, appearances in row["appearances"].items():
                n = int(size)
                samples[row["name"]][n] += appearances
                totals[row["name"]][n] += round(row["by_size"][size]*appearances)
    planned = planned_games(manifest,manifest["seeds"])
    rows = []
    for name in names:
        ns = samples[name]
        by_size = {n: totals[name][n]/ns[n] for n in sizes if ns[n]}
        rows.append(dict(name=name,by_size=by_size,appearances=dict(ns),
                         mean=sum(by_size.values())/len(sizes) if len(by_size)==len(sizes) else None))
    rows.sort(key=lambda r: (r["mean"] is None,-(r["mean"] or 0),r["name"]))
    complete = games == planned and pending == 0
    report = dict(metric="lgtbot_zero_sum", games={n:games[n] for n in sizes}, expected=planned,
                  complete=complete,rows=rows,pending=pending)
    if complete and any(samples[name][n] != planned[n]*n//len(names) for name in names for n in sizes):
        raise ValueError("unbalanced final appearances")
    atomic_json(output/"progress.json",report)
    if complete:
        atomic_json(output/"final.json",report)
    return complete


def sharded_league(manifest, output, jobs, shards):
    if not 1 <= shards <= min(jobs,len(manifest["seeds"])):
        raise ValueError("invalid shard count")
    output.mkdir(parents=True, exist_ok=True)
    guard = (output/"coordinator.lock").open("a+b")
    fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
    directories = [output/f"shard-{i:02}" for i in range(shards)]
    with ThreadPoolExecutor(shards) as workers:
        running = [workers.submit(league,manifest,path,jobs//shards+(i<jobs%shards),i,shards)
                   for i,path in enumerate(directories)]
        while True:
            aggregate(manifest,output,directories)
            for f in running:
                if f.done():
                    try:
                        f.result()
                    except Exception:
                        traceback.print_exc()
                        raise
            if all(f.done() for f in running):
                if not aggregate(manifest,output,directories):
                    raise RuntimeError("workers finished without a complete final report")
                return
            time.sleep(30)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--jobs",type=int,default=15)
    parser.add_argument("--shards",type=int,default=1)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    if args.shards == 1:
        league(manifest,args.output,args.jobs)
    else:
        sharded_league(manifest,args.output,args.jobs,args.shards)
