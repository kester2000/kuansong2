"""Compare strategies on historical first-person decision packets using closed-board labels."""
import argparse
import gzip
import json
from collections import Counter
from pathlib import Path

from review.field_routes import MOVES, advance, review
from runtime.process.player import decide, player

def classify(board, checkpoint, first):
    p=tuple(checkpoint["position"])
    rival=tuple(checkpoint["opponent"])
    phase=checkpoint["phase"]
    if first=="停":
        return "stop_capture" if p==rival and checkpoint["round"]>1 else "stop"
    if first not in MOVES:return "unknown"
    if phase==2:q=p
    elif phase==1:
        partners={tuple(a):tuple(b) for a,b,_,_ in board["portals"]}
        partners.update({tuple(b):tuple(a) for a,b,_,_ in board["portals"]})
        q=partners[p]
    else:
        edge=board["edges"][f"{p[0]},{p[1]}"]["上下左右".index(first)]
        if edge=="?":return "unknown"
        if edge=="x" or (edge=="h" and first!=checkpoint["last"]):
            return "wall_capture" if p==rival and checkpoint["round"]>1 else "wall"
        q=advance(p,MOVES[first])
    if list(q) in board["exits"]:return "exit"
    return "lands_on_rival" if q==rival and checkpoint["round"]>1 else "moves"

arg=argparse.ArgumentParser(description=__doc__)
arg.add_argument("capture", type=Path, help="directory of anonymized turns, board labels and decision packets")
arg.add_argument("strategies",nargs="+",type=Path)
arg.add_argument("--output",type=Path,required=True)
args=arg.parse_args()
root=args.capture
boards=json.loads((root/"boards/labels.json").read_text())
turns=json.loads((root/"anonymous-turns.json").read_text(encoding="utf-8-sig"))
prefixes=json.loads(gzip.decompress((root/"board-prefixes.json.gz").read_bytes()))
result={}
for game in turns:
    key=str(game["origin"])
    if key not in boards or key not in prefixes:continue
    board=boards[key]
    replay=review(game,board,checkpoints=True)
    if not replay["verified"]:continue
    checked=Counter()
    rows=[]
    for prefix in prefixes[key]:
        view=prefix["view"]
        at=f"{view['round']}.{view['step']}"
        position=replay["own_positions"].get(at)
        if not position or not position["observed"]:continue
        recorded=prefix["action"][0]
        if recorded!=position["observed"]:continue
        actual=classify(board,position,recorded)
        if actual=="unknown":checked["unknown_edge"]+=1
        elif (actual in ("wall","wall_capture"))!=position["actual_hit"]:
            checked["mismatch"]+=1
            continue
        else:checked["validated"]+=1
        choices={}
        for path in args.strategies:
            with player(path.resolve()) as handle:choice=decide(handle,view)["action"]
            choices[path.name]=dict(action=choice,first_step=classify(board,position,choice[0]))
        rows.append(dict(at=at,recorded=recorded,actual=actual,choices=choices))
    result[key]=dict(checked=checked,rows=rows)
args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
print({name:sum(item["checked"].get(name,0) for item in result.values()) for name in ("validated","unknown_edge","mismatch")})
