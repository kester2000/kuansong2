"""Breed four descendants per generation and checkpoint completed tournaments in local Git."""
import argparse
import json
import random
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path


HISTORY = Path("bench/evolution_history")
RESULTS = Path("results/evolution")
BUILD = Path("build/evolution-players")
BRANCH = "codex/zero-sum-evolution-20261124"
BEIJING = timezone(timedelta(hours=8))
INITIAL_TRAITS = {12: 0, 13: 1, 14: 2, 15: 4, 16: 8, 17: 20, 18: 33, 19: 66, 20: 128}
# capture bonus, hunter cost, pod bonus, exploration bonus, horizon discount, intercept threshold
NEUTRAL = [0., 0., 0., 0., .86, .87]
BOUNDS = [(-90, 160), (-33, 90), (-90, 155), (-3.5, 9), (.68, .97), (.60, .98)]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def run(*args, capture=False):
    return subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE if capture else None)


def linux(*args, capture=False):
    prefix = ["wsl", "-d", "Ubuntu", "--"] if sys.platform == "win32" else []
    return run(*prefix, *args, capture=capture)


def breed(previous, profiles, number, date):
    rng = random.Random(20261124 + number)
    parents = previous["next_baselines"]
    children = []
    for slot, parent in enumerate(parents):
        mate = parents[(slot + 1) % len(parents)]
        traits, weights = profiles[parent]
        other_traits, other_weights = profiles[mate]
        # Retain the parent's policy, occasionally inheriting individual mechanisms from the mate.
        traits |= other_traits & rng.getrandbits(12)
        traits ^= 1 << ((number + 3 * slot) % 12)
        if number == 3:
            traits |= 1 << (8 + slot)
        adjusted = list(weights)
        for i in rng.sample(range(len(weights)), 3):
            low, high = BOUNDS[i]
            center = .8 * weights[i] + .2 * other_weights[i]
            step = (high - low) * rng.uniform(.035, .18) * rng.choice([-1, 1])
            adjusted[i] = round(min(high, max(low, center + step)), 5)
        version = 12 + 4 * (number - 1) + slot + 1
        children.append(dict(name=f"kuansong_{date}_v{version}", parent=parent, mate=mate,
                             traits=traits, weights=adjusted))
    return children


def record(number, result, recipe=None):
    date = result["rows"][0]["name"].split("_v")[0].removeprefix("kuansong_").replace("_", "-")
    path = HISTORY / f"{date}-round-{number:04}.json"
    data = dict(result)
    if recipe is not None:
        data["entrants"] = recipe
    if path.exists() and read(path) != data:
        raise RuntimeError(f"conflicting round record: {path}")
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    if run("git", "branch", "--show-current", capture=True).stdout.strip() != BRANCH:
        raise RuntimeError("evolution branch changed")
    if not run("git", "status", "--porcelain", "--", str(path), capture=True).stdout.strip():
        return
    run("git", "add", "--", str(path))
    run("git", "commit", "--only", "-m", f"Record evolution round {number}: {result['rows'][0]['name']}",
        "--", str(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-round", type=int, default=3)
    parser.add_argument("--jobs", type=int, default=15)
    args = parser.parse_args()
    if args.from_round < 3 or args.jobs < 1:
        parser.error("start from a configured evolution round (3 or later)")
    if run("git", "branch", "--show-current", capture=True).stdout.strip() != BRANCH:
        raise RuntimeError("evolution branch changed")
    RESULTS.mkdir(parents=True, exist_ok=True)
    # An OS lock is released automatically if the coordinator exits.
    lock = (RESULTS / "coordinator.lock").open("a+b")
    if sys.platform == "win32":
        import msvcrt
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    profiles = {f"kuansong_2026_11_24_v{v}": (t, NEUTRAL) for v,t in INITIAL_TRAITS.items()}
    for path in sorted(HISTORY.glob("*-round-*.json")):
        for child in read(path).get("entrants", []):
            profiles[child["name"]] = child["traits"], child["weights"]
    number = args.from_round
    root = linux("pwd", capture=True).stdout.strip()
    while True:
        previous_path = RESULTS / f"round-{number-1:04}" / "selection.json"
        while not previous_path.exists():
            time.sleep(10)
        previous = read(previous_path)
        if number == 3:
            record(2, previous)
        folder = RESULTS / f"round-{number:04}"
        folder.mkdir(parents=True, exist_ok=True)
        recipe = folder / "entrants.json"
        if recipe.exists():
            children = read(recipe)
        else:
            day = datetime.now(BEIJING).strftime("%Y_%m_%d")
            children = breed(previous, profiles, number, day)
            temp = recipe.with_suffix(".tmp")
            temp.write_text(json.dumps(children, indent=2) + "\n", encoding="utf-8")
            temp.replace(recipe)
        for child in children:
            profiles[child["name"]] = child["traits"], child["weights"]
        report = folder / "selection.json"
        if not report.exists():
            cmake = folder / "population.cmake"
            lines = []
            for c in children:
                name = c["name"]
                coeffs = ",".join(map(str, c["weights"]))
                lines.extend([f"add_evolution_strategy({name} {c['traits']})",
                              f'target_compile_definitions({name} PRIVATE "KUANSONG_PARAMETERS={coeffs}")'])
            cmake.write_text("\n".join(lines) + "\n", encoding="utf-8")
            names = [c["name"] for c in children]
            linux("cmake", "-S", "players", "-B", str(BUILD.as_posix()), "-G", "Ninja",
                  "-DCMAKE_BUILD_TYPE=Release", f"-DKUANSONG_POPULATION={root}/{cmake.as_posix()}")
            linux("cmake", "--build", BUILD.as_posix(), "--target", *names, "-j", "4")
            binaries = [(BUILD / "long_night" / name).as_posix() for name in names]
            linux("python3", "-u", "-m", "bench.evolution_round", "--previous", previous_path.as_posix(),
                  "--round", str(number), "--seed", str(810000 + 100*(number-1)),
                  "--seeds", "4", "--jobs", str(args.jobs), *binaries)
        result = read(report)
        record(number, result, children)
        print(f"Round {number} ready for Sol: {result['rows'][0]['name']}, {report}", flush=True)
        number += 1


if __name__ == "__main__":
    main()
