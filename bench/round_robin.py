"""Run a reproducible, seat-swapped Long Night round robin."""
import argparse
import json
import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import combinations
from pathlib import Path

from relay.session import fingerprint, run


def run_pair(referee, players, root, seeds, pool, timeout, renderer):
    names = [player.name for player in players]
    hashes = [fingerprint(player) for player in players]
    referee_hash = fingerprint(referee)
    renderer_hash = fingerprint(renderer)
    pair = root / "__vs__".join(names)
    pair.mkdir(parents=True, exist_ok=True)

    def play(seed, flipped):
        order = list(reversed(players)) if flipped else players
        expected = list(reversed(hashes)) if flipped else hashes
        attempt = 1
        fresh = 0
        while True:
            folder = pair / f"{seed}-{int(flipped)}-{attempt}"
            result_path = folder / "result.json"
            if result_path.is_file():
                result = json.loads(result_path.read_text(encoding="utf-8"))
                if result["status"] == "settled":
                    actual = [result["strategies"][str(i)]["sha256"] for i in (1,2)]
                    if (actual != expected or result["seed"] != seed or result["referee_sha256"] != referee_hash
                            or result.get("public_sheet_renderer_sha256") != renderer_hash):
                        raise ValueError(f"previous result has different build or seed: {result_path}")
                    return result
            elif not folder.exists():
                result = run(referee, order, seed, folder, timeout, renderer)
                fresh += 1
                if result["status"] == "settled" or fresh == 2:
                    return result
            attempt += 1

    totals = dict.fromkeys(("a_wins","ties","b_wins","a_faults","b_faults","both_faulted","abnormal"),0)
    tasks = {pool.submit(play, seed, flipped): flipped for seed in seeds for flipped in (False,True)}
    for count, task in enumerate(as_completed(tasks), 1):
        result = task.result()
        if result["status"] != "settled":
            totals["abnormal"] += 1
            continue
        a, b = ("2","1") if tasks[task] else ("1","2")
        bad_a, bad_b = a in result["faults"], b in result["faults"]
        totals["a_faults"] += bad_a
        totals["b_faults"] += bad_b
        totals["both_faulted"] += bad_a and bad_b
        if not (bad_a and bad_b):
            ranks = result["rank"]
            outcome = "a_wins" if ranks[a] < ranks[b] else "b_wins" if ranks[b] < ranks[a] else "ties"
            totals[outcome] += 1
        if count % 10 == 0:
            print(f"{' vs '.join(names)}: {count}/{len(tasks)} completed",flush=True)
    summary = {"players":names,"games":len(tasks),"seeds":list(seeds),**totals}
    (pair / "summary.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False),flush=True)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("players", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--referee", type=Path, default=Path("build/linux/kuansong_cli"))
    parser.add_argument("--games", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261124)
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--timeout", type=float, default=300)
    args = parser.parse_args()
    players = sorted((path.resolve(strict=True) for path in args.players),key=lambda path:path.name)
    if (len(players) < 2 or len({p.name for p in players}) != len(players)
            or args.games < 2 or args.games % 2 or min(args.jobs,args.timeout) <= 0
            or not 0 <= args.seed <= 2**32 - args.games//2):
        parser.error("require unique player names and a positive even game count")
    seeds = range(args.seed,args.seed+args.games//2)
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    renderer = root / "public_sheet_renderer"
    source = Path(__file__).with_name("public_sheet_renderer.py")
    if not renderer.exists():
        shutil.copyfile(source,renderer)
        renderer.chmod(0o755)
    if fingerprint(renderer) != fingerprint(source):
        parser.error("the output directory was created with a different public sheet renderer")
    with ThreadPoolExecutor(args.jobs) as pool:
        summaries = [run_pair(args.referee.resolve(strict=True),list(pair),root,
                              seeds,pool,args.timeout,renderer) for pair in combinations(players,2)]
    (args.output / "summary.json").write_text(json.dumps(summaries,indent=2)+"\n",encoding="utf-8")
    return int(any(row["abnormal"] or row["both_faulted"] for row in summaries))


if __name__ == "__main__":
    raise SystemExit(main())
