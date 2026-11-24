"""Score fixed strategies on common seeds with complete seat rotations."""
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from bench.zero_sum import zero_sum_scores


ENVIRONMENT_FIELDS = (
    "referee_sha256", "plugin_sha256", "public_sheet_renderer_sha256",
    "core_sha256", "game_runner_sha256", "options",
)


def binary_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def complete_rotations(folder, roster, hashes, environment, as_of):
    groups = defaultdict(dict)
    for path in folder.glob("*/result.json"):
        if as_of is not None and path.stat().st_mtime > as_of:
            continue
        seed, offset = map(int, path.parent.name.split("-"))
        result = json.loads(path.read_text(encoding="utf-8"))
        players = result["strategies"]
        if result["seed"] != seed or sorted(p["name"] for p in players.values()) != roster:
            raise ValueError(f"unmatched seed or roster: {path}")
        if any(hashes[p["name"]] != p["sha256"] for p in players.values()):
            raise ValueError(f"unmatched strategy binary: {path}")
        for key in ENVIRONMENT_FIELDS:
            if environment.setdefault(key, result[key]) != result[key]:
                raise ValueError(f"inconsistent {key}: {path}")
        groups[seed][offset] = result

    complete = {}
    abnormal = 0
    for seed, rotation in groups.items():
        if set(rotation) != set(range(len(roster))):
            continue
        if any(r["status"] != "settled" for r in rotation.values()):
            abnormal += 1
            continue
        for seat in rotation[0]["strategies"]:
            if sorted(r["strategies"][seat]["name"] for r in rotation.values()) != roster:
                raise ValueError(f"unbalanced rotation: {folder}/{seed}")
        complete[seed] = rotation
    return complete, abnormal


def compare(arena, schedule, candidate_paths, as_of=None):
    candidates = {p.name for p in candidate_paths}
    if len(candidates) < 2:
        raise ValueError("at least two candidates required")
    lineups = schedule["lineups"]
    binaries = {Path(path) for lineup in lineups.values() for path in lineup}
    hashes = {}
    for path in binaries:
        digest = binary_hash(path)
        if hashes.setdefault(path.name, digest) != digest:
            raise ValueError(f"ambiguous strategy name: {path.name}")
    for path in candidate_paths:
        if hashes.get(path.name) != binary_hash(path):
            raise ValueError(f"candidate missing from schedule or hash mismatch: {path}")

    rotations = {}
    failures = {}
    environment = {}
    for name, entries in lineups.items():
        roster = sorted(Path(p).name for p in entries)
        rotations[name], failures[name] = complete_rotations(
            arena / name, roster, hashes, environment, as_of
        )
    seeds = sorted(set.intersection(*(set(group) for group in rotations.values())))
    if not seeds:
        return dict(seeds=0, rows=[], abnormal_rotations=failures)

    sizes = sorted({len(players) for players in lineups.values()})
    size_scores = defaultdict(lambda: defaultdict(list))
    seed_scores = defaultdict(list)
    games = Counter()
    faults = Counter()
    for seed in seeds:
        by_size = defaultdict(lambda: defaultdict(list))
        for name, groups in rotations.items():
            size = len(lineups[name])
            lineup_scores = defaultdict(list)
            for result in groups[seed].values():
                games[size] += 1
                players = result["strategies"]
                faults.update(players[seat]["name"] for seat in result["faults"])
                points = zero_sum_scores(result["scores"], result["options"].get("multiple", 1))
                for seat, player in players.items():
                    lineup_scores[player["name"]].append(points[seat])
            for name_in_game, scores in lineup_scores.items():
                by_size[name_in_game][size].append(mean(scores))
        for player in candidates:
            for size in sizes:
                size_scores[player][size].append(mean(by_size[player][size]))
            seed_scores[player].append(mean(size_scores[player][n][-1] for n in sizes))

    rows = [dict(name=p, sha256=hashes[p], points=mean(seed_scores[p]),
                 by_size={n: mean(size_scores[p][n]) for n in sizes}, faults=faults[p])
            for p in candidates]
    rows.sort(key=lambda row: (-row["points"], row["faults"], row["name"]))
    first, second = (seed_scores[r["name"]] for r in rows[:2])
    return dict(metric="lgtbot_zero_sum", seeds=len(seeds), seed_ids=seeds, first_seed=seeds[0], last_seed=seeds[-1],
                games=dict(games), rows=rows, abnormal_rotations=failures, environment=environment,
                paired_differences=[a - b for a, b in zip(first, second)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arena", type=Path)
    parser.add_argument("schedule", type=Path)
    parser.add_argument("candidates", nargs="+", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--as-of", type=float, help="accept results written by this Unix timestamp")
    args = parser.parse_args()
    plan = json.loads(args.schedule.read_text(encoding="utf-8-sig"))
    report = compare(args.arena, plan, args.candidates, args.as_of)
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    report.pop("paired_differences", None)
    print(json.dumps(report))
