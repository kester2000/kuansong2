"""Compare fixed directional hypotheses on open junctions of verified postgame maps."""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path

from review.field_routes import MOVES, advance, displacement, review
from review.turn_policy import relative


def distance(a, b):
    return sum(map(abs, displacement(a,b)))


def analyze(games, boards, prior, cutoff, excluded):
    predictions = defaultdict(list)
    for game in games:
        key = str(game["origin"])
        if key not in boards or game["size"] != 2:
            continue
        board = boards[key]
        rival = {**game, "own":1-game["own"]}
        replay = review(rival,board,checkpoints=True)
        if not replay["verified"]:
            continue
        seen = set()
        exits = list(map(tuple,board["exits"]))
        for at, checkpoint in replay["own_positions"].items():
            p = tuple(checkpoint["position"])
            seen.add(p)
            step = int(at.split(".")[1])
            chosen = checkpoint["observed"]
            if checkpoint["phase"] or chosen not in MOVES or checkpoint["actual_hit"]:
                continue
            edges = board["edges"][f"{p[0]},{p[1]}"]
            if "?" in edges:
                continue
            last = checkpoint["last"]
            open_moves = {d:advance(p,MOVES[d]) for d,edge in zip(MOVES,edges)
                          if edge=="o" or (edge=="h" and d==last)}
            if chosen not in open_moves or len(open_moves)<2:
                continue
            stage = "opening" if step==0 else "after_one" if step==1 else "later"
            weights = {d:prior[stage][relative(last,d)] for d in open_moves}
            enemy = tuple(checkpoint["opponent"])
            labels = {"unvisited":{d:q not in seen for d,q in open_moves.items()},
                      "toward_exit":{d:min(distance(q,e) for e in exits)<min(distance(p,e) for e in exits)
                                     for d,q in open_moves.items()}}
            if checkpoint["round"]>1:
                labels["toward_opponent"] = {d:distance(q,enemy)<distance(p,enemy) for d,q in open_moves.items()}
            for hypothesis, flags in labels.items():
                if len(set(flags.values())) != 2:
                    continue
                base = sum(weights[d] for d in weights if flags[d])/sum(weights.values())
                # A preselected twofold preference for a qualifying direction.
                p_new = 2*base/(1+base)
                gain = math.log(p_new/base if flags[chosen] else (1-p_new)/(1-base))
                period = ("early" if game["day"]<cutoff else
                          "reviewed_cases" if game["origin"] in excluded else "later_other")
                predictions[period,hypothesis].append((key,int(flags[chosen]),base,gain))
    result = {}
    for (period,hypothesis), rows in sorted(predictions.items()):
        n = len(rows)
        result.setdefault(period,{})[hypothesis] = dict(games=len({row[0] for row in rows}),
                junctions=n,chosen=sum(row[1] for row in rows),expected=sum(row[2] for row in rows),
                mean_log_gain=sum(row[3] for row in rows)/n)
    return result


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("turns","boards","prior","output"):
        parser.add_argument(arg,type=Path)
    args = parser.parse_args()
    load = lambda path:json.loads(path.read_text(encoding="utf-8-sig"))
    prior = load(args.prior)
    summary = analyze(load(args.turns),load(args.boards),prior["probabilities"],prior["cutoff"],set(prior["excluded"]))
    args.output.write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(summary))
