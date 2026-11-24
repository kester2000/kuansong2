"""Summarize finished rotations by average LGTBot zero-sum score."""
import argparse
import json
from collections import defaultdict
from pathlib import Path
from bench.zero_sum import zero_sum_scores


def summarize(lineup):
    blocks = defaultdict(dict)
    hashes = {}
    for result_file in lineup.glob("*/result.json"):
        result = json.loads(result_file.read_text(encoding="utf-8"))
        for strategy in result["strategies"].values():
            old = hashes.setdefault(strategy["name"], strategy["sha256"])
            if old != strategy["sha256"]:
                raise ValueError(f"strategy changed within lineup: {result_file}")
        seed, offset = result_file.parent.name.split("-")
        if int(seed) != result["seed"]:
            raise ValueError(f"seed mismatch: {result_file}")
        blocks[int(seed)][int(offset)] = result
    games = bad = incomplete = 0
    stats = defaultdict(lambda: [0, 0, 0, 0])
    for block in blocks.values():
        size = len(next(iter(block.values()))["strategies"])
        if block.keys() != set(range(size)):
            incomplete += 1
            continue
        games += size
        if any(r["status"] != "settled" for r in block.values()):
            bad += 1
            continue
        for r in block.values():
            points = zero_sum_scores(r["scores"], r["options"].get("multiple", 1))
            for seat, strategy in r["strategies"].items():
                name, rank = strategy["name"], r["rank"][seat]
                row = stats[name]
                row[0] += 1
                row[1] += points[seat]
                row[2] += rank == 1
                row[3] += seat in r["faults"]
    return dict(games=games, abnormal_blocks=bad, incomplete_blocks=incomplete,
                players={k:dict(seats=n, points=round(p/n,4), first=f, faults=e)
                         for k,(n,p,f,e) in stats.items()})


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("lineups", nargs="+", type=Path)
    for lineup in p.parse_args().lineups:
        print(lineup.name, json.dumps(summarize(lineup), ensure_ascii=False))
