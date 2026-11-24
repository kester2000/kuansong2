"""Play complete seat rotations for a lineup with the local Long Night referee."""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from relay.session import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("players", nargs="+", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--seeds", type=int, default=1)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--referee", type=Path, default=Path("build/linux/kuansong_cli"))
    args = parser.parse_args()
    players = [path.resolve(strict=True) for path in args.players]
    if not (2 <= len(players) <= 8 and min(args.jobs, args.seeds, args.timeout) > 0
            and 0 <= args.seed <= 2**32 - args.seeds):
        parser.error("invalid seats, seeds, timeout or workers")
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    renderer = Path(__file__).with_name("public_sheet_renderer.py").resolve()
    referee = args.referee.resolve(strict=True)

    def play(slot):
        seed, offset = slot
        order = players[offset:] + players[:offset]
        folder = root / f"{seed}-{offset}"
        result = run(referee, order, seed, folder, args.timeout, renderer)
        print(json.dumps([seed, offset, result["status"], result["rank"], result["faults"]]), flush=True)
        return result["status"] == "settled" and not result["faults"]

    schedule = ((seed, offset) for seed in range(args.seed, args.seed + args.seeds)
                for offset in range(len(players)))
    with ThreadPoolExecutor(args.jobs) as pool:
        return int(not all(list(pool.map(play, schedule))))


if __name__ == "__main__":
    raise SystemExit(main())
