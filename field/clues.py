"""Join the referee's private receipts to the public actions that produced them."""
import json
import re
from bisect import bisect_right
from collections import defaultdict

from state.games.long_night.parser import text_of
from state.table import Table


async def private_history(driver, config, since):
    params = {"user_id":int(config["referee"]), "count":100}
    cursors = set()
    while True:
        data = await driver.call("get_friend_msg_history",params)
        rows = data.get("messages") if isinstance(data,dict) else None
        if not isinstance(rows,list):
            raise ValueError("invalid private history page")
        if not rows:
            return
        for row in rows:
            if (row.get("time",0) >= since and row.get("message_id") is not None
                    and str(row.get("user_id")) == config["referee"]
                    and str(row.get("self_id",config["account"])) == config["account"]
                    and row.get("message_type","private") == "private"):
                yield {**row,"self_id":config["account"],"message_type":"private","post_type":"message"}
        oldest = min(rows,key=lambda row:row["time"])
        if oldest["time"] < since or len(rows) < params["count"]:
            return
        cursor = oldest["message_id"]
        if cursor in cursors:
            raise ValueError("private history cursor stalled")
        cursors.add(cursor)
        params = {**params,"message_id":cursor}


def aligned_view(rows, prompt):
    public = []
    private = []
    for seq, body in rows:
        record = json.loads(body)
        event = {**record["normalized"],"id":seq}
        entry = (record["raw"].get("time",0),event)
        if event["scope"] == "private":
            private.append(entry)
        elif seq <= prompt:
            public.append(entry)

    wall_anchor = {}
    sounds = defaultdict(list)
    phases = []
    expected = set()
    round_no = 0
    actor = None
    own = None
    for i,(stamp,event) in enumerate(public):
        text = text_of(event["parts"])
        if "本局游戏人数为" in text:
            wall_anchor[0] = i
            expected.add(("wall",0))
        phase = re.search(r"主阶段 >> 第 (\d+) 回合",text)
        if phase:
            round_no = int(phase[1])
            phases.append((stamp,round_no))
        turn = re.search(r"请\s*\[(\d+)号：@([^\s\]]+)\]\s+在公屏选择方向",text)
        if turn:
            actor = int(turn[1])
            if turn[2] == "self":
                own = actor
        if own is not None and actor == own and "本回合结束" in text and "四周墙壁信息" in text and "无法" not in text:
            wall_anchor[round_no] = i
            expected.add(("wall",round_no))
        if own is not None and text.startswith(f"[{own}号]玩家本回合的完整行动轨迹"):
            wall_anchor[round_no] = i
        for step in re.finditer(r"\[第 (\d+) 步\](.*?)(?=\[第 \d+ 步\]|$)",text,re.S):
            if "请其他玩家留意私信声响信息" not in step[2]:
                continue
            key = (actor,int(step[1]))
            sounds[key].append((stamp,i,round_no))
            if actor != own:
                expected.add(("sound",i,key))

    after = defaultdict(list)
    stamps = [stamp for stamp,_ in public]
    for stamp,event in sorted(private,key=lambda entry:(entry[0],entry[1]["id"])):
        text = text_of(event["parts"])
        wall = re.search(r"【(?:开局|第 (\d+) 回合)】\s*您所在位置的四周墙壁信息",text)
        sound = re.search(r"\[(\d+)号\(第(\d+)步\)\]",text)
        if wall:
            number = int(wall[1] or 0)
            if number not in wall_anchor:
                continue  # Its public turn has not finished yet.
            index = wall_anchor[number]
            expected.discard(("wall",number))
        elif sound:
            key = (int(sound[1]),int(sound[2]))
            # Step numbers repeat. Compare referee message times, never
            # WebSocket arrival times or IDs from two different channels.
            matches = sounds[key]
            if not matches:
                continue
            distance = min(abs(stamp-t) for t,_,_ in matches)
            nearest = [(i,r) for t,i,r in matches if abs(stamp-t)==distance]
            if len(nearest)!=1:
                continue
            index, receipt_round = nearest[0]
            # An early receipt for the next turn must not attach to the
            # identically numbered step of a completed round.
            if (any(t < stamp and r > receipt_round for t,r in phases)
                    and not any(r > receipt_round for _,_,r in matches)):
                continue
            expected.discard(("sound",index,key))
        else:
            if stamp > stamps[-1]:
                continue
            index = bisect_right(stamps,stamp)-1
        after[index].append(event)

    table = Table(["self"])
    for event in after[-1]:
        table.ingest(event)
    for i,(_,event) in enumerate(public):
        table.ingest(event)
        for clue in after[i]:
            table.ingest(clue)
    return table.decision(), bool(expected)
