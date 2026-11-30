"""Confirm the mixed-league selection on disjoint maps against each incumbent."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import time

from bench.adaptive_round import read, write
from bench.field_challenge import challenge
from bench.theme_finals import PAIRS
from bench.theme_league import PLAYERS, REFEREE


def verify(root, report, count, jobs, label, seed, referee, series="mixed-finals", recent_rounds=3):
    destination = root/"confirmation"/label
    recent = sorted((root/series).glob("g*/report.json"))
    recent = [read(p) for p in recent if int(p.parent.name[1:]) <= report["generation"]][-recent_rounds:]
    entrants = set(report["ranking"])
    # Compare exactly the same mixed rounds for each candidate and its incumbent.
    # The final mixed round is mandatory; previous appearances add weight.
    selected = {}
    for size, (incumbent, tuned) in PAIRS.items():
        gains = {}
        for candidate in entrants:
            if candidate == incumbent:
                continue
            matches = [r["lane_means"][candidate][str(size)]-r["lane_means"][incumbent][str(size)]
                       for r in recent if candidate in r["lane_means"]]
            gains[candidate] = sum(matches)/len(recent)
        candidate = min(gains, key=lambda n:(-gains[n],n!=tuned,n))
        selected[str(size)] = dict(candidate=candidate,incumbent=incumbent,
                                   practice_gain=gains[candidate],count=count[size],
                                   first_seed=seed+size*10000)
    plan = dict(mixed_generation=report["generation"], selected=selected)
    if (destination/"selection.json").exists() and read(destination/"selection.json") != plan:
        raise ValueError("frozen confirmation has changed")
    write(destination/"selection.json",plan)
    def evaluate(size):
        selection=selected[str(size)]
        candidate=selection["candidate"]
        incumbent=selection["incumbent"]
        path=root/"players"/candidate
        if not path.is_file():
            path=PLAYERS/candidate
        rivals=[PLAYERS/n for n in ("kuansong_field_earlier_sparring","kuansong_2026_11_25_v54",
                                    "kuansong_11_23","greedy_walk")]
        folder=destination/f"size-{size}"
        challenge(path,PLAYERS/incumbent,rivals,size,selection["first_seed"],count[size],
                  jobs,folder,referee)
        return str(size),read(folder/"report.json")
    with ThreadPoolExecutor(3) as pool:
        results=dict(pool.map(evaluate,PAIRS))
    write(destination/"report.json",dict(plan=plan,results=results))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--jobs",type=int,default=2,help="concurrent games per lane")
    parser.add_argument("--final",action="store_true")
    parser.add_argument("--referee",type=Path,default=REFEREE)
    parser.add_argument("--four-islands-at",help="freeze the four-island roster at this time with UTC offset")
    parser.add_argument("--joint-generation",type=int,help="confirm a completed all-islands joint selection")
    parser.add_argument("--last-round-only",action="store_true",help="select the lane leaders from the named joint round alone")
    args=parser.parse_args()
    root=args.root.resolve()
    if args.last_round_only and not args.joint_generation:
        parser.error("last-round-only requires a joint generation")
    if args.joint_generation:
        if args.joint_generation<1 or args.final or args.four_islands_at:
            parser.error("joint generation requires a separate selection")
        result=root/"all-islands"/f"g{args.joint_generation:03}"/"report.json"
        while not result.is_file():
            time.sleep(25)
        verify(root,read(result),{2:256,3:96,4:64},args.jobs,f"joint-{args.joint_generation}",
               211000000+args.joint_generation*100000,args.referee.resolve(),"all-islands",
               recent_rounds=1 if args.last_round_only else 3)
    elif args.four_islands_at:
        freeze=datetime.fromisoformat(args.four_islands_at)
        if freeze.tzinfo is None or args.final:
            parser.error("four-island selection requires an explicit timezone and its own checkpoint")
        while time.time()<freeze.timestamp():
            time.sleep(max(0,min(30,freeze.timestamp()-time.time())))
        series="handover-island"
        eligible=sorted(p for p in (root/series).glob("g*/report.json") if p.stat().st_mtime<=freeze.timestamp())
        if not eligible:
            raise ValueError("no completed four-island tournament by the frozen time")
        verify(root,read(eligible[-1]),{2:384,3:128,4:96},args.jobs,"four-islands",202000000,
               args.referee.resolve(),series)
    else:
        source=root/"mixed-finals"/("final.json" if args.final else "g001/report.json")
        while not source.is_file():
            time.sleep(30)
        verify(root,read(source),{2:384,3:128,4:96} if args.final else {2:192,3:64,4:48},
               args.jobs,"final" if args.final else "early",201000000 if args.final else 200000000,
               args.referee.resolve())
