"""Compare a frozen challenger and the live seat policy on fresh, paired referee seeds."""
import argparse
import fcntl
import json
import random
import statistics
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bench.adaptive_round import read, write
from bench.selection import binary_hash
from bench.zero_sum import zero_sum_scores
from relay.session import run


def challenge(candidate, incumbent, rivals, size, seed, count, jobs, output,
              referee=Path("build/linux/kuansong_cli"), original=None):
    if size < 2 or size > 8 or len(rivals) < size - 1 or count < 2 or jobs < 1:
        raise ValueError("invalid field challenge configuration")
    output.mkdir(parents=True,exist_ok=True)
    with (output/"challenge.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        return _challenge_locked(candidate, incumbent, rivals, size, seed, count, jobs, output, referee, original)


def _challenge_locked(candidate, incumbent, rivals, size, seed, count, jobs, output, referee, original):
    binaries = [path.resolve(strict=True) for path in [candidate, incumbent, *rivals]]
    candidate, incumbent, *rivals = binaries
    hashes = {str(path): binary_hash(path) for path in binaries}
    if len(set(hashes.values())) != len(binaries):
        raise ValueError("require distinct strategy binaries")
    referee = referee.absolute()
    if not referee.is_file():
        raise ValueError("missing referee")
    renderer = Path("bench/public_sheet_renderer.py").resolve(strict=True)
    env = [referee, referee.parent/"plugins/long_night/libgame.so", renderer,
           referee.parent/"libbot_core.so", referee.parent/"match_game_runner"]
    env_keys = ["referee_sha256","plugin_sha256","public_sheet_renderer_sha256","core_sha256","game_runner_sha256"]
    inputs = dict(players=hashes, candidate=str(candidate), incumbent=str(incumbent),
                  rivals=list(map(str,rivals)), size=size, first_seed=seed, seeds=count,
                  environment={key:binary_hash(path) for key,path in zip(env_keys,env)})
    manifest = output/"manifest.json"
    previous = read(manifest) if manifest.exists() else None
    if original is not None:
        if size < 3 or original.resolve() == output.resolve() or read(original/"manifest.json") != inputs:
            raise ValueError("the original rotations must match the frozen multiplayer comparison")
    swap_seats = size > 2 and (previous is None or "seat_order" in previous or original is not None)
    if swap_seats:
        inputs["seat_order"] = "swap_candidate_incumbent"
    if previous is not None and previous != inputs:
        raise ValueError("changed inputs for a frozen holdout")
    write(manifest,inputs)
    def evaluate(i):
        board_seed = seed+i
        record = output/f"{board_seed}.json"
        if record.exists():
            return json.loads(record.read_text())
        direct = i % 2 == 0
        saved = None
        if original is not None:
            source = original/f"{board_seed}.json"
            while not source.exists():
                with (original/"challenge.lock").open("r") as producer:
                    try:
                        fcntl.flock(producer,fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        pass
                    else:
                        if not source.exists():
                            raise FileNotFoundError(f"resume the original comparison to produce {source}")
                time.sleep(5)
            saved = read(source)
            if saved["seed"] != board_seed or saved["direct"] != direct:
                raise ValueError("original map does not match the frozen schedule")
        offset = i//2 % len(rivals)
        fixed = (rivals[offset:]+rivals[:offset])[:size-1]
        games = []
        gain = []
        def play(lineup, slot, saved_game=None):
            order=lineup[slot:]+lineup[:slot]
            if saved_game is not None:
                if saved_game["order"] != [p.name for p in order] or set(saved_game["raw"]) != {str(s+1) for s in range(size)}:
                    raise ValueError("original seat rotation or scores do not match")
                games.append(saved_game)
                scores=zero_sum_scores(saved_game["raw"])
                return {p:scores[str(host)] for host,p in enumerate(order,1)}
            with tempfile.TemporaryDirectory(prefix="field-gate-") as scratch:
                # This wall-clock watchdog covers the entire match. Each seat
                # still has the normal live per-decision deadline.
                result=run(referee,order,board_seed,Path(scratch)/"game",360,renderer,record_trace=False)
            if result["status"]!="settled" or result["faults"]:
                diagnostic = dict(seed=board_seed,order=[p.name for p in order],status=result["status"],
                                  faults=result["faults"],error=result.get("error"),decisions=result["decisions"],
                                  profile=result["profile"])
                with (output/"failed-matches.jsonl").open("a",encoding="utf-8") as log:
                    print(json.dumps(diagnostic,ensure_ascii=False),file=log)
                raise RuntimeError(f"unsettled holdout {board_seed}: {diagnostic}")
            if any(result[k]!=v for k,v in inputs["environment"].items()):
                raise ValueError("referee or renderer changed within holdout")
            for host,path in enumerate(order,1):
                if result["strategies"][str(host)]["sha256"]!=hashes[str(path)]:
                    raise ValueError("strategy changed within holdout")
            scores=zero_sum_scores(result["scores"])
            games.append(dict(order=[p.name for p in order],raw=result["scores"]))
            return {p:scores[str(host)] for host,p in enumerate(order,1)}
        for slot in range(size):
            if direct:
                points=play([candidate,incumbent,*fixed[:size-2]],slot,saved["games"][slot] if saved else None)
                gain.append(points[candidate]-points[incumbent])
                if swap_seats:
                    points=play([incumbent,candidate,*fixed[:size-2]],slot)
                    gain.append(points[candidate]-points[incumbent])
            else:
                trial=play([candidate,*fixed],slot,saved["games"][2*slot] if saved else None)[candidate]
                base=play([incumbent,*fixed],slot,saved["games"][2*slot+1] if saved else None)[incumbent]
                gain.append(trial-base)
        row=dict(seed=board_seed, direct=direct, gain=statistics.mean(gain), games=games)
        write(record,row)
        return row
    with ThreadPoolExecutor(jobs) as pool:
        rows=list(pool.map(evaluate,range(count)))
    report = summarize(inputs, rows)
    write(output/"report.json",report)
    print(json.dumps({k:v for k,v in report.items() if k!="inputs"}),flush=True)


def summarize(inputs, rows):
    count = inputs["seeds"]
    if len(rows) != count:
        raise ValueError("incomplete seed rotations")
    diffs=[r["gain"] for r in rows]
    mean=statistics.mean(diffs)
    groups={name:statistics.mean(r["gain"] for r in rows if r["direct"]==direct)
            for direct,name in [(True,"head_to_head"),(False,"same_opponents")]}
    # Resample entire seat rotations within their scheduled matchup type.
    rng=random.Random(inputs["first_seed"])
    strata=[[r["gain"] for r in rows if r["direct"]==d] for d in [True,False]]
    means=sorted(sum(sum(rng.choices(s,k=len(s))) for s in strata)/len(rows) for _ in range(10000))
    low=means[49]  # One-sided 99.5% bootstrap lower bound for this challenge.
    return dict(seeds=count,games=sum(len(r["games"]) for r in rows),mean_gain=mean,
                by_matchup=groups,lower_995=low,changed_seeds=sum(d!=0 for d in diffs),
                pass_gate=low>0 and min(groups.values())>=0,inputs=inputs)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ["candidate","incumbent","output"]:
        p.add_argument(name,type=Path)
    p.add_argument("--rivals",type=Path,nargs="+",required=True)
    p.add_argument("--referee", type=Path, default=Path("build/linux/kuansong_cli"))
    for name in ["size","seed","count","jobs"]:
        p.add_argument("--"+name,type=int,required=True)
    challenge(**vars(p.parse_args()))
