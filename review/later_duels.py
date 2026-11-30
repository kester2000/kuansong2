"""Recheck the two 29 November duels first inspected after the island challengers were built."""
import argparse
from pathlib import Path
import json

from review.capture_windows import read
from review.field_routes import review
from review.spade_routes import board_for


MARKERS = {
    "6700": ([[8,5],[4,7]], [[1,7],[1,7]]),
    "6748": ([[8,4],[5,7]], [[9,1],[6,4]]),
}
CELL_POINTS = [4]*3 + [3]*3 + [2]*3 + [1]*11


def inspect(game, board, candidates):
    views = [review({**game, "own": seat}, board, checkpoints=True) for seat in (0,1)]
    if not all(v["verified"] for v in views):
        raise ValueError("postgame endpoints disagree")
    cells, blocks, first = ([set(),set()] for _ in range(3))
    rows = []
    for t in game["turns"]:
        s, n = t["s"], t["r"]
        frames = [views[s]["own_positions"][f"{n}.{i}"] for i in range(len(t["m"])+1)]
        for src, dst in zip(frames, frames[1:]):
            if src["phase"]:
                continue
            p = tuple(dst["position"])
            cells[s].add(p)
            block = tuple((x-1)//3 for x in p)
            if block not in blocks[0] and block not in blocks[1]:
                first[s].add(block)
            blocks[s].add(block)
        points = [sum(CELL_POINTS[:len(cells[a])])+2*len(blocks[a])+3*len(first[a]) for a in (0,1)]
        rows.append(dict(round=n, seat=s, moves=t["m"], collision=t["hit"], capture=t["capture"],
                         stopped=t["stop"], path=[v["position"] for v in frames], exploration_and_blocks=points))
    if str(game["origin"])=="6748" and rows[-1]["exploration_and_blocks"] != [game["scores"][str(s)] for s in (0,1)]:
        raise ValueError("reconstructed scores disagree with the referee")
    return dict(start=board["start"], end=board["end"], verified=True, scores=game["scores"], rounds=rows,
                competitive_remarks=game["remarks"], postgame_remarks=game["post_remarks"],
                speech_history_covers_start=game["speech_history_covers_start"],
                candidates={name:[dict(round=r["round"], step=r["step"], action=r["action"], actual=r["recorded"])
                                  for r in gs[str(game["origin"])] if r["action"]!=r["recorded"]]
                            for name,gs in candidates.items()})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    candidates = read(args.folder/"post-cutoff-replay.json")
    bound = args.folder/"post-cutoff-bound.json"
    if bound.exists():
        candidates.update(read(bound))
    out = {}
    for g in read(args.folder/"post-cutoff-speech.json")["games"]:
        k = str(g["origin"])
        out[k] = inspect(g, board_for(args.folder/f"{k}.png", MARKERS[k]), candidates)
    args.output.write_text(json.dumps(out, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
