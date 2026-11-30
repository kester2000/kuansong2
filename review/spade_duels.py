"""Read completed two-player field matches against 黑桃三 and their in-game tactical remarks."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata

from field.drivers.snowluma import connection
from runtime.config import field_options


OPEN = re.compile(r"本局游戏人数为\s*(\d+)\s*人")
PROMPT = re.compile(r"请\s*\[(\d+)号[：:]")
MENTION = re.compile(r"\[@([^\]\n]*)\]\(mqqapi://markdown/mention\?at_type=1&at_tinyid=(\d+)\)")
MOVE = re.compile(r"\[第\s*(\d+)\s*步\]\s*(尝试)?向\s*([上下左右])\s*移动")
TACTIC = re.compile("赌|猜|撞|堵|墙|抓|捉|杀|回头|声|追|位置|方位|方向|路|跑|逃|停|探索|图|猎|心跳|窜|树篱|传送|门|草|陷阱|金币|知道|确定|得分|同格|宽松|先手|后手|应该|感觉|试试|排除|盲|保护|听|概率|回合|反推|算|绕|搜|估计|开局|看出来|开关|可能|按钮")
ZONE = timezone(timedelta(hours=8))


def named(text):
    label = unicodedata.normalize("NFKC",text).strip().casefold()
    return bool(re.search(r"黑桃[三3叁]|♠[️︎]?[三3]|spade.?3",label))


def content(raw):
    message = raw.get("message",[])
    if isinstance(message,str):
        return message
    return "".join(item["data"].get("text","") for item in message if item["type"]=="text")


def game_index(config):
    path = Path(config["data"])/"recordings"/config["account"]/"matches.sqlite3"
    closed, active, names, last_closed = [], {}, set(), {}
    with sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True) as db:
        db.execute("pragma query_only=on")
        for seq,body in db.execute("select seq,frame from events order by seq"):
            event = json.loads(body)
            frame,raw = event["normalized"],event["raw"]
            if frame["scope"]!="public":
                continue
            room = str(raw["group_id"])
            text = "".join(p.get("text","@") for p in frame["parts"])
            opened = OPEN.search(text)
            if opened:
                active.pop(room,None)
                if room in last_closed:
                    previous=last_closed.pop(room)
                    previous["post_end"]=min(previous["post_end"],raw["time"]-1)
                if int(opened[1])==2:
                    active[room] = dict(origin=seq,start=raw["time"],room=room,own=None,peers={},
                                        turns=[],round=1,remarks=[],post_remarks=[],scores={})
            game = active.get(room)
            if not game:
                continue
            for label,identifier in MENTION.findall(content(raw)):
                if named(label):
                    names.add(identifier)
            phase = re.search(r"主阶段 >> 第\s*(\d+)\s*回合",text)
            if phase:
                game["round"]=int(phase[1])
            prompt = PROMPT.search(text) if "在公屏选择方向移动" in text else None
            if prompt:
                seat = int(prompt[1])
                mentions=[str(item["data"].get("qq","")) for item in raw["message"]
                          if isinstance(item,dict) and item.get("type")=="at"]
                if len(set(mentions))==1:
                    game["peers"][seat]=mentions[0]
                    if named(text) and mentions[0]!=config["account"]:
                        names.add(mentions[0])
                if any(p.get("mention")=="self" for p in frame["parts"]):
                    game["own"]=seat
                game["turns"].append(dict(r=game["round"],s=seat,m="",hit="",terrain="",stop=False,
                                          capture=False,escape=False,trap=False,sound=[],move_seconds=[],
                                          seconds=raw["time"]-game["start"]))
            if game["turns"]:
                turn=game["turns"][-1]
                moves=list(MOVE.finditer(text))
                for i,move in enumerate(moves):
                    receipt=text[move.start():moves[i+1].start() if i+1<len(moves) else len(text)]
                    turn["move_seconds"].append(raw["time"]-game["start"])
                    if move[2]:
                        turn["hit"]=move[3]
                    else:
                        turn["m"]+=move[3]
                        turn["terrain"]+=next((code for word,code in [("移动发出【啪嗒声】","W"),
                            ("移动进入【树丛】","G"),("移动触发【陷阱】","T"),("巨大的心跳","?")]
                            if word in receipt),".")
                    if "请其他玩家留意私信声响信息" in receipt:
                        turn["sound"].append(int(move[1]))
                for k,word in (("stop","您选择主动停止行动"),("capture","被捕捉！"),
                               ("escape","已抵达【逃生舱】"),("trap","移动触发【陷阱】")):
                    turn[k] |= word in text
            if "游戏被中断" in text:
                active.pop(room)
            elif "游戏结束，公布分数" in text:
                game["scores"]={s:int(v) for s,v in re.findall(r"\[(\d+)号[：:][^\n]*?\]\s*(-?\d+)(?=\s|$)",text)}
                roster = {str(item["data"]["qq"]) for item in raw["message"]
                          if isinstance(item,dict) and item.get("type")=="at" and "qq" in item["data"]}
                roster.update(identifier for _,identifier in MENTION.findall(content(raw)))
                if len(roster)==2 and config["account"] in roster and len(game["peers"])==1:
                    seat,known=next(iter(game["peers"].items()))
                    if known in roster:
                        game["peers"][1-seat]=(roster-{known}).pop()
                        game["own"]=next(s for s,p in game["peers"].items() if p==config["account"])
                game["end"]=raw["time"]
                game["post_end"]=raw["time"]+120
                last_closed[room]=game
                closed.append(active.pop(room))
    return closed,names


async def main(origins=None):
    config=field_options(Path("private/config/field.toml"))
    games,confirmed=game_index(config)
    if origins:
        games=[g for g in games if g["origin"] in origins]
        confirmed={g["peers"][1-g["own"]] for g in games
                   if g["own"] is not None and 1-g["own"] in g["peers"]}
    official=set(confirmed)
    rooms={}
    for g in games:
        if g["own"] is None:
            continue
        rival=g["peers"].get(1-g["own"])
        if rival:
            rooms.setdefault(g["room"],set()).add(rival)
    seen_members=0
    history_checks={}
    async with connection(config["url"],config.get("token","")) as driver:
        for room,players in rooms.items():
            for rival in players-confirmed:
                try:
                    info=await driver.call("get_group_member_info",{"group_id":int(room),"user_id":int(rival)})
                except (RuntimeError,ValueError,TimeoutError):
                    continue
                seen_members+=1
                if any(named(str(info.get(k,""))) for k in ("card","nickname")):
                    confirmed.add(rival)
        selected=[g for g in games if g["own"] is not None and g["peers"].get(1-g["own"]) in confirmed]
        for room in {g["room"] for g in selected}:
            group=[g for g in selected if g["room"]==room]
            earliest=min(g["start"] for g in group)
            cursor={}
            seen=set()
            oldest=None
            for _ in range(400):
                replies=await driver.call("get_group_msg_history",{"group_id":int(room),"count":100,**cursor})
                rows=replies.get("messages",[])
                if not rows: break
                for row in rows:
                    message_id=row.get("message_id")
                    if message_id in seen:continue
                    seen.add(message_id)
                    author=str(row.get("user_id",""))
                    if author not in confirmed:continue
                    body=content(row).strip()
                    if (not 1<len(body)<=130 or not TACTIC.search(body)
                            or re.search(r"https?://|\d{5,}|\[CQ:|mqqapi|@",body)
                            or re.fullmatch(r"(停止|[上下左右，,、\s])+",body)):
                        continue
                    for g in group:
                        if author!=g["peers"].get(1-g["own"]):
                            continue
                        if g["start"]<=row["time"]<=g["end"]:
                            g["remarks"].append([row["time"]-g["start"],body])
                        elif g["end"]<row["time"]<=g["post_end"]:
                            g["post_remarks"].append([row["time"]-g["end"],body])
                old=min(rows,key=lambda r:(r["time"],r.get("message_seq",0)))
                oldest=old["time"]
                if oldest<=earliest or old.get("message_id")==cursor.get("message_id"):break
                cursor={"message_id":old["message_id"]}
            for g in group:
                history_checks[g["origin"]]=oldest is not None and oldest<=g["start"]
    clean=[]
    for g in selected:
        clean.append(dict(origin=g["origin"],day=datetime.fromtimestamp(g["start"],ZONE).date().isoformat(),
                          start=g["start"],end=g["end"],size=2,own=g["own"],scores=g["scores"],turns=g["turns"],
                          remarks=sorted(g["remarks"]),post_remarks=sorted(g["post_remarks"]),
                          speech_history_covers_start=history_checks[g["origin"]],
                          identity="anonymous_opponent" if origins else
                          "referee_name" if g["peers"][1-g["own"]] in official else "group_member_name"))
    print(json.dumps(dict(finished_duels=len(games),resolved_duel_seats=sum(g["own"] is not None and
                    1-g["own"] in g["peers"] for g in games),matching_accounts=len(confirmed),
                    member_records_checked=seen_members,games=clean),ensure_ascii=True))


if __name__=="__main__":
    asyncio.run(main(set(map(int,sys.argv[1:]))))
