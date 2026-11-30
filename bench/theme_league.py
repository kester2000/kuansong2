"""Evolve two survivors per theme on common maps under the supplied 2.0.7 referee."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import fcntl
from itertools import combinations, product
from pathlib import Path
import random
import statistics
import subprocess
import tempfile
import time

from bench.adaptive_round import read, write
from bench.selection import binary_hash
from bench.zero_sum import zero_sum_scores
from relay.session import run


PLAYERS = Path("build/linux-players/long_night").resolve()
REFEREE = Path("build/nov28-zip-referee/runner/kuansong_cli").resolve()
RENDERER = Path("bench/public_sheet_renderer.py").resolve()
THEMES = ("initiative", "bearing", "finish")
BASE = "kuansong_v72.1"
LIVE = "kuansong_2026_11_27_v72"
WEIGHTS = {2: .8, 3: .1, 4: .1}
PROFILE = Path("players/long_night/archipelago_profile.cpp")
LIBRARY = PLAYERS.parent / "libarchipelago_seat.a"


def name(theme, genes):
    return f"{theme}-" + "-".join(map(str, genes))


def build(folder, theme, genes):
    path = folder / name(theme, genes)
    if not path.exists():
        flags = [f"-DISLAND_{key.upper()}={value}" for key, value in zip(THEMES, genes)]
        pending = path.with_suffix(".building")
        subprocess.run(["c++", *flags, PROFILE, LIBRARY, "-o", pending], check=True)
        pending.replace(path)
    return path


def population(number, previous, history):
    rng = random.Random(29000 + number)
    result = {}
    for axis, theme in enumerate(THEMES):
        def pure(value):
            return tuple(value if i == axis else 0 for i in range(3))
        if previous is None:
            result[theme] = [pure(v) for v in (1, 2, 3)]
            continue
        parents = [tuple(g) for g in previous[theme]]
        donor = previous[THEMES[(axis + 1) % 3]][number % 2]
        pool = list(product(range(5), repeat=3))
        rng.shuffle(pool)
        pool = [g for g in pool if g[axis] >= 1 and g[axis] >= max(g)
                and g not in parents and all(g not in row for row in result.values())
                and all(g not in map(tuple, row) for row in previous.values())]
        def priority(g):
            distance = min(sum(abs(a-b) for a,b in zip(g,p)) for p in parents)
            migrant_axis = (axis + 1) % 3
            transplant = abs(g[migrant_axis] - donor[migrant_axis]) if number % 3 == 0 else 0
            return history[theme].count(g), transplant, abs(distance - 1)
        result[theme] = [*parents, min(pool, key=priority)]
    return result


def schedule(names, seed, maps):
    for board in range(seed, seed + maps):
        for pair in combinations(names, 2):
            yield board, pair
            yield board, pair[::-1]
        # Each strategy plays each host seat once per multiplayer lane per map.
        # Distinct offsets rotate which neighbours it hunts and is hunted by.
        rng = random.Random(board)
        ring = rng.sample(names, len(names))
        for size in (3, 4):
            offsets = [0, *rng.sample(range(1, len(ring)), size-1)]
            for i in range(len(ring)):
                yield board, tuple(ring[(i+j) % len(ring)] for j in offsets)


def league(folder, paths, start, maps, jobs, referee=REFEREE):
    hashes = {key:binary_hash(p) for key,p in paths.items()}
    env = {key:binary_hash(path) for key,path in [
        ("referee_sha256", referee), ("plugin_sha256", referee.parent/"plugins/long_night/libgame.so"),
        ("public_sheet_renderer_sha256", RENDERER), ("core_sha256", referee.parent/"libbot_core.so"),
        ("game_runner_sha256", referee.parent/"match_game_runner")]}
    plan = dict(hashes=hashes, order=list(paths), environment=env, first_seed=start, maps=maps)
    manifest = folder/"manifest.json"
    if manifest.exists() and read(manifest) != plan:
        raise ValueError(f"changed league inputs at {folder}")
    write(manifest, plan)
    def play(task):
        board, order = task
        dest = folder/str(board)/("_".join(str(plan["order"].index(n)) for n in order)+".json")
        if dest.exists():
            row = read(dest)
            if row["order"] != list(order) or row["seed"] != board:
                raise ValueError(f"invalid saved game {dest}")
            return row
        for attempt in range(3):
            with tempfile.TemporaryDirectory() as scratch:
                game = run(referee, [paths[n] for n in order], board, Path(scratch)/"game",
                           360, RENDERER, record_trace=False)
            if game["status"] == "settled" and not game["faults"]:
                break
            write(dest.with_suffix(f".attempt{attempt+1}.json"), game)
        else:
            raise RuntimeError(f"unsettled game {dest}")
        if (game["opening_pool_size"] != 16 or any(game[k]!=v for k,v in env.items())
            or any(game["strategies"][str(i)]["sha256"]!=hashes[n] for i,n in enumerate(order,1))):
            raise ValueError(f"changed environment, strategy or missing public pool on {dest}")
        row = dict(order=order, seed=board, raw=game["scores"])
        write(dest, row)
        return row
    scores = {n:defaultdict(list) for n in paths}
    with ThreadPoolExecutor(jobs) as pool:
        for game in pool.map(play, schedule(list(paths), start, maps)):
            order = game["order"]
            points = zero_sum_scores(game["raw"])
            for i,n in enumerate(order,1):
                scores[n][len(order)].append(points[str(i)])
    means = {n:{str(s):statistics.mean(row[s]) for s in WEIGHTS} for n,row in scores.items()}
    totals = {n:sum(means[n][str(s)]*w for s,w in WEIGHTS.items()) for n in scores}
    return means, totals


def main(args):
    root = args.output.resolve()
    bins = root/"players"
    bins.mkdir(parents=True, exist_ok=True)
    lock = (root/"worker.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    config = dict(until=args.until, maps=args.maps, library=binary_hash(LIBRARY),
                  profile=binary_hash(PROFILE), themes=THEMES, weights=WEIGHTS)
    import json
    if (root/"plan.json").exists() and read(root/"plan.json") != json.loads(json.dumps(config)):
        raise ValueError("plan or shared strategy code changed")
    write(root/"plan.json", config)
    previous = None
    history = defaultdict(list)
    number = 1
    deadline = datetime.fromisoformat(args.until)
    if deadline.tzinfo is None:
        raise ValueError("deadline requires UTC offset")
    while True:
        folder = root/f"g{number:03d}"
        if previous and time.time() >= deadline.timestamp() and not folder.exists():
            break
        entrants = population(number, previous, history)
        paths = {key:PLAYERS/key for key in (BASE, LIVE)}
        for theme, group in entrants.items():
            for g in group:
                path = build(bins, theme, g)
                paths[path.name] = path
        means, totals = league(folder, paths, 193000000+number*1000, args.maps, args.jobs)
        previous = {t:sorted(gs,key=lambda g:-totals[name(t,g)])[:2] for t,gs in entrants.items()}
        result = dict(generation=number, entrants=entrants, two_per_theme=previous,
                      lane_means=means, weighted_means=totals,
                      ranking=sorted(totals, key=lambda n:-totals[n]))
        write(folder/"report.json", result)
        write(root/"latest.json", result)
        print(number, result["ranking"][:3], previous, flush=True)
        for t,gs in entrants.items():
            history[t].extend(gs)
        number += 1
    write(root/"final.json", result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--until", required=True)
    parser.add_argument("--maps", type=int, default=6, choices=range(1, 1000))
    parser.add_argument("--jobs", type=int, default=8)
    main(parser.parse_args())
