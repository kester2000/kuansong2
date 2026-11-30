"""Measure what wall receipts add to relative localization along the verified real routes."""
import argparse
import gzip
import json
from pathlib import Path

from review.field_routes import MOVES,advance,displacement,signs
from review.spade_blocks import load_catalog
from review.spade_fingerprints import EDGES,compatible

REVERSE=dict(zip("上下左右","下上右左"))


def translate(p,shift,actor):
    sign=1 if actor==0 else -1
    return tuple((v-1+sign*d)%9+1 for v,d in zip(p,shift))


def catalogue_shifts(pool,catalog,eligible,tones,edges):
    all_tiles=(1<<len(pool))-1
    notes=[[],[]]
    for actor in (0,1):
        for p in set(tones[actor]) | {k[0] for k in edges[actor]}:
            observed=[(d,sprint,blocked) for (pos,d,sprint),blocked in edges[actor].items() if pos==p]
            allowed=[0]*9
            for bit,ident in enumerate(pool):
                for tile in catalog[ident]["cells"]:
                    r,c=tile["pos"]["y"],tile["pos"]["x"]
                    if p in tones[actor] and not compatible(tones[actor][p],tile["ground"]["type"]):continue
                    fits=True
                    for d,sprint,blocked in observed:
                        dy,dx=MOVES[d]
                        if not (0<=r+dy<3 and 0<=c+dx<3):continue
                        wall=tile[EDGES[d]]["type"]
                        if wall.startswith("门"):continue
                        if blocked==(wall=="空" or (wall=="树篱" and sprint)):
                            fits=False
                            break
                    if fits:allowed[r*3+c]|=1<<bit
            notes[actor].append((p,allowed))
    def fit(slots,group,dy,dx):
        for (r,c),allowed in group:
            y,x=(r-1+dy)%9,(c-1+dx)%9
            i=y//3*3+x//3
            slots[i]&=allowed[y%3*3+x%3]
            if not slots[i]:return False
        return True
    grids=[]
    for r in range(3):
        for c in range(3):
            slots=[all_tiles]*9
            if fit(slots,notes[1],r,c):grids.append((r,c,slots))
    offsets={s for s in eligible if any(fit(slots.copy(),notes[0],r+s[0],c+s[1]) for r,c,slots in grids)}
    if (0,0) not in offsets:raise ValueError("public catalogue removed the observed alignment")
    return offsets


def evaluate(game,case,pool,catalog):
    # We reconstruct how the human listener could compare the two translated
    # trails, conditional on their true portal paths. Each actor's position
    # within its own route is fixed. Only the relative offset varies.
    possible={(r,c) for r in range(9) for c in range(9)}
    edges_possible=possible.copy()
    tones=[{},{}]
    edges=[{},{}]
    checkpoints=[]
    for raw,turn in zip(game["turns"],case["turns"]):
        actor=0 if turn["role"]=="宽松" else 1
        other=1-actor
        route=[tuple(p) for p in turn["route"]]
        listener=tuple(turn["other"])
        last=None
        for i,direction in enumerate(raw["m"]+raw["hit"]):
            start=route[i]
            blocked=i==len(raw["m"])
            q=start if blocked else route[i+1]
            phase=turn["in_transit"][i]
            if not phase:
                edge=case["board"]["edges"][f"{start[0]},{start[1]}"][list(MOVES).index(direction)]
                sprint=direction==last
                if edge!="?" and blocked==(edge=="x" or (edge=="h" and not sprint)):
                    edges_possible={s for s in edges_possible
                                    if edges[other].get((translate(start,s,actor),direction,sprint),blocked)==blocked}
                    edges[actor][start,direction,sprint]=blocked
                    edges[actor][advance(start,MOVES[direction]),REVERSE[direction],sprint]=blocked
            if not blocked:
                tone=raw["terrain"][i]
                if tone=="T":tone="G"
                if phase!=2 and tone in ".GW":
                    possible={s for s in possible if tones[other].get(translate(q,s,actor),tone)==tone}
                    tones[actor][q]=tone
                if actor==0 and i+1 in raw["sound"]:
                    bearing=signs(displacement(listener,q))
                    possible={s for s in possible if signs(displacement(listener,translate(q,s,actor)))==bearing}
                last=direction
            edges_possible &= possible
            if (0,0) not in edges_possible:
                raise ValueError(f"actual translation lost in game {game['origin']} at {turn['round']}.{i+1}")
            row=dict(round=turn["round"],role=turn["role"],step=i+1,blocked=blocked,
                     base=len(possible),also_walls=len(edges_possible))
            if actor==0 and (i+1==len(raw["m"]+raw["hit"]) or i+1 in raw["sound"]):
                row["also_catalog"]=len(catalogue_shifts(pool,catalog,edges_possible,tones,edges))
            checkpoints.append(row)
    return checkpoints


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for field in ("games","routes","packets","catalog","output"):p.add_argument(field,type=Path)
    args=p.parse_args()
    games=json.loads(args.games.read_text(encoding="utf-8-sig"))["games"]
    routes=json.loads(args.routes.read_text(encoding="utf-8"))
    packets=json.loads(gzip.decompress(args.packets.read_bytes()))
    catalog=load_catalog(args.catalog)
    result={str(g["origin"]):evaluate(g,routes[str(g["origin"])],
            packets[str(g["origin"])][0]["view"]["block_pool"],catalog) for g in games if str(g["origin"]) in routes}
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print({k:(rows[-1]["base"],rows[-1]["also_walls"]) for k,rows in result.items()})
