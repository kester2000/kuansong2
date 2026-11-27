"""Compare native seats on recorded first-person prompts, resetting memory after disagreement."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import gzip
import json
from pathlib import Path

from runtime.process.player import decide, player


def replay(binary, packets):
    games={}
    for game, turns in packets.items():
        rows=[]
        with ExitStack() as stack:
            handle=None
            for packet in turns:
                if handle is None:
                    handle=stack.enter_context(player(binary.resolve()))
                view=packet["view"]
                reply=decide(handle,view)
                rows.append(dict(round=view["round"],step=view["step"],action=reply["action"],
                                 recorded=packet["action"],reason=reply["trace"]["expected"]))
                if reply["action"]!=packet["action"]:
                    stack.close()
                    handle=None
        games[game]=rows
    return binary.name,games


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packets",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("players",type=Path,nargs="+")
    args=parser.parse_args()
    packets=json.loads(gzip.decompress(args.packets.read_bytes()))
    with ThreadPoolExecutor(3) as pool:
        report=dict(pool.map(lambda p:replay(p,packets),args.players))
    args.output.write_text(json.dumps(report,ensure_ascii=False)+"\n",encoding="utf-8")
    print({p:sum(x["action"]!=x["recorded"] for rows in games.values() for x in rows) for p,games in report.items()})
