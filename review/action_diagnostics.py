"""Summarize one-step board counterfactuals on distinct historical decision prefixes."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path


def summarize(data, baseline):
    totals = defaultdict(Counter)
    validation = Counter()
    per_game = {}
    for game, audit in data.items():
        validation.update(audit["checked"])
        game_totals = defaultdict(Counter)
        for row in audit["rows"]:
            base = row["choices"][baseline]
            for name, pick in row["choices"].items():
                metrics = Counter(prefixes=1)
                first = pick["first_step"]
                original = base["first_step"]
                metrics[first] += 1
                if pick["action"] != base["action"]:
                    metrics["different_action"] += 1
                if "unknown" not in (first, original):
                    metrics["comparable"] += 1
                    if original=="wall" and first!="wall":
                        metrics["avoids_baseline_wall"] += 1
                    if original!="wall" and first=="wall":
                        metrics["introduces_wall"] += 1
                totals[name].update(metrics)
                game_totals[name].update(metrics)
        per_game[game] = dict(game_totals)
    return dict(games=len(data), checked=validation, baseline=baseline, totals=dict(totals), per_game=per_game)


def decision_opportunities(data, baseline, minimum_steps):
    """Count decisions and distinct turns at which a late-turn policy could intervene."""
    if minimum_steps < 0:
        raise ValueError("minimum completed steps must be nonnegative")
    decisions = 0
    turns = set()
    opportunities = 0
    eligible_turns = set()
    tested = set()
    different = Counter()
    for game, audit in data.items():
        for row in audit["rows"]:
            round_number, completed = map(int, row["at"].split("."))
            turn = (game, round_number)
            turns.add(turn)
            decisions += 1
            tested.update(row["choices"])
            if completed < minimum_steps:
                continue
            opportunities += 1
            eligible_turns.add(turn)
            original = row["choices"][baseline]["action"]
            for name, pick in row["choices"].items():
                different[name] += int(pick["action"] != original)
    return dict(baseline=baseline, minimum_completed_steps=minimum_steps,
                observed_games=len(data), observed_turns=len(turns), observed_decisions=decisions,
                eligible_games=len({game for game, _ in eligible_turns}), eligible_turns=len(eligible_turns),
                eligible_decisions=opportunities, different_actions={name:different[name] for name in sorted(tested)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("baseline")
    parser.add_argument("output", type=Path)
    parser.add_argument("--minimum-completed-steps", type=int,
                        help="measure the frequency and action changes at late-turn decisions")
    args = parser.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8-sig"))
    if args.minimum_completed_steps is None:
        report = summarize(data, args.baseline)
        summary = dict(checked=report["checked"],totals=report["totals"])
    else:
        report = summary = decision_opportunities(data,args.baseline,args.minimum_completed_steps)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n",encoding="utf-8")
    print(json.dumps(summary))
