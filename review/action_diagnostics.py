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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("baseline")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    report = summarize(json.loads(args.input.read_text(encoding="utf-8-sig")),args.baseline)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n",encoding="utf-8")
    print(json.dumps(dict(checked=report["checked"],totals=report["totals"])))
