"""Fit a movement prior with equal weight per rival and check later games by player."""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
from statistics import mean

from review.turn_policy import SIDE, field_choices, weights


STAGES=("opening","after_one","later")


def verified_seats(games):
    for game in games:
        if game["mode"]!="幻变":continue
        for seat in range(2):
            if seat==game["own"]:continue
            turns=[turn for turn in game["turns"] if turn["s"]==seat and
                   turn.get("summary") in (turn["m"],turn["m"]+turn["hit"])
                   and turn.get("summary_stop")==turn["stop"]]
            choices=[(stage,relative,action) for _,stage,relative,action in
                     field_choices([{**game,"own":1-seat,"turns":turns}])]
            if choices:
                yield dict(game=game["origin"],day=game["day"],spectator=game["own"]<0,
                           peer=game["players"][str(seat)],choices=choices)


def train(seats):
    pooled={k:Counter() for k in STAGES}
    by_peer=defaultdict(lambda:{k:Counter() for k in STAGES})
    marginal=Counter()
    for row in seats:
        for stage,rel,absolute in row["choices"]:
            pooled[stage][rel]+=1
            by_peer[row["peer"]][stage][rel]+=1
            marginal[absolute]+=1
    population={s:weights(s,pooled[s]) for s in STAGES}
    balanced={}
    for stage in STAGES:
        balanced[stage]={}
        for direction,p in population[stage].items():
            posterior=[]
            for tables in by_peer.values():
                count=tables[stage]
                posterior.append((12*p+count[direction]/(2 if direction==SIDE else 1))/(12+count.total()))
            balanced[stage][direction]=mean(posterior) if posterior else p
    absolute={d:(marginal[d]+1)/(marginal.total()+5) for d in "上下左右停"}
    return population,balanced,absolute


def evaluate(training,test,exclude_peer):
    trained={}
    scores=defaultdict(lambda:defaultdict(list))
    for row in test:
        key=row["peer"] if exclude_peer else None
        if key not in trained:
            trained[key]=train([x for x in training if x["peer"]!=key])
        pooled,balanced,absolute=trained[key]
        for stage,rel,action in row["choices"]:
            baseline=absolute[action]
            values={"pooled_vs_marginal":pooled[stage][rel]/baseline,
                    "balanced_vs_marginal":balanced[stage][rel]/baseline,
                    "balanced_vs_pooled":balanced[stage][rel]/pooled[stage][rel]}
            for label,ratio in values.items():
                scores[label][row["peer"]].append(math.log(ratio))
    out={}
    for label,players in scores.items():
        out[label]=dict(per_choice=mean(v for group in players.values() for v in group),
                        per_player=mean(mean(group) for group in players.values()),
                        positive_players=sum(sum(group)>0 for group in players.values()))
    return dict(games=len({r["game"] for r in test}),players=len({r["peer"] for r in test}),
                decisions=sum(len(r["choices"]) for r in test),scores=out)


def compare_fixed(test,first,second):
    groups=defaultdict(list)
    by_game=defaultdict(list)
    for row in test:
        for stage,rel,_ in row["choices"]:
            value=math.log(first[stage][rel]/second[stage][rel])
            groups[row["peer"]].append(value)
            by_game[row["game"]].append(value)
    return dict(games=len(by_game),players=len(groups),choices=sum(map(len,groups.values())),
                per_choice=mean(v for row in groups.values() for v in row),
                per_player=mean(mean(row) for row in groups.values()),
                positive_players=sum(sum(row)>0 for row in groups.values()),
                positive_games=sum(sum(row)>0 for row in by_game.values()))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--cutoff",default="2026-11-24")
    p.add_argument("--existing-prior",type=Path)
    args=p.parse_args()
    source=json.loads(args.source.read_text(encoding="utf-8-sig"))
    seats=list(verified_seats(source["games"]))
    early=[row for row in seats if row["day"]<args.cutoff and not row["spectator"]]
    late=[row for row in seats if row["day"]>=args.cutoff and not row["spectator"]]
    outside=[row for row in seats if row["spectator"]]
    result=dict(cutoff=args.cutoff,earlier_games=len({r["game"] for r in early}),
                earlier_players=len({r["peer"] for r in early}),earlier_choices=sum(len(r["choices"]) for r in early),
                earlier_counts={s:dict(Counter(rel for row in early for stage,rel,_ in row["choices"] if stage==s))
                                for s in STAGES},
                group_coverage=source["coverage"],later_known=evaluate(early,late,False),
                later_player_held_out=evaluate(early,late,True),
                spectator_known=evaluate(early,outside,False),
                spectator_player_held_out=evaluate(early,outside,True),
                pooled_probabilities=train(early)[0],balanced_probabilities=train(early)[1])
    if args.existing_prior:
        old=json.loads(args.existing_prior.read_text(encoding="utf-8"))
        pooled=result["pooled_probabilities"]
        prior_players={r["peer"] for r in late if r["day"]<old["cutoff"]}
        last_outside={r["peer"] for r in outside if r["day"]>=args.cutoff}
        result["recent_spectator_seen_in_previous_training"]=len(prior_players&last_outside)
        result["earlier_pooled_vs_previous"]={
            "spectator":compare_fixed(outside,pooled,old["probabilities"]),
            "after_both_training_periods":compare_fixed([x for x in late if x["day"]>=old["cutoff"]],
                                                         pooled,old["probabilities"])}
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k not in ("balanced_probabilities","pooled_probabilities","group_coverage")}))
