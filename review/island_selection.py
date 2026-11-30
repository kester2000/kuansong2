"""Compare three survivor slots on archived duel practice, holding out whole maps."""
import argparse
import json
import sqlite3
import statistics
import struct
from collections import defaultdict
from pathlib import Path

from bench.historical_league import seat_batches
from bench.zero_sum import zero_sum_scores


def compare(lane):
    manifest = json.loads((lane / "manifest.json").read_bytes())
    names = [p["name"] for p in manifest["players"]]
    bases = seat_batches(len(names), 2)
    offsets = {seed: i * manifest["batches_per_seed"]["2"] for i, seed in enumerate(manifest["seeds"])}
    batches = []
    for path in lane.glob("shard-*/league.sqlite3"):
        with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
            batches.extend(db.execute("select seed,base,raw from batches where n=2"))
    # Use the same complete 48-batch units as the published ranking.
    batches = sorted(batches)[:len(batches) // 48 * 48]
    seeds = sorted({seed for seed, _, _ in batches})
    train = set(seeds[::2])
    samples = {split: {name: defaultdict(list) for name in names} for split in ("train", "test")}
    for seed, index, raw in batches:
        offset, = bases[(offsets[seed] + index) % len(bases)]
        data = samples["train" if seed in train else "test"]
        for shift, scores in enumerate(struct.iter_unpack("<2i", raw)):
            left, right = names[shift], names[(shift + offset) % len(names)]
            points = zero_sum_scores(dict(enumerate(scores)))
            data[left][right].append(points[0])
            data[right][left].append(points[1])

    def means(split):
        return {n: statistics.mean(v for group in rows.values() for v in group)
                for n, rows in samples[split].items()}

    training = means("train")
    test = means("test")
    matchups = {n: {r: statistics.mean(v) for r, v in rows.items()} for n, rows in samples["train"].items()}
    top = sorted(names, key=lambda n: (-training[n], n))[:3]
    general = top[0]
    robust = max(sorted(set(names) - {general}), key=lambda n: min(matchups[n].values()))
    def coverage_gain(n):
        common = matchups[n].keys() & matchups[general].keys() & matchups[robust].keys()
        if not common:
            return float("-inf")
        return statistics.mean(max(0, matchups[n][r] - max(matchups[general][r], matchups[robust][r]))
                               for r in common)
    specialist = max(sorted(set(names) - {general, robust}), key=coverage_gain)
    islands = [general, robust, specialist]
    return dict(train_maps=len(train), test_maps=len(seeds)-len(train), games=len(batches)*len(names),
                conventional=top, islands=islands, held_out_mean=test,
                roster_gain=statistics.mean(test[n] for n in islands)-statistics.mean(test[n] for n in top))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lanes", nargs="+", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    results = {p.parent.name:compare(p) for p in args.lanes}
    args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print({k:round(v["roster_gain"],1) for k,v in results.items()})
