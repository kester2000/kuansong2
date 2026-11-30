"""Use endpoint-verified postgame maps to count observed choices on the opponent's square."""
from collections import Counter, defaultdict
import argparse
import json
from pathlib import Path

from review.field_routes import MOVES, review


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def evidence(games, boards):
    totals = defaultdict(Counter)
    blocked_chances = defaultdict(Counter)
    included = []
    overlaps = []
    for game in games:
        key = str(game["origin"])
        if game["size"] != 2 or key not in boards:
            continue
        views = [review({**game, "own": seat}, boards[key], checkpoints=True) for seat in (0, 1)]
        if not all(v["verified"] for v in views):
            continue
        included.append(key)
        transit = [0, 0]
        hit_before = [set(), set()]
        for turn in game["turns"]:
            seat = turn["s"]
            role = "bot" if seat == game["own"] else "opponent"
            round_no = turn["r"]
            decisions = views[seat]["own_positions"]
            final_step = len(turn["m"])
            for step in range(final_step+1):
                view = decisions[f"{round_no}.{step}"]
                choice = view["observed"]
                if round_no == 1 or view["phase"] or transit[1-seat] or choice not in (*MOVES, "停"):
                    continue
                actual = "stop" if choice == "停" else "wall" if view["actual_hit"] else "walk"
                location = tuple(view["position"])
                coincident = location == tuple(view["opponent"])
                bucket = "same_square" if coincident else "other_square"
                totals[role, bucket][actual] += 1
                edges = boards[key].get("edges", {}).get(f"{location[0]},{location[1]}", "")
                if len(edges) == 4 and "?" not in edges:
                    blocked = {d for d,edge in zip(MOVES,edges)
                               if edge == "x" or (edge == "h" and d != view["last"])}
                    metrics = blocked_chances[role, bucket]
                    if choice in MOVES and (choice in blocked) != view["actual_hit"]:
                        metrics["disagrees_with_receipt"] += 1
                    else:
                        metrics["decisions"] += 1
                        metrics["blocked_edges"] += len(blocked)
                        metrics["collisions"] += actual == "wall"
                if coincident:
                    overlaps.append(dict(game=key, role=role, round=round_no, step=step,
                                         position=location, choice=choice, outcome=actual,
                                         capture_at_this_step=bool(step==final_step and turn["capture"]),
                                         previously_hit_here=(location, choice) in hit_before[seat]))
            end = decisions[f"{round_no}.{final_step}"]
            transit[seat] = end["phase"]
            if turn["hit"] and not end["phase"]:
                hit_before[seat].add((tuple(end["position"]), turn["hit"]))
    return dict(verified_games=included, counts={f"{r}_{b}":dict(v) for (r,b),v in totals.items()},
                known_geometry={f"{r}_{b}":dict(v) for (r,b),v in blocked_chances.items()},
                same_square_decisions=overlaps)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--old",nargs="+",type=Path,required=True)
    parser.add_argument("--latest",nargs=2,type=Path,required=True)
    args=parser.parse_args()
    periods={folder.name:evidence(read(folder/"anonymous-turns.json"),read(folder/"boards/labels.json"))
             for folder in args.old}
    turns,cases=args.latest
    periods["latest"]=evidence(read(turns),{game:row["board"] for game,row in read(cases).items()})
    seen=set()
    for period in periods.values():
        ids=set(period["verified_games"])
        if ids & seen:
            raise ValueError("a game occurs in more than one period")
        seen.update(ids)
    args.output.write_text(json.dumps(periods,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    for label,period in periods.items():
        print(label,len(period["verified_games"]),period["counts"].get("opponent_same_square",{}))
