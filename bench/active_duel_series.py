"""Run a resumable, common-map double round robin of the active duel strategies."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from contextlib import closing
import fcntl
from itertools import combinations, permutations
import json
from pathlib import Path
import random
import shutil
import sqlite3
import tempfile
import time

from bench.adaptive_round import read, write
from relay.session import fingerprint, run
from runtime.strategy_names import ACTIVE, BY_NAME


ROOT = Path(__file__).resolve().parents[1]
JUDGE = ROOT / "build/nov29-rebuild-check/runner"
PLAYERS = ROOT / "build/linux-players/long_night"
RENDERER = ROOT / "bench/public_sheet_renderer.py"


def game(task, work, hashes, environment):
    seed, a, b = task
    with tempfile.TemporaryDirectory(dir=work) as scratch:
        result = run(work/"runner/kuansong_cli", [work/a, work/b], seed,
                     Path(scratch)/"match", 240, work/RENDERER.name, record_trace=False)
    if result["status"] != "settled" or result["faults"]:
        raise RuntimeError(f"{task}: {result.get('error')} {result['faults']}")
    if (result["opening_pool_size"] != 16 or set(result["scores"]) != {"1","2"}
            or set(result["seat_positions"].values()) != {0,1}
            or any(result[k] != v for k,v in environment.items())
            or any(result["strategies"][str(i)] != {"name":n,"sha256":hashes[n]}
                   for i,n in enumerate((a,b), 1))):
        raise ValueError(f"match input or settlement mismatch: {task}")
    return (*task, result["scores"]["1"], result["scores"]["2"],
            result["seat_positions"]["1"], result["profile"]["wall"])


def schedule(names, seeds):
    for seed in seeds:
        orders = list(permutations(names, 2))
        random.Random(seed).shuffle(orders)
        for a,b in orders:
            yield seed,a,b


def summarize(db, names, seeds, folder):
    expected = set(permutations(names, 2))
    pairs = defaultdict(Counter)
    totals = defaultdict(Counter)
    maps = 0
    elapsed = 0.
    for seed in seeds:
        rows = { (a,b):(x,y,seat,seconds) for a,b,x,y,seat,seconds in db.execute(
            "SELECT a,b,score_a,score_b,seat_a,seconds FROM games WHERE seed=?", (seed,))}
        if not rows.keys() <= expected:
            raise ValueError(f"unknown pair at {seed}")
        if rows.keys() != expected:
            continue
        maps += 1
        for (a,b),(x,y,seat,seconds) in rows.items():
            if rows[b,a][2] != seat or seat not in (0,1):
                raise ValueError(f"incorrect seat swap at {seed}: {a} {b}")
            elapsed += seconds
            winner = a if x>y else b if y>x else "draws"
            pairs[tuple(sorted((a,b)))][winner] += 1
            totals[a]["wins" if x>y else "losses" if x<y else "draws"] += 1
            totals[b]["wins" if y>x else "losses" if y<x else "draws"] += 1
    games = maps * len(expected)
    ranking = []
    for n in sorted(names, key=lambda n:(-totals[n]["wins"], n)):
        c = totals[n]
        if c.total() != 2*maps*(len(names)-1):
            raise ValueError(f"incomplete results for {n}")
        ranking.append(dict(name=n, wins=c["wins"], losses=c["losses"], draws=c["draws"],
                            games=c.total(), win_rate=c["wins"]/c.total() if c else None))
    table = []
    for a,b in combinations(names,2):
        c = pairs[a,b]
        if c.total() != 2*maps:
            raise ValueError(f"incomplete results for {a} {b}")
        table.append(dict(a=a,b=b,a_wins=c[a],b_wins=c[b],draws=c["draws"],games=c.total()))
    result = dict(maps=maps, target_maps=len(seeds), games=games, recorded=db.execute(
        "SELECT COUNT(*) FROM games").fetchone()[0], games_per_pair=maps*2, ranking=ranking,
        pair_results=table, mean_match_seconds=elapsed/games if games else None, updated=time.time())
    write(folder/"report.json",result)
    return result


def series(args, db, work):
    names = sorted(n for e in ACTIVE.values() for n in e["names"] if n.startswith("2-"))
    seeds = range(args.seed,args.seed+args.maps)
    shutil.copytree(JUDGE,work/"runner")
    shutil.copy2(RENDERER,work)
    hashes = {}
    for n in names:
        hashes[n] = fingerprint(Path(shutil.copy2(PLAYERS/n,work)))
        if hashes[n] != BY_NAME[n]["sha256"]:
            raise ValueError(f"registered binary changed: {n}")
    env = {key:fingerprint(work/file) for key,file in {
        "referee_sha256":"runner/kuansong_cli", "plugin_sha256":"runner/plugins/long_night/libgame.so",
        "core_sha256":"runner/libbot_core.so", "game_runner_sha256":"runner/match_game_runner",
        "public_sheet_renderer_sha256":RENDERER.name}.items()}
    if env["plugin_sha256"] != read(JUDGE.parent/"receipt.json")["plugin_sha256"]:
        raise ValueError("plugin does not match the rebuilt judge")
    plan = dict(hashes=hashes,environment=env,first_seed=args.seed,maps=args.maps,
                games_per_pair=2*args.maps,ranking="wins / all games; equal wins share rank")
    manifest=args.output/"manifest.json"
    if manifest.exists() and read(manifest)!=plan:
        raise ValueError("frozen tournament changed")
    write(manifest,plan)
    db.execute("""CREATE TABLE IF NOT EXISTS games (
        seed INTEGER, a TEXT, b TEXT, score_a INTEGER NOT NULL, score_b INTEGER NOT NULL,
        seat_a INTEGER NOT NULL, seconds REAL NOT NULL, PRIMARY KEY (seed,a,b))""")
    db.commit()
    saved = set(db.execute("SELECT seed,a,b FROM games"))
    allowed = set(schedule(names,seeds))
    if not saved <= allowed:
        raise ValueError("journal does not match the frozen schedule")
    tasks = (t for t in schedule(names,seeds) if t not in saved)
    started = tick = time.monotonic()
    count = len(saved)
    attempts = Counter()
    with ProcessPoolExecutor(args.jobs) as pool:
        pending = {}
        def submit(task):
            pending[pool.submit(game,task,work,hashes,env)] = task
        for _ in range(2*args.jobs):
            task = next(tasks,None)
            if task is not None: submit(task)
        while pending:
            ready,_ = wait(pending,return_when=FIRST_COMPLETED)
            for completed in ready:
                task = pending.pop(completed)
                try:
                    row = completed.result()
                except RuntimeError as exc:
                    attempts[task] += 1
                    with (args.output/"retries.log").open("a") as f:
                        print(time.time(),str(exc),file=f)
                    if attempts[task]>=3: raise
                    submit(task)
                    continue
                db.execute("INSERT INTO games VALUES (?,?,?,?,?,?,?)",row)
                count += 1
                if count%10==0: db.commit()
                task = next(tasks,None)
                if task is not None: submit(task)
            if time.monotonic()-tick>45:
                db.commit()
                write(args.output/"progress.json",dict(games=count,goal=len(allowed),jobs=args.jobs,
                      elapsed=time.monotonic()-started,started_with=len(saved),updated=time.time()))
                tick=time.monotonic()
    db.commit()
    result=summarize(db,names,seeds,args.output)
    if result["games"]!=len(allowed) or result["recorded"]!=len(allowed):
        raise ValueError("incomplete tournament")
    write(args.output/"progress.json",dict(games=count,goal=len(allowed),jobs=args.jobs,
          elapsed=time.monotonic()-started,started_with=len(saved),updated=time.time()))
    print(json.dumps(result["ranking"]),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--seed",required=True,type=int)
    p.add_argument("--maps",type=int,required=True)
    p.add_argument("--jobs",type=int,default=12)
    args=p.parse_args()
    if min(args.jobs,args.maps)<1 or not 0<=args.seed<=2**32-args.maps: p.error("invalid run size")
    args.output.mkdir(parents=True,exist_ok=True)
    with (args.output/"worker.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with closing(sqlite3.connect(args.output/"matches.sqlite3")) as db, tempfile.TemporaryDirectory() as work:
            series(args,db,Path(work))
