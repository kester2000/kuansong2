import hashlib
import json
import re
from contextlib import ExitStack

from runtime.process.player import decide, player
from state.table import Table
from state.games.long_night.parser import canonical_turn_parts
from field.media import enrich
from field.controls import Controls
from runtime.alert import alert


def normalize(raw, config):
    if (str(raw.get("self_id")) != config["account"] or str(raw.get("user_id")) != config["referee"]
            or raw.get("post_type") != "message"):
        return None
    private = raw.get("message_type") == "private"
    if not private and (raw.get("message_type") != "group" or str(raw.get("group_id")) != config["group"]):
        return None
    parts = []
    segments = raw["message"]
    if isinstance(segments,str):
        segments = [{"type":"text","data":{"text":segments}}]
    for segment in segments:
        data = segment["data"]
        if segment["type"] == "text":
            parts.append({"text":data["text"]})
        elif segment["type"] == "at":
            seat = "self" if str(data["qq"]) == config["account"] else "guest-" + hashlib.sha256(str(data["qq"]).encode()).hexdigest()[:8]
            parts.append({"mention":seat})
        elif segment["type"] == "image":
            parts.append({"image":hashlib.sha256(str(data.get("file","")).encode()).hexdigest()})
    return {"type":"message","scope":"private" if private else "public",
            "target":"self" if private else None,"parts":parts if private else canonical_turn_parts(parts)}


class Session:
    def __init__(self, config, journal):
        self.config = config
        self.journal = journal
        self.stack = ExitStack()
        self.handle = None
        self.table = Table(["self"])
        self.origin = int(journal.flag("origin","0"))
        self.controls = Controls(self)
        if self.origin:
            self.recover()

    def close(self):
        self.stack.close()

    @property
    def active_group(self):
        return self.journal.flag("active_group") or (self.config.get("group") if self.origin or self.journal.flag("reserved") else "")

    def reserve(self, group):
        with self.journal.db:
            self.journal.db.executemany("INSERT OR REPLACE INTO session VALUES (?,?)",
                                        [("active_group",group),("reserved","1")])

    def cancel_reservation(self):
        if self.origin:
            self.journal.mark("reserved","")
        else:
            self.release()

    def release(self):
        with self.journal.db:
            self.journal.db.executemany("INSERT OR REPLACE INTO session VALUES (?,?)",
                                        [("origin","0"),("reserved",""),("paused",""),("active_group","")])
        self.origin = 0
        self.stack.close()
        self.handle = None
        self.table = Table(["self"])

    def recover(self):
        self.stack.close()
        self.handle = self.stack.enter_context(player(self.config["player"]))
        self.table = Table(["self"])
        db = self.journal.db
        for seq, body in db.execute("SELECT seq,frame FROM events WHERE seq>=? ORDER BY seq",(self.origin,)):
            frame = json.loads(body)["normalized"]
            self.table.ingest({**frame,"id":seq})
            view = self.table.decision()
            if not view:
                continue
            row = db.execute("SELECT view,response,receipt FROM actions WHERE seq=?",(seq,)).fetchone()
            if json.loads(body).get('historical') and not row:
                continue
            if not row or not row[1] or not row[2]:
                self.journal.mark("paused","动作或回执待核对")
                break
            reproduced = decide(self.handle,json.loads(row[0]))
            if reproduced != json.loads(row[1]):
                self.journal.mark("paused","策略重放输出发生变化")
                break

    async def ingest(self, raw, driver, replaying=False):
        group = str(raw.get("group_id","")) if raw.get("message_type") == "group" else self.active_group
        allowed = self.config.get("groups",[self.config.get("group")])
        if not group or not group.isdigit() or (allowed and group not in allowed):
            return
        config = {**self.config,"group":group}
        if not replaying and await self.controls.dispatch(raw,driver,config):
            return
        event = normalize(raw,config)
        if not event:
            return
        source = f"{event['scope']}/{raw['message_id']}"
        text = "".join(p.get("text","") for p in event["parts"])
        public = event["scope"] == "public"
        if public:
            self.controls.announcement(text,group)
        if self.active_group and self.active_group != group:
            return
        dismissed = public and re.search(r"(?:游戏|房间)已解散|所有玩家都强制退出了游戏.*游戏解散|全员支持中断游戏，游戏已中断",text,re.S)
        mentions = {p["mention"] for p in event["parts"] if "mention" in p}
        rejected = (public and self.journal.flag("reserved") == "1" and "self" in mentions
                    and "[错误]" in text and ("加入失败" in text or "报名失败" in text)
                    and "您已加入" not in text)
        lobby = public and "游戏名称：漫漫长夜" in text and ("报名比赛" in text or "加入了游戏" in text)
        rendered = "".join(p["text"] if "text" in p else f"<{p.get('mention','')}>" for p in event["parts"])
        joined_self = lobby and re.search(r"玩家\s*<self>\s*加入了游戏",rendered)
        if "groups" in self.config and not self.active_group and not config.get("auto_join") and lobby:
            lobby = joined_self
        if public and "groups" in self.config:
            source = f"public/{group}/{raw['message_id']}"
        if not self.origin and not lobby and not rejected and not (dismissed and self.journal.flag("reserved")):
            return
        if self.journal.db.execute("SELECT 1 FROM events WHERE source=?", (source,)).fetchone():
            return
        await enrich(raw,event,self.config,driver)
        seq = self.journal.add(source,{"normalized":event,"raw":raw,"historical":replaying})
        if not seq:
            return
        if dismissed or rejected:
            self.release()
            return
        if joined_self:
            self.journal.mark("reserved","confirmed")
        if not self.origin:
            self.origin = seq
            self.journal.mark("active_group",group)
            self.journal.mark("origin",str(seq))
            self.journal.mark("paused","")
            self.table = Table(["self"])
            self.handle = self.stack.enter_context(player(self.config["player"]))
            if self.config.get("auto_join",False) and not replaying and not self.journal.flag("reserved") and "报名比赛" in text:
                self.journal.mark("paused","入局回执待核对")
                self.journal.mark("reserved","1")
                await driver.send_group(group,(self.controls.prefix_for(group) if "groups" in config else self.journal.flag("referee_prefix","#"))+"加入")
                self.journal.mark("paused","")
        if public and ("游戏结束，公布分数：" in text or "游戏被中断" in text):
            self.release()
            return
        unsupported = ("【10*10】","【12*12】","【关闭点杀】","【隐匿模式】","【静音】",
                       "【炸弹人模式】","【大乱斗模式】","【捕捉顺位】","[特殊事件]")
        if public and "本局可能出现的区块" in text and ("【区块模式】幻变" not in text
                or any(option in text for option in unsupported)):
            self.journal.mark("paused","本局房规超出默认规则")
            alert("本局房规超出默认规则",self.config.get("webhook"))
        self.table.ingest({**event,"id":seq})
        view = self.table.decision()
        if replaying or not view or self.journal.flag("paused"):
            return
        self.journal.start(view)
        try:
            response = decide(self.handle,view)
        except (OSError, ValueError, KeyError, TimeoutError):
            alert("策略进程异常，重建本局座位", self.config.get("webhook"))
            # Replay committed decisions into a fresh process, leaving this unsent decision retryable.
            try:
                self.stack.close()
                self.handle = self.stack.enter_context(player(self.config["player"]))
                for old,expected in self.journal.db.execute(
                        "SELECT view,response FROM actions WHERE seq>=? AND seq<? AND receipt IS NOT NULL ORDER BY seq",
                        (self.origin,seq)):
                    if decide(self.handle,json.loads(old)) != json.loads(expected):
                        raise ValueError("strategy replay diverged")
                response = decide(self.handle,view)
            except (OSError, ValueError, KeyError, TimeoutError):
                self.journal.mark("paused","策略恢复失败")
                alert("本局暂停，策略恢复失败",self.config.get("webhook"))
                return
        self.journal.intent(seq,response)
        try:
            if self.config.get("at_referee",False):
                receipt = await driver.referee_command(config,response["action"])
            else:
                receipt = await driver.send_group(group,response["action"])
        except Exception:
            self.journal.mark("paused","最后一次发送结果未知")
            raise
        self.journal.ack(seq,receipt)
