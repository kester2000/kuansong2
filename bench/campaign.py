"""Run fully seat-balanced experiments up to a timestamp, rereading the lineup file between blocks."""
import argparse
import json
import random
import shutil
import tarfile
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from relay.session import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schedule", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    limit = parser.add_mutually_exclusive_group(required=True)
    limit.add_argument("--until", type=datetime.fromisoformat)
    limit.add_argument("--seeds", type=int)
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--replay-every", type=int, default=1,
                        help="save one in N replays plus every abnormal game; always retain all scores")
    args = parser.parse_args()
    if (args.until and not args.until.tzinfo) or min(args.jobs, args.replay_every) < 1 or (args.seeds is not None and args.seeds < 1):
        parser.error("require a zoned deadline and positive worker count")
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    referee = Path("build/linux/kuansong_cli").resolve(strict=True)
    renderer = Path(__file__).with_name("public_sheet_renderer.py").resolve()
    with tempfile.TemporaryDirectory(prefix="night-arena-") as temp:
        def play(job):
            name, seed, offset, order = job
            folder = root / name / f"{seed}-{offset}"
            record = folder / "result.json"
            if record.exists():
                return json.loads(record.read_text())
            scratch = Path(temp) / name / folder.name
            result = run(referee, order, seed, scratch, 300, renderer)
            folder.mkdir(parents=True, exist_ok=True)
            retain = random.Random(f"{name}/{seed}/{offset}").randrange(args.replay_every) == 0
            if retain or result["faults"] or result["status"] != "settled":
                with tarfile.open(folder / "replay.tgz", "w:gz", compresslevel=1) as archive:
                    for item in scratch.iterdir():
                        if item.name != "result.json":
                            archive.add(item, arcname=item.name)
            shutil.copyfile(scratch / "result.json", folder / "result.tmp")
            (folder / "result.tmp").replace(record)
            shutil.rmtree(scratch)
            return result

        with ThreadPoolExecutor(args.jobs) as workers:
            while args.until is None or time.time() < args.until.timestamp():
                plan = json.loads(args.schedule.read_text(encoding="utf-8-sig"))
                start = plan["seed"]
                # Resume at each lineup's first incomplete rotation.
                jobs = []
                for name, entries in plan["lineups"].items():
                    players = [Path(p).resolve(strict=True) for p in entries]
                    if not 2 <= len(players) <= 8:
                        raise ValueError("unsupported seat count")
                    seed = start
                    while all((root / name / f"{seed}-{i}" / "result.json").exists() for i in range(len(players))):
                        seed += 1
                    if args.seeds is not None and seed >= start + args.seeds:
                        continue
                    random.Random(seed).shuffle(players)
                    for i in range(len(players)):
                        jobs.append((name, seed, i, players[i:] + players[:i]))
                if not jobs and plan["lineups"] and args.seeds is not None:
                    return
                if not jobs:
                    raise ValueError("empty schedule")
                results = list(workers.map(play, jobs))
                print(datetime.now().isoformat(), len(jobs), "completed,",
                      sum(r["status"] != "settled" or bool(r["faults"]) for r in results),
                      "with faults or missing settlement", flush=True)


if __name__ == "__main__":
    main()
