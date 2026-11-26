"""Measure a turn-by-turn movement prior on a later day of anonymous referee receipts."""
import argparse
import json
import math
from collections import Counter
from pathlib import Path


DIRECTIONS = "上下左右"
FORWARD = "直"
BACK = "返"
SIDE = "侧"
STOP = "停"


def relative(previous, action):
    if action == STOP or previous is None:
        return action
    if action == previous:
        return FORWARD
    if DIRECTIONS.index(action) == (DIRECTIONS.index(previous) ^ 1):
        return BACK
    return SIDE


def field_choices(games):
    for game in games:
        if game["size"] != 2:
            continue
        for turn in game["turns"]:
            if turn["s"] == game["own"]:
                continue
            last = None
            # A wall collision reveals the direction chosen. A trap, capture
            # or exit by itself does not imply a voluntary stop.
            choices = turn["m"] + (turn["hit"] or (STOP if turn["stop"] else ""))
            for index, action in enumerate(choices):
                stage = "opening" if index == 0 else "after_one" if index == 1 else "later"
                yield game["origin"], stage, relative(last, action), action
                last = action


def weights(stage, counts):
    # Two individual directions run perpendicular to the previous step.
    moves = [*DIRECTIONS, STOP] if stage == "opening" else [FORWARD, BACK, SIDE, STOP]
    multiplicity = {move: (2 if move == SIDE else 1) for move in moves}
    total = sum(counts.values()) + sum(multiplicity.values())
    return {move: (counts[move] + multiplicity[move]) / (total * multiplicity[move])
            for move in moves}


def compare(games, cutoff, excluded):
    train = [game for game in games if game["day"] < cutoff]
    test = [game for game in games if game["day"] == cutoff and game["origin"] not in excluded]
    stages = ("opening", "after_one", "later")
    counts = {stage: Counter() for stage in stages}
    marginal = Counter()
    for _, stage, action, absolute in field_choices(train):
        counts[stage][action] += 1
        marginal[absolute] += 1
    probabilities = {stage: weights(stage, counts[stage]) for stage in stages}
    by_game = {}
    uniform_gain = []
    for origin, stage, action, absolute in field_choices(test):
        row = by_game.setdefault(origin, [])
        base = (marginal[absolute]+1)/(sum(marginal.values())+5)
        row.append(math.log(probabilities[stage][action] / base))
        uniform_gain.append(math.log(probabilities[stage][action] / .2))
    flat = [gain for row in by_game.values() for gain in row]
    return dict(training_matches=sum(g["size"] == 2 for g in train),
                holdout_matches=len(by_game), training_counts=counts, probabilities=probabilities,
                decisions=len(flat), mean_log_gain=sum(flat)/len(flat) if flat else None,
                mean_gain_vs_uniform=sum(uniform_gain)/len(flat) if flat else None,
                games_with_positive_gain=sum(sum(row)>0 for row in by_game.values()),
                cutoff=cutoff, excluded=sorted(excluded))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("turns", type=Path)
    parser.add_argument("--cutoff", required=True)
    parser.add_argument("--exclude", type=int, nargs="*", default=[])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = compare(json.loads(args.turns.read_text(encoding="utf-8-sig")), args.cutoff, set(args.exclude))
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k not in ("probabilities","training_counts")}))
