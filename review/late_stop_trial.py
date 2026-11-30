#!/usr/bin/env python3
"""Compare scores and turn counts against the public action sequence from game 6748."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import statistics
import sys
import tempfile


def opponent():
    for line in sys.stdin:
        view = json.loads(line)
        moves = {1: "左左", 2: "下", 20: "下下下下右"}.get(view["round"], "")
        step = view["step"]
        action = moves[step] if step < len(moves) else "停止"
        event = view["event_id"]
        response = dict(version=1, event_id=event, action=action,
                        trace=dict(candidates=[dict(action=action, score=0)], rejected=[], evidence=[event],
                                   expected="按固定公开行动序列进行对照。"))
        print(json.dumps(response, ensure_ascii=False), flush=True)


def compare(args):
    from bench.adaptive_round import read, write
    from bench.selection import binary_hash
    from bench.theme_league import RENDERER
    from bench.zero_sum import zero_sum_scores
    from relay.session import run
    from review.paired_decision import trace
    fixture = Path(__file__).resolve()
    versions = [args.parent.resolve(), args.candidate.resolve()]
    referee = args.referee.resolve()
    inputs = dict(first_seed=args.seed, maps=args.maps, referee=binary_hash(referee),
                  plugin=binary_hash(referee.parent/"plugins/long_night/libgame.so"),
                  renderer=binary_hash(RENDERER), fixture=binary_hash(fixture),
                  versions={p.name:binary_hash(p) for p in versions})
    manifest = args.output/"manifest.json"
    if manifest.exists() and read(manifest)!=inputs:
        raise ValueError("trial inputs changed")
    write(manifest, inputs)

    def simulate(task):
        seed, seat, version = task
        file = args.output/str(seed)/f"{seat}-{version.name}.json"
        if file.exists(): return read(file)
        players = [version,fixture] if seat==1 else [fixture,version]
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)/"match"
            game = run(referee, players, seed, folder, 360, RENDERER)
            if (game["faults"] or game["status"]!="settled" or game["opening_pool_size"]!=16
                    or game["plugin_sha256"]!=inputs["plugin"] or game["referee_sha256"]!=inputs["referee"]
                    or game["public_sheet_renderer_sha256"]!=inputs["renderer"]
                    or game["strategies"][str(seat)]["sha256"]!=inputs["versions"][version.name]
                    or game["strategies"][str(3-seat)]["sha256"]!=inputs["fixture"]):
                raise ValueError(f"invalid trial at {seed}, seat {seat}: {game.get('error',game['faults'])}")
            frames = [trace(folder, i) for i in (1,2)]
            turns = [v["round"] for history in frames for v,_ in history]
            triggers = [[v["round"],v["step"]] for v,r in frames[seat-1] if "区块首访分都算给对方" in r["trace"]["expected"]]
            row = dict(seed=seed, seat=seat, version=version.name, scores=game["scores"],
                       zero_sum=zero_sum_scores(game["scores"])[str(seat)], rounds=max(turns), decisions=game["decisions"],
                       triggered=triggers)
        write(file,row)
        return row

    tasks = [(n,s,v) for n in range(args.seed,args.seed+args.maps) for s in (1,2) for v in versions]
    with ThreadPoolExecutor(args.jobs) as pool:
        rows = {(r["seed"],r["seat"],r["version"]):r for r in pool.map(simulate,tasks)}
    stats = {}
    for s in (1,2):
        pairs = [(rows[n,s,versions[0].name],rows[n,s,versions[1].name]) for n in range(args.seed,args.seed+args.maps)]
        stats[s] = dict(pairs=len(pairs), trigger_boards=sum(bool(b["triggered"]) for a,b in pairs),
                        earlier=sum(b["rounds"]<a["rounds"] for a,b in pairs), later=sum(b["rounds"]>a["rounds"] for a,b in pairs),
                        mean_rounds=[statistics.mean(r[i]["rounds"] for r in pairs) for i in (0,1)],
                        zero_sum_gain=statistics.mean(b["zero_sum"]-a["zero_sum"] for a,b in pairs),
                        changed_outcomes=sum(a["zero_sum"]!=b["zero_sum"] for a,b in pairs))
    write(args.output/"report.json",dict(inputs=inputs,stats=stats,games=len(rows),rows=list(rows.values())))
    print(json.dumps(stats),flush=True)


if __name__ == "__main__":
    if len(sys.argv)==1:
        opponent()
    else:
        p=argparse.ArgumentParser(description=__doc__)
        for field in ("parent","candidate","referee","output"): p.add_argument(field,type=Path)
        p.add_argument("--seed",type=int,required=True)
        p.add_argument("--maps",type=int,required=True)
        p.add_argument("--jobs",type=int,default=2)
        compare(p.parse_args())
