"""Measure free junction choices after reaching the other player's last route."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from review.capture_windows import read
from review.field_routes import MOVES, review
from review.spade_routes import board_for


def examine(game, board):
    views = [review({**game, "own": seat}, board, checkpoints=True) for seat in (0, 1)]
    if not all(v["verified"] for v in views):
        return None
    trails = [None, None]
    result = []
    for turn in game["turns"]:
        seat = turn["s"]
        positions = views[seat]["own_positions"]
        steps = [positions[f"{turn['r']}.{i}"] for i in range(len(turn["m"]) + 1)]
        previous = trails[1-seat]
        following = defaultdict(set)
        for i, direction in enumerate(turn["m"]):
            current = steps[i]
            if current["phase"]:
                continue
            pos = tuple(current["position"])
            following[pos].add(direction)
            if not previous or turn["r"] < 2 or pos == previous[1]:
                continue
            exits = previous[0].get(pos, ())
            edges = board.get("edges", {}).get(f"{pos[0]},{pos[1]}", "")
            if len(exits) != 1 or len(edges) != 4 or set(edges) - set("oxh"):
                continue
            choices = [d for d, edge in zip(MOVES, edges)
                       if edge == "o" or (edge == "h" and d == current["last"])]
            predicted = next(iter(exits))
            if len(choices) < 2 or direction not in choices or predicted not in choices:
                continue
            result.append(dict(role="bot" if seat == game["own"] else "opponent", round=turn["r"],
                               step=i+1, position=pos, legal=choices, followed=predicted == direction,
                               trace_direction=predicted, actual_direction=direction))
        # Treat the last position as the end even if someone earlier left it.
        trails[seat] = following, tuple(steps[-1]["position"])
    return result


def summarize(cases, named):
    groups = {}
    for named_only in (False, True):
        for role in ("bot", "opponent"):
            subset = {k: [r for r in rows if r["role"] == role]
                      for k, rows in cases.items() if (k in named) == named_only}
            rows = [r for group in subset.values() for r in group]
            groups[("spade_" if named_only else "other_")+role] = dict(
                maps=len(subset), maps_with_choices=sum(bool(group) for group in subset.values()),
                choices=len(rows), followed=sum(r["followed"] for r in rows),
                uniform_expectation=sum(1/len(r["legal"]) for r in rows))
    return groups


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old", nargs="+", type=Path, required=True)
    parser.add_argument("--latest", nargs=2, type=Path, required=True)
    parser.add_argument("--spade", nargs=2, type=Path, required=True)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    inputs = [(read(p/"anonymous-turns.json"), read(p/"boards/labels.json")) for p in args.old]
    live, maps = args.latest
    spade, verified = args.spade
    named_games = read(spade)["games"]
    latest_boards = {k: board_for(live.parent/f"{k}.png", (v["board"]["start"], v["board"]["end"]))
                     for k, v in read(maps).items()}
    inputs.extend([(read(live), latest_boards),
                   (named_games, {k: v["board"] for k, v in read(verified).items()})])
    cases = {}
    for games, boards in inputs:
        for game in games:
            key = str(game["origin"])
            if game["size"] != 2 or key not in boards:
                continue
            result = examine(game, boards[key])
            if result is not None:
                if key in cases and cases[key] != result:
                    raise ValueError(f"two maps disagree on choices at {key}")
                cases[key] = result
    summary = summarize(cases, {str(g["origin"]) for g in named_games})
    args.output.write_text(json.dumps(dict(summary=summary, games=cases), ensure_ascii=False, indent=2)+"\n",
                           encoding="utf-8")
    print(json.dumps(summary))
