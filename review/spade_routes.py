"""Reconstruct Black Spade Three's verified duel routes from the two postgame panels."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from PIL import Image
from review.field_routes import review


# Seat 0, seat 1 in the opening panel followed by both in the closing panel.
MARKERS = {
    "5986": ([[6,5],[5,8]], [[6,6],[6,6]]),
    "6060": ([[4,3],[6,6]], [[4,5],[4,5]]),
    "6100": ([[8,5],[2,6]], [[8,3],[6,8]]),
    "6202": ([[6,4],[1,8]], [[2,7],[2,7]]),
    "6613": ([[7,4],[3,7]], [[7,1],[2,5]]),
    "6641": ([[5,6],[3,5]], [[5,8],[5,8]]),
}


def board_for(crop,markers):
    with Image.open(crop) as source:
        image=source.convert("RGB")
    if image.size != (1186,572):
        raise ValueError(f"unexpected postgame crop at {crop}")
    gates=defaultdict(list)
    exits=[]
    edges={}
    colors={(255,255,255):"o",(0,0,0):"x",(0,240,119):"h"}
    for r in range(9):
        for c in range(9):
            color=image.getpixel((73+60*c,56+60*r))
            x,y=56+60*c,37+60*r
            edges[f"{r+1},{c+1}"]="".join(colors.get(image.getpixel((x+30*dx,y+30*dy)),"?")
                                              for dy,dx in ((-1,0),(1,0),(0,-1),(0,1)))
            if color in ((115,48,154),(133,99,255)):
                gates[r//3,c//3].append(([r+1,c+1],color==(115,48,154)))
            if color==(255,219,96):
                exits.append([r+1,c+1])
    pairs=[]
    for group in gates.values():
        (a,on_a),(b,on_b)=group
        pairs.append([a,b,on_a,on_b])
    return dict(start=markers[0],end=markers[1],portals=pairs,exits=exits,edges=edges)


def analyze(games, folder):
    out={}
    for game in games:
        key=str(game["origin"])
        if key not in MARKERS or not (folder/f"{key}.png").is_file():
            continue
        board=board_for(folder/f"{key}.png",MARKERS[key])
        views=[review({**game,"own":seat},board,checkpoints=True) for seat in (0,1)]
        if not all(v["verified"] for v in views):
            raise ValueError(f"ending disagrees at {key}")
        turns=[]
        for t in game["turns"]:
            views_at=views[t["s"]]["own_positions"]
            steps=[views_at[f"{t['r']}.{i}"] for i in range(len(t["m"])+1)]
            turns.append(dict(round=t["r"],role="宽松" if t["s"]==game["own"] else "黑桃三",
                              moves=t["m"],wall=t["hit"],stop=t["stop"],capture=t["capture"],
                              escape=t["escape"],route=[p["position"] for p in steps],
                              in_transit=[p["phase"] for p in steps],other=steps[0]["opponent"],
                              sounds=[dict(step=i,source=steps[i]["position"]) for i in t["sound"]],
                              move_seconds=t.get("move_seconds",[])))
        out[key]=dict(board=board,verified=True,turns=turns)
    return out


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ("games","maps","output"):
        parser.add_argument(arg,type=Path)
    args=parser.parse_args()
    source=json.loads(args.games.read_text(encoding="utf-8-sig"))
    out=analyze(source["games"],args.maps)
    args.output.write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("verified",list(out))
