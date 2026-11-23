import argparse
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from relay.session import run


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--referee", type=Path, default=Path("build/linux/kuansong_cli"))
    parser.add_argument("--player", type=Path, action="append", required=True)
    parser.add_argument("-n", type=int, default=1)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--timeout", type=float, default=600)
    parser.add_argument("--retries", type=int, default=0)
    parser.add_argument("--output", type=Path, default=Path("results"))
    parser.add_argument("--rotate",action="store_true",help="rotate strategies through all seats for each seed")
    args = parser.parse_args()
    if not (2 <= len(args.player) <= 8 and min(args.n,args.jobs,args.timeout)>0 and args.retries>=0
            and 0 <= args.seed <= 2**32 - args.n):
        parser.error("invalid seat count, seed range, timeout or batch size")
    batch = args.output.resolve() / uuid.uuid4().hex
    batch.mkdir(parents=True)
    paths = [p.resolve() for p in args.player]
    def play(i):
        seed = args.seed + (i // len(paths) if args.rotate else i)
        offset = i % len(paths) if args.rotate else 0
        assigned = paths[offset:] + paths[:offset]
        for attempt in range(args.retries + 1):
            result = run(args.referee.resolve(), assigned, seed, batch / f"{i}-{attempt}", args.timeout)
            if result["status"] == "settled":
                return True
        return False
    with ThreadPoolExecutor(args.jobs) as pool:
        completed = sum(pool.map(play, range(args.n)))
    print(f"{completed}/{args.n} settled in {batch}")
    return int(completed != args.n)


if __name__ == "__main__":
    raise SystemExit(main())
