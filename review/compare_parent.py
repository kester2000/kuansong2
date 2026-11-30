"""Replay an isolated parent on the same seat and compare its first changed decision."""
import argparse
from pathlib import Path
import tempfile

from bench.adaptive_round import read, write
from bench.selection import binary_hash
from relay.session import run
from review.paired_decision import first_difference, reproduce, trace


def compare(gate, cases, parent, referee):
    config = read(gate/"manifest.json")
    children = {Path(p).name:Path(p) for p in config["players"]}
    candidate = Path(config["candidate"]).name
    renderer = Path("bench/public_sheet_renderer.py").resolve()
    result = {}
    for label, case in cases.items():
        seed, seat = case["seed"], case["seat"]
        rows = read(gate/f"{seed}.json")
        if rows["direct"]:
            raise ValueError("this comparison requires a fixed opponent")
        child = next(g for g in rows["games"] if g["order"][seat-1] == candidate)
        history = reproduce(referee,config,children,child,seed,seat)
        order = [parent if n==candidate else children[n] for n in child["order"]]
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch)/"game"
            game = run(referee,order,seed,folder,360,renderer)
            if (game["status"]!="settled" or game["faults"] or game["opening_pool_size"]!=16
                    or any(game[k]!=v for k,v in config["environment"].items())
                    or any(game["strategies"][str(i)]["sha256"]!=binary_hash(p)
                           for i,p in enumerate(order,1))):
                raise ValueError("unexpected replay inputs")
            original = trace(folder,seat)
        choices = [a["action"] for _,a in history]
        parent_choices = [a["action"] for _,a in original]
        row = dict(seed=seed,seat=seat,parent=parent.name,parent_hash=binary_hash(parent),
                   parent_raw=game["scores"],child_raw=child["raw"],same_choices=choices==parent_choices)
        if choices != parent_choices:
            row["first_difference"] = first_difference(history,original)
        result[label] = row
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for field in ("gate","cases","parent","referee","output"):
        parser.add_argument(field,type=Path)
    args=parser.parse_args()
    write(args.output,compare(args.gate,read(args.cases),args.parent.resolve(),args.referee.resolve()))
