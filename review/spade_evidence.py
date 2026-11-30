"""Keep the publicly shareable match record, reconstructed board and replay differences together."""
import argparse
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(source,routes,replays,output):
    original=read(source)
    boards=read(routes)
    compared={}
    for path in replays:
        compared.update(read(path))
    games=[]
    for g in original["games"]:
        key=str(g["origin"])
        baseline=compared["kuansong_2026_11_27_v72"].get(key,[])
        choices={}
        for policy,records in compared.items():
            if key not in records:continue
            rows=records[key]
            if [(r["round"],r["step"]) for r in rows]!=[(r["round"],r["step"]) for r in baseline]:
                raise ValueError(f"misaligned seat prompts at {key}")
            choices[policy]=[dict(round=r["round"],step=r["step"],original=b["action"],candidate=r["action"],
                                  reason=r["reason"]) for b,r in zip(baseline,rows) if b["action"]!=r["action"]]
        games.append(dict(origin=g["origin"],day=g["day"],own=g["own"],scores=g["scores"],
                          identity=g["identity"],start=g["start"],end=g["end"],
                          remarks=g["remarks"],post_remarks=[x for x in g["post_remarks"]
                            if not x[1].startswith("#") and "爽吃" not in x[1]],
                          history_covers_start=g["speech_history_covers_start"],
                          board=boards.get(key,{}).get("board"),routes=boards.get(key,{}).get("turns"),
                          receipts=g["turns"],prompts=len(baseline),differences_to_v72=choices))
    output.write_text(json.dumps(dict(finished_duels=original["finished_duels"],
                      resolved_duels=original["resolved_duel_seats"],games=games),ensure_ascii=False,indent=2)+"\n",
                      encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("routes",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("replays",nargs="+",type=Path)
    a=p.parse_args()
    save(a.source,a.routes,a.replays,a.output)
