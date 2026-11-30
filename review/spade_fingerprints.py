"""Test in-block tile hypotheses with only the published pool, moves and terrain receipts."""
import argparse
import gzip
import json
from pathlib import Path

from review.field_routes import MOVES
from review.spade_blocks import load_catalog


EDGES=dict(zip("上下左右",("top","bottom","left","right")))


def compatible(tone,ground):
    if tone=="?":return True
    if tone=="T":return ground=="陷阱"
    if tone=="G":return ground in ("树丛","浆果丛","陷阱")
    if tone=="W":return ground in ("水洼","传送门","单向传送门")
    return ground not in ("树丛","浆果丛","陷阱","水洼","传送门","单向传送门","逃生舱")


def move(cells,state,action,blocked,tone,sprint):
    p,phase=state
    current=cells[p]
    if phase:
        if blocked:return []
        if phase==2:return [(p,1)] if tone in (".","?") else []
        dest=current["ground"].get("portal_to")
        if not dest:return []
        q=(dest["y"],dest["x"])
        return [(q,0)] if compatible(tone,cells[q]["ground"]["type"]) else []
    dy,dx=MOVES[action]
    q=(p[0]+dy,p[1]+dx)
    edge=current[EDGES[action]]["type"]
    door=edge.startswith("门")
    open_edge=edge=="空" or (edge=="树篱" and sprint)
    if blocked:
        # An outward-facing edge can be closed by the adjacent block.
        return [(p,0)] if q not in cells or door or not open_edge else []
    if q not in cells or (not door and not open_edge):return []
    tile=cells[q]["ground"]["type"]
    if not compatible(tone,tile):return []
    return [(q,0),(q,2)] if tile in ("传送门","单向传送门") else [(q,0)]


def infer(pool,catalog,turns,role,until):
    candidates={ident:{((r,c),0) for r in range(3) for c in range(3)} for ident in pool}
    tables={ident:{(x["pos"]["y"],x["pos"]["x"]):x for x in catalog[ident]["cells"]} for ident in pool}
    observations=0
    for t in turns:
        if t["s"]!=role:continue
        last=None
        for i,action in enumerate(t["m"]+t["hit"]):
            if t["move_seconds"][i]>until:break
            blocked=i==len(t["m"])
            tone=None if blocked else t["terrain"][i]
            for ident,states in candidates.items():
                candidates[ident]={new for s in states for new in
                                   move(tables[ident],s,action,blocked,tone,action==last)}
            last=action
            observations+=1
    return dict(public_attempts=observations,
                candidates={k:sorted({(p[0]+1,p[1]+1) for p,phase in states})
                            for k,states in candidates.items() if states})


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("games","packets","catalog","output"):p.add_argument(n,type=Path)
    args=p.parse_args()
    games=json.loads(args.games.read_text(encoding="utf-8-sig"))["games"]
    packets=json.loads(gzip.decompress(args.packets.read_bytes()))
    catalog=load_catalog(args.catalog)
    cases={5986:[113,261,319],6060:[240],6100:[505,609],6641:[101,251,266]}
    result={}
    for g in games:
        if g["origin"] not in cases:continue
        key=str(g["origin"])
        pool=packets[key][0]["view"]["block_pool"]
        result[key]={time:{label:infer(pool,catalog,g["turns"],seat,time) for label,seat in
                           (("宽松",g["own"]),("黑桃三",1-g["own"]))} for time in cases[g["origin"]]}
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print({k:{t:len(roles["宽松"]["candidates"]) for t,roles in group.items()} for k,group in result.items()})
