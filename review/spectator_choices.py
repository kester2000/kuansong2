"""Score fixed movement predictions against independent publicly observed duel seats."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
from statistics import mean

from review.turn_policy import field_choices


def check(sample, training, model):
    results=[]
    counts=Counter(c for _,_,_,c in field_choices(training))
    for game in sample["games"]:
        rows=[]
        for seat in range(2):
            usable=[]
            for turn in game["turns"]:
                if turn["s"]!=seat or "summary" not in turn:continue
                if turn["summary"] not in (turn["m"],turn["m"]+turn["hit"]):continue
                if turn["stop"]!=turn["summary_stop"]:continue
                usable.append(turn)
            scoped={**game,"own":1-seat,"turns":usable}
            gains=[]
            for _,stage,relative,absolute in field_choices([scoped]):
                base=(counts[absolute]+1)/(sum(counts.values())+5)
                gains.append(math.log(model[stage][relative]/base))
            rows.append(dict(seat=seat,checked_turns=len(usable),choices=len(gains),
                             mean_gain=mean(gains) if gains else None))
        results.append(dict(day=game["day"],mode=game["mode"],turns=len(game["turns"]),seats=rows))
    return dict(group_coverage=sample["coverage"],independent_duels=results)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("spectator","training","prior","output"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    load=lambda p:json.loads(p.read_text(encoding="utf-8-sig"))
    prior=load(args.prior)
    train=[game for game in load(args.training) if game["day"]<prior["cutoff"]]
    result=check(load(args.spectator),train,prior["probabilities"])
    args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False))
