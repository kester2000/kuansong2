"""Measure wall avoidance with a fresh receipt and after turns without a new receipt."""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path

from review.field_routes import MOVES, review


def evaluate(games, boards, prior):
    rows = defaultdict(list)
    exclusions = defaultdict(int)
    for game in games:
        key = str(game["origin"])
        if game["size"] != 2 or key not in boards:
            continue
        board = boards[key]
        period = ("early" if game["day"] < prior["cutoff"] else
                  "reviewed" if game["origin"] in prior["excluded"] else "later_other")
        for side, role in ((game["own"], "bot"), (1-game["own"], "opponent")):
            replay = review({**game, "own": side}, board, checkpoints=True)
            if not replay["verified"]:
                continue
            positions = replay["own_positions"]
            previous = None
            for turn in (t for t in game["turns"] if t["s"] == side):
                current, previous = previous, turn
                if not current or turn["r"] != current["r"] + 1:
                    continue
                last = positions[f"{current['r']}.{len(current['m'])}"]
                first = positions[f"{turn['r']}.0"]
                # A collision delivers the four walls at this square. Other
                # endings permit a comparison at times without that new clue.
                p = tuple(first["position"])
                if last["position"] != p or first["phase"] or last["phase"]:
                    exclusions["moved_or_in_transit"] += 1
                    continue
                edges = board["edges"][f"{p[0]},{p[1]}"]
                if "?" in edges:
                    exclusions["incomplete_wall_labels"] += 1
                    continue
                blocked = {d for d, edge in zip(MOVES, edges) if edge in "xh"}
                # Dashing resets between turns. A plain wall or a hedge hit
                # without a run-up must agree with the last public receipt.
                if current["hit"]:
                    old = edges[list(MOVES).index(current["hit"])]
                    if old == "o" or (old == "h" and last["last"] == current["hit"]):
                        exclusions["previous_receipt_disagrees"] += 1
                        continue
                action = first["observed"]
                if action not in (*MOVES, "停"):
                    exclusions["missing_choice"] += 1
                    continue
                if action != "停" and first["actual_hit"] != (action in blocked):
                    exclusions["opening_receipt_disagrees"] += 1
                    continue
                base = prior["probabilities"]["opening"]
                mass = sum(base[d] for d in blocked)
                direction_penalty = .25
                normalizer = 1 - (1 - direction_penalty) * mass
                chosen = action in blocked
                gain = math.log((direction_penalty if chosen else 1.) / normalizer)
                coincident = p == tuple(first["opponent"]) and turn["r"] > 1
                receipt = "fresh" if current["hit"] else "no_new_receipt"
                rows[role, period, coincident, receipt].append((key, chosen, mass, gain, action == current["hit"]))
    result = []
    for (role, period, coincident, receipt), group in sorted(rows.items()):
        gains = defaultdict(float)
        for key, _, _, gain, _ in group:
            gains[key] += gain
        result.append(dict(role=role, period=period, coincident=coincident, receipt=receipt, games=len(gains),
                           choices=len(group), blocked_chosen=sum(x[1] for x in group),
                           same_edge_repeated=sum(x[4] for x in group),
                           baseline_expected=sum(x[2] for x in group),
                           average_log_gain=sum(gains.values())/len(group),
                           games_improved=sum(v>0 for v in gains.values())))
    return dict(blocked_direction_multiplier=.25, rows=result, excluded=dict(exclusions))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("games", "boards", "prior", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    inputs = [path.read_text(encoding="utf-8-sig") for path in (args.games, args.boards, args.prior)]
    result = evaluate(*(json.loads(raw) for raw in inputs))
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result))
