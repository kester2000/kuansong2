"""Check the human claim that a player prefers to remain within the current 3x3 block."""
import argparse
from collections import Counter
import json
from pathlib import Path

from review.field_routes import MOVES,advance,review


def block(position):
    return tuple((x-1)//3 for x in position)


def examine(games,boards):
    output={}
    for game in games:
        key=str(game["origin"])
        if key not in boards:continue
        board=boards[key]["board"]
        sides={}
        for seat,role in [(game["own"],"宽松"),(1-game["own"],"黑桃三")]:
            replay=review({**game,"own":seat},board,checkpoints=True)
            if not replay["verified"]:raise ValueError(f"unverified board {key}")
            counts=Counter()
            choices=[]
            for stamp,p in replay["own_positions"].items():
                chosen=p["observed"]
                if p["phase"] or chosen not in MOVES:continue
                origin=tuple(p["position"])
                edges=board["edges"][f"{origin[0]},{origin[1]}"]
                if "?" in edges:
                    counts["unknown_edges"]+=1
                    continue
                open_dirs=[d for d,e in zip(MOVES,edges) if e=="o" or (e=="h" and d==p["last"])]
                if (chosen in open_dirs)==p["actual_hit"]:
                    counts["map_receipt_disagrees"]+=1
                    continue
                if p["actual_hit"]:continue
                inside=[d for d in open_dirs if block(advance(origin,MOVES[d]))==block(origin)]
                if not inside or len(inside)==len(open_dirs):continue
                choices.append(dict(at=stamp,position=origin,same_block=chosen in inside,
                                    available_same=len(inside),available_total=len(open_dirs)))
            sides[role]=dict(choices=choices,excluded=counts)
        output[key]=sides
    summary={}
    for role in ("宽松","黑桃三"):
        rows=[r for sides in output.values() for r in sides[role]["choices"]]
        summary[role]=dict(opportunities=len(rows),same_block=sum(r["same_block"] for r in rows),
                           expected_for_uniform_open=sum(r["available_same"]/r["available_total"] for r in rows))
    return dict(summary=summary,games=output)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("matches","routes","output"):p.add_argument(arg,type=Path)
    a=p.parse_args()
    games=json.loads(a.matches.read_text(encoding="utf-8-sig"))["games"]
    boards=json.loads(a.routes.read_text(encoding="utf-8"))
    report=examine(games,boards)
    a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report["summary"],ensure_ascii=True))
