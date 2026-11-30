"""Run a common selection for all four islands, followed by full eight-seat tables."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import fcntl
from pathlib import Path
import statistics
import tempfile
import time

from bench.adaptive_round import read, write
from bench.selection import binary_hash
from bench.theme_finals import PAIRS
from bench.theme_league import PLAYERS, RENDERER, league, name
from bench.zero_sum import zero_sum_scores
from relay.session import run


FIELD_PAIRS = {
    "handover": [("handover-5-0-0-0", "handover-contact-60"), ("handover-5-0-0-0", "handover-contact-78")],
    "bearing": [("bearing-0-2-0", "bearing-walltrace-2"), ("bearing-0-4-0", "bearing-walltrace-4"),
                ("bearing-walltrace-2", "bearing-public-catalog")],
    "finish": [("finish-0-0-2", "finish-trail")],
}
# This branch was first developed from a newly reviewed game after the second
# joint selection had frozen. Its parent already occupies a fixed historical seat.
TERMINAL_PAIRS = {"handover": [("kuansong_v72.1", "handover-scorebound")]}

def roster(root, handover):
    native = read(root / f"g{handover['source_generation']:03}" / "report.json")
    wall = read(root / "handover-island" / f"g{handover['generation']:03}" / "entrants.json")
    families = {theme: [name(theme, genome) for genome in group]
                for theme, group in native["entrants"].items()}
    families["handover"] = [name("handover", genome) for genome in wall["members"]]
    return families


def eight_seats(folder, survivors, paths, referee, seed, maps, jobs):
    anchors = [n for pair in PAIRS.values() for n in pair]
    lineups = {"finalists": [n for group in survivors.values() for n in group]}
    lineups.update({theme: anchors + group for theme, group in survivors.items()})
    plugin = binary_hash(referee.parent / "plugins/long_night/libgame.so")
    hashes = {n: binary_hash(path) for n, path in paths.items()}
    rules = dict(referee=binary_hash(referee), plugin=plugin, renderer=binary_hash(RENDERER),
                 hashes=hashes, lineups=lineups, seed=seed, maps=maps)
    manifest = folder / "manifest.json"
    if manifest.exists() and read(manifest) != rules:
        raise ValueError(f"eight-seat inputs changed at {folder}")
    write(manifest, rules)

    def play(task):
        group, board, seat = task
        names = lineups[group]
        order = names[seat:] + names[:seat]
        path = folder / group / f"{board}-{seat}.json"
        if path.exists():
            row = read(path)
            if row["order"] != order or row["seed"] != board:
                raise ValueError(f"eight-seat record disagrees at {path}")
            return group, row
        for attempt in range(3):
            with tempfile.TemporaryDirectory() as scratch:
                game = run(referee, [paths[n] for n in order], board, Path(scratch)/"game",
                           600, RENDERER, record_trace=False)
            if game["status"] == "settled" and not game["faults"]:
                break
            write(path.with_suffix(f".attempt{attempt+1}.json"), game)
        else:
            raise RuntimeError(f"unsettled eight-seat game at {path}")
        if (game["opening_pool_size"] != 16 or game["plugin_sha256"] != plugin
                or game["referee_sha256"] != rules["referee"]
                or game["public_sheet_renderer_sha256"] != rules["renderer"]
                or any(game["strategies"][str(i)]["sha256"] != hashes[n]
                       for i, n in enumerate(order, 1))):
            raise ValueError(f"eight-seat inputs disagree at {path}")
        row = dict(order=order, seed=board, raw=game["scores"])
        write(path, row)
        return group, row

    schedule = ((group, board, seat) for board in range(seed, seed+maps)
                for group in lineups for seat in range(8))
    scores = {group: defaultdict(list) for group in lineups}
    with ThreadPoolExecutor(jobs) as pool:
        for group, row in pool.map(play, schedule):
            points = zero_sum_scores(row["raw"])
            for i, n in enumerate(row["order"], 1):
                scores[group][n].append(points[str(i)])
    report = {group: {n: statistics.mean(values) for n, values in table.items()}
              for group, table in scores.items()}
    write(folder/"report.json", report)


def main(root, referee, jobs, terminal_jobs, checkpoints):
    stage = root / "all-islands"
    stage.mkdir(parents=True, exist_ok=True)
    with (stage/"worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for index, checkpoint in enumerate([*checkpoints, None], 1):
            source = root / "handover-island"
            folder = stage / f"g{index:03}"
            frozen = folder / "selection.json"
            if frozen.is_file():
                entry = read(frozen)
            else:
                if checkpoint:
                    cutoff = datetime.fromisoformat(checkpoint)
                    if cutoff.tzinfo is None:
                        raise ValueError("checkpoint requires UTC offset")
                    while time.time() < cutoff.timestamp():
                        time.sleep(max(0, min(30, cutoff.timestamp()-time.time())))
                    eligible = sorted(p for p in source.glob("g*/report.json")
                                      if p.stat().st_mtime <= cutoff.timestamp())
                    if not eligible:
                        raise ValueError(f"no finished four-island field by {checkpoint}")
                    report = read(eligible[-1])
                else:
                    while not (source/"final.json").exists():
                        time.sleep(20)
                    report = read(source/"final.json")
                families = roster(root, report)
                if index > 1:
                    for theme, pairs in FIELD_PAIRS.items():
                        for pair in pairs:
                            for candidate in pair:
                                if candidate not in families[theme]:
                                    families[theme].append(candidate)
                if checkpoint is None:
                    anchors = {n for pair in PAIRS.values() for n in pair}
                    for theme, pairs in TERMINAL_PAIRS.items():
                        for pair in pairs:
                            families[theme].extend(n for n in pair if n not in anchors and n not in families[theme])
                entry = dict(source_generation=report["source_generation"],
                             handover_generation=report["generation"],
                             checkpoint=checkpoint, families=families)
                write(frozen, entry)
            if entry["checkpoint"] != checkpoint:
                raise ValueError("selection checkpoint changed")
            families = entry["families"]
            paths = {n: PLAYERS/n for pair in PAIRS.values() for n in pair}
            for group in families.values():
                for n in group:
                    path = root/"players"/n
                    paths[n] = path if path.is_file() else (PLAYERS/n).resolve(strict=True)
            maps = 4 if checkpoint else 8
            start = 205000000 + index*1000
            workers = jobs if checkpoint else terminal_jobs
            means, weighted = league(folder, paths, start, maps, workers, referee)
            survivors = {t: sorted(group, key=lambda n: -weighted[n])[:2]
                         for t, group in families.items()}
            result = dict(generation=index, families=families, survivors=survivors,
                          source_generation=entry["source_generation"],
                          handover_generation=entry["handover_generation"], lane_means=means,
                          weighted_means=weighted, ranking=sorted(paths, key=lambda n: -weighted[n]))
            write(folder/"report.json", result)
            write(stage/"latest.json", result)
            eight_seats(folder/"eight-seats", survivors, paths, referee, start+100, maps//2, workers)
            print(index, result["ranking"][:3], survivors, flush=True)
        write(stage/"final.json", result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--referee", required=True, type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--terminal-jobs", type=int, default=10)
    parser.add_argument("--checkpoint", action="append", default=[])
    args = parser.parse_args()
    main(args.root.resolve(), args.referee.resolve(strict=True), args.jobs, args.terminal_jobs, args.checkpoint)
