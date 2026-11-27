"""Measure wall avoidance with a fresh receipt and after turns without a new receipt."""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path

from review.field_routes import MOVES, advance, review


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


def fixed_next_turns(games, boards, packets, baseline, candidate):
    """Compare squares under one alternative step and the opponent's recorded next turn."""
    cases = []
    for game in games:
        key = str(game["origin"])
        if key not in packets or key not in boards or game["size"] != 2:
            continue
        own = review(game, boards[key], checkpoints=True)
        other = review({**game, "own": 1-game["own"]}, boards[key], checkpoints=True)
        if not own["verified"] or not other["verified"]:
            continue
        turns = game["turns"]
        for row in packets[key]["rows"]:
            old, new = (row["choices"][name] for name in (baseline, candidate))
            if (row["actual"] != "wall" or old["action"] != row["recorded"] or
                    old["first_step"] != "wall" or new["first_step"] != "moves" or new["action"] not in MOVES):
                continue
            point = own["own_positions"][row["at"]]
            if point["phase"]:
                continue
            index = next(i for i,t in enumerate(turns) if t["r"] == point["round"] and t["s"] == game["own"])
            if index+1 >= len(turns) or turns[index+1]["s"] == game["own"]:
                continue
            rival_turn = turns[index+1]
            prefix = f"{rival_turn['r']}."
            route = [other["own_positions"][prefix+str(i)]["position"] for i in range(len(rival_turn["m"])+1)]
            origin = tuple(point["position"])
            alternative = advance(origin, MOVES[new["action"]])
            cases.append(dict(game=key, at=row["at"], actual_position=origin, alternative_position=alternative,
                              alternative_action=new["action"], next_opponent_route=route,
                              original_square_is_endpoint=route[-1]==origin, alternative_square_is_endpoint=route[-1]==alternative,
                              alternative_square_on_route=alternative in route, recorded_capture=rival_turn["capture"]))
    return cases


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("games", "boards", "prior", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--alternatives", type=Path, help="historical action choices from review.board_decisions")
    parser.add_argument("--policies", nargs=2, metavar=("BASELINE", "CANDIDATE"))
    args = parser.parse_args()
    if bool(args.alternatives) != bool(args.policies):
        parser.error("--alternatives and --policies must be supplied together")
    games, boards, prior = (json.loads(path.read_text(encoding="utf-8-sig")) for path in (args.games, args.boards, args.prior))
    result = evaluate(games, boards, prior)
    if args.alternatives:
        packets = json.loads(args.alternatives.read_text(encoding="utf-8-sig"))
        result["fixed_next_turns"] = fixed_next_turns(games, boards, packets, *args.policies)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result))
