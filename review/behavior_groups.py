"""Group compiled versions by their actual actions on the same historical seats."""
import argparse
from collections import defaultdict
import gzip
import hashlib
import json
from pathlib import Path

from runtime.process.player import decide, player


def compare(snapshots, games, strategies):
    sizes = {str(g["origin"]):g["size"] for g in games}
    samples = defaultdict(list)
    for key, packets in snapshots.items():
        samples[sizes[key]].append((key, packets))
    report = {}
    for size, matches in sorted(samples.items()):
        groups = defaultdict(list)
        choices = {}
        for strategy in strategies:
            actions = []
            for _, packets in sorted(matches):
                with player(strategy.resolve()) as proc:
                    actions.extend(decide(proc,packet["view"])["action"] for packet in packets)
            digest = hashlib.sha256(json.dumps(actions,ensure_ascii=False).encode()).hexdigest()
            groups[digest].append(strategy.name)
            choices[strategy.name] = actions
        distances = {}
        for i, name in enumerate(choices):
            distances[name] = {other:sum(a!=b for a,b in zip(choices[name],choices[other]))
                               for other in list(choices)[:i]}
        report[str(size)] = dict(games=len(matches),decisions=sum(len(x) for _,x in matches),
                                 groups=dict(groups),different_actions=distances)
    return report


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("packets",type=Path)
    p.add_argument("turns",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("strategies",nargs="+",type=Path)
    args=p.parse_args()
    report=compare(json.loads(gzip.decompress(args.packets.read_bytes())),
                   json.loads(args.turns.read_text(encoding="utf-8-sig")),args.strategies)
    args.output.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print([(k,v["games"],v["decisions"],len(v["groups"])) for k,v in report.items()])
