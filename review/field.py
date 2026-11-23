"""Replay private field evidence and publish an allow-listed per-match report."""
import argparse
import json
import sqlite3
from pathlib import Path

from review.report import classify
from runtime.process.player import player, decide


def reports(database, output, executable=None):
    output.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(database.resolve().as_uri()+"?mode=ro",uri=True) as db:
        matches, current = [],[]
        for seq,body in db.execute("SELECT seq,frame FROM events ORDER BY seq"):
            frame=json.loads(body)["normalized"]
            current.append((seq,frame))
            text="".join(p.get("text","") for p in frame["parts"])
            if frame["scope"]=="public" and ("游戏结束，公布分数：" in text or "游戏被中断" in text):
                matches.append((current,True))
                current=[]
        if current:
            matches.append((current,False))
        for frames,finished in matches:
            first,last=frames[0][0],frames[-1][0]
            rows=list(db.execute("SELECT seq,view,response,receipt FROM actions WHERE seq BETWEEN ? AND ? ORDER BY seq",
                                 (first,last)))
            if executable:
                with player(executable.resolve()) as handle:
                    for seq,view,response,_ in rows:
                        if response and decide(handle,json.loads(view))!=json.loads(response):
                            raise ValueError(f"replay mismatch at local event {seq}")
            steps=[]
            for i,(seq,view,response,receipt) in enumerate(rows):
                outcome="未知"
                if response and receipt:
                    limit=rows[i+1][0] if i+1<len(rows) else last+1
                    outcome=classify([f for n,f in frames if seq<n<limit])
                proposal=json.loads(response) if response else {}
                action=proposal.get("action","")
                steps.append({"step":i+1,"round":json.loads(view).get("round",0),"action":action,
                              "acknowledged":bool(receipt),"actual":outcome})
            public={"events":len(frames),"decisions":len(rows),"acknowledged":sum(s["acknowledged"] for s in steps),
                    "finished":finished,"steps":steps}
            target=output/f"field-{first}.json"
            temporary=target.with_suffix(".tmp")
            temporary.write_text(json.dumps(public,indent=2,ensure_ascii=False),encoding="utf-8")
            temporary.replace(target)
    return len(matches)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("database",type=Path)
    p.add_argument("--publish",type=Path,default=Path("recordings"))
    p.add_argument("--verify-player",type=Path)
    args=p.parse_args()
    print(reports(args.database,args.publish,args.verify_player),"match reports")
