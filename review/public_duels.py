"""Export anonymous, completed Long Night duels from the configured rooms' public referee history."""
import asyncio
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sqlite3

from field.drivers.snowluma import connection
from field.session import normalize
from runtime.config import field_options


async def collect(config, first_day, last_day, page_limit, include_participant):
    zone=timezone(timedelta(hours=8))
    start=int(datetime.fromisoformat(first_day).replace(tzinfo=zone).timestamp())
    end=int(datetime.fromisoformat(last_day).replace(tzinfo=zone).timestamp())
    if start>=end or page_limit<1:
        raise ValueError("expected an increasing date interval and a positive page limit")
    path=Path(config["data"])/"recordings"/config["account"]/"matches.sqlite3"
    with sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True) as db:
        db.execute("pragma query_only=on")
        rows=db.execute("""select distinct json_extract(frame,'$.raw.group_id') from events
                           where json_extract(frame,'$.raw.message_type')='group'
                           and json_extract(frame,'$.raw.time')>=?""",(start,))
        groups={str(row[0]) for row in rows if row[0]}
    output=[]
    coverage=[]
    anonymous={}
    async with connection(config["url"],config.get("token","")) as driver:
        for group in sorted(groups):
            keep={}
            cursor={}
            page_count=0
            earliest=None
            for page in range(page_limit):
                data=await driver.call("get_group_msg_history",{"group_id":int(group),"count":100,**cursor})
                rows=data["messages"]
                if not rows:break
                page_count+=1
                for index,row in enumerate(rows):
                    if str(row.get("user_id"))!=config["referee"] or not start<=row["time"]<end:continue
                    key=row["message_id"]
                    frame=normalize({**row,"self_id":config["account"],"message_type":"group","post_type":"message","group_id":group},{**config,"group":group})
                    if frame:
                        parts=frame["parts"]
                        order=row.get("message_seq") or -page*100+index
                        keep.setdefault(key,(row["time"],int(order),"".join(part.get("text","@") for part in parts),
                                             [part["mention"] for part in parts if "mention" in part]))
                oldest=min(rows,key=lambda row:(row["time"],row.get("message_seq",0)))
                earliest=oldest["time"]
                if earliest<=start or len(rows)<100 or cursor.get("message_id")==oldest["message_id"]:break
                cursor={"message_id":oldest["message_id"]}
                await asyncio.sleep(.12)
            game=turn=None
            summarized=0
            participant=unresolved=0
            for stamp,order,text,mentions in sorted(keep.values(),key=lambda row:row[:2]):
                opened=re.search(r"本局游戏人数为\s*(\d+)\s*人，逃生舱数量",text)
                if opened:
                    day=datetime.fromtimestamp(stamp,timezone(timedelta(hours=8))).date().isoformat()
                    mode=re.search(r"【区块模式】\s*(幻变|经典|混沌|标准)",text)
                    game={"size":2,"own":-1,"turns":[],"day":day,"mode":mode[1] if mode else "unknown"} if int(opened[1])==2 else None
                    seats={}
                    turn=None
                    turn_round=1
                if game is None:continue
                phase=re.search(r"主阶段 >> 第\s*(\d+)\s*回合",text)
                if phase:turn_round=int(phase[1])
                prompt=re.search(r"请\s*\[(\d+)号[：:]",text) if "在公屏选择方向移动" in text else None
                if prompt:
                    seat=int(prompt[1])
                    if len(mentions)==1:seats.setdefault(seat,set()).add(mentions[0])
                    turn=dict(s=seat,r=turn_round,m="",hit="",stop=False)
                    game["turns"].append(turn)
                if turn is not None:
                    for step,hit,d in re.findall(r"\[第\s*(\d+)\s*步\]\s*(尝试)?向\s*([上下左右])\s*移动",text):
                        if hit:turn["hit"]=d
                        else:turn["m"]+=d
                    if "您选择主动停止行动" in text:turn["stop"]=True
                    if "被捕捉！" in text or "首轮玩家保护" in text:turn["capture_receipt"]=True
                    if "已抵达【逃生舱】" in text:turn["exit_receipt"]=True
                summary=re.search(r"\[(\d+)号\]玩家本回合的完整行动轨迹[：:]\s*([^\n]+)",text)
                if summary:
                    seat=int(summary[1])
                    confirmed=next((t for t in reversed(game["turns"]) if t["s"]==seat and "summary" not in t),None)
                    if confirmed is not None:
                        confirmed["summary"]="".join(re.findall("[↑↓←→]",summary[2])).translate(str.maketrans("↑↓←→","上下左右"))
                        confirmed["summary_stop"]="(停止)" in summary[2]
                        confirmed["summary_capture"]="捕捉" in summary[2]
                for token,reason in (("均主动停止","all_stop"),("回合数到达上限","round_cap"),
                                     ("玩家剩余","survivors")):
                    if token in text and "游戏结束" in text:game["outcome_reason"]=reason
                if "游戏结束，公布分数" in text:
                    summarized+=1
                    self_seats=[seat for seat,ids in seats.items() if "self" in ids]
                    if self_seats:participant+=1
                    resolved=len(seats)==2 and all(len(ids)==1 for ids in seats.values()) and len(set.union(*seats.values()))==2
                    if resolved:
                        if not self_seats or include_participant:
                            game["origin"]=len(output)+1
                            game["own"]=self_seats[0] if self_seats else -1
                            game["players"]={seat:(0 if seat in self_seats else anonymous.setdefault(next(iter(ids)),len(anonymous)+1))
                                             for seat,ids in seats.items()}
                            output.append(game)
                    elif not self_seats:unresolved+=1
                    game=turn=None
                elif "游戏被中断" in text:game=turn=None
            coverage.append(dict(pages=page_count,reached_start=bool(earliest and earliest<=start),duels=summarized,our_seat=participant,unresolved=unresolved))
    return dict(coverage=coverage,games=output)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first_day",help="first Beijing calendar day, inclusive")
    parser.add_argument("last_day",help="last Beijing calendar day, exclusive")
    parser.add_argument("--config",type=Path,default=Path("private/config/field.toml"))
    parser.add_argument("--pages",type=int,default=96,help="maximum number of 100-message pages per group")
    parser.add_argument("--include-participant",action="store_true")
    args=parser.parse_args()
    result=asyncio.run(collect(field_options(args.config),args.first_day,args.last_day,args.pages,args.include_participant))
    print(json.dumps(result,ensure_ascii=True))
