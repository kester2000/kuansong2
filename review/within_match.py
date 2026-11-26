"""Test sequential rival adaptation and hold out complete opponents in historical duels."""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
from statistics import mean

from review.turn_policy import SIDE, field_choices, weights


def score(training, game, concentration):
    stages = ("opening","after_one","later")
    pooled = {stage:Counter() for stage in stages}
    updates = {stage:Counter() for stage in stages}
    for _, stage, relative, _ in field_choices(training):
        pooled[stage][relative] += 1
    prior = {stage:weights(stage,pooled[stage]) for stage in stages}
    gains = []
    gains_fixed = []
    for _, stage, relative, _ in field_choices([game]):
        p = prior[stage][relative]
        seen = updates[stage]
        multiplicity = 2 if relative==SIDE else 1
        adaptive = (concentration*p + seen[relative]/multiplicity)/(concentration+sum(seen.values()))
        gains.append(math.log(adaptive/p))
        gains_fixed.append(math.log(p/.2))
        seen[relative] += 1
    return gains,gains_fixed


def evaluate(train, test, groups, holdout_peer, concentration):
    by_game, by_peer = {},defaultdict(list)
    fixed_gains = []
    for game in test:
        origin = str(game["origin"])
        alias = groups[origin]
        reference = [g for g in train if g["origin"]!=game["origin"] and
                     (not holdout_peer or groups[str(g["origin"])]!=alias)]
        changes, fixed = score(reference,game,concentration)
        if not changes:continue
        by_game[origin] = changes
        by_peer[alias].extend(changes)
        fixed_gains.extend(fixed)
    return dict(games=len(by_game),players=len(by_peer),choices=sum(map(len,by_game.values())),
                adaptive_gain=mean(value for row in by_game.values() for value in row),
                mean_game_gain=mean(map(mean,by_game.values())),mean_player_gain=mean(map(mean,by_peer.values())),
                positive_games=sum(sum(row)>0 for row in by_game.values()),
                positive_players=sum(sum(row)>0 for row in by_peer.values()),fixed_vs_uniform=mean(fixed_gains))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ("turns","groups","prior","output"):
        parser.add_argument(arg,type=Path)
    args=parser.parse_args()
    load=lambda p: json.loads(p.read_text(encoding="utf-8-sig"))
    all_games,groups,prior=load(args.turns),load(args.groups),load(args.prior)
    duels=[g for g in all_games if g["size"]==2 and str(g["origin"]) in groups]
    train=[g for g in duels if g["day"]<prior["cutoff"]]
    test=[g for g in duels if g["day"]==prior["cutoff"] and g["origin"] not in prior["excluded"]]
    ids=lambda games: {groups[str(g["origin"])] for g in games}
    train_ids,test_ids=ids(train),ids(test)
    concentration=12
    output=dict(all_duels=sum(g["size"]==2 for g in all_games),matched_duels=len(duels),
                training_players=len(train_ids),test_players=len(test_ids),overlap_players=len(train_ids&test_ids),
                prior_effective_choices=concentration,
                early_leave_opponent_out=evaluate(train,train,groups,True,concentration),
                later=evaluate(train,test,groups,False,concentration),
                later_leave_opponent_out=evaluate(train,test,groups,True,concentration))
    args.output.write_text(json.dumps(output,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(output))
