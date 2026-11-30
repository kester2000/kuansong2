"""Group controls for the 2.0 field session."""
import json
import re
import time
from pathlib import Path

from runtime.strategy_names import executable_name, strategy_name

HELP = ("宽松：加入后自动参赛。\n"
        "#宽松 加入｜#宽松 退出｜#宽松 战绩｜#宽松 版本｜#宽松 帮助\n"
        "请在漫漫长夜默认规则房间使用 #宽松 加入。管理员可用 #宽松 重置。")

DEFAULT_RULES = {"模式":"幻变", "边长":"9", "捕捉目标":"上家", "停止信息":"无",
                 "特殊事件":"无", "隐匿":"关闭", "点杀":"开启", "炸弹":"0",
                 "大乱斗":"关闭", "谋定后动":"关闭", "静音":"关闭", "区块":"默认"}


def room_error(text):
    name = re.search(r"游戏名称[：:]\s*([^\r\n]+)", text)
    if not name or name[1].strip() != "漫漫长夜":
        return "当前群没有可加入的漫漫长夜房间。"
    values = {}
    key = None
    for line in text.splitlines():
        fmt = re.match(r"\s*-?\s*格式[：:]\s*(\S+)", line)
        current = re.match(r"\s*-?\s*当前[：:](.*)", line)
        if fmt:
            key = fmt[1]
        elif current and key:
            if key in values:
                return "房规重复：" + key
            values[key] = current[1].strip()
            key = None
    for key, expected in DEFAULT_RULES.items():
        if values.get(key) != expected:
            return f"无法确认默认房规：{key}（需要{expected}）。"
    if values.get("BOSS") not in ("","无"):
        return "无法确认无 BOSS 房规。"
    if any(values.get(k) != "关闭" for k in ("教程","摸黑")) or any(
            values.get(k,"关闭") != "关闭" for k in ("传送紊乱","拓展")):
        return "当前扩展房规超出策略支持范围。"
    if values.get("纹理") not in ("经典","复古","清新"):
        return "无法确认地图纹理。"
    for key, low, high in (("回合数",3,40),("思考时限",30,3600),("行动时限",60,3600)):
        value = values.get(key,"")
        if not re.fullmatch(r"[0-9]{1,4}",value) or not low <= int(value) <= high:
            return "无法确认房规：" + key
    return None


def plain(event):
    body = event.get("message")
    if isinstance(body,str):
        return body.strip()
    return "".join(p["data"].get("text","") if p.get("type")=="text" else
                   "" if p.get("type")=="reply" else "\ufffc" for p in body or []).strip()


def strategy_version(executable):
    player = Path(executable)
    fallback = f"当前 C++ 策略：{strategy_name(executable_name(player))}"
    try:
        versions = json.loads(Path(str(player) + ".versions.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback
    if not isinstance(versions, dict) or not all(
            isinstance(versions.get(str(size)), str) and re.fullmatch(r"[\w.+-]+", versions[str(size)])
            for size in range(2, 9)):
        return fallback
    versions = {str(size): strategy_name(versions[str(size)], size) for size in range(2, 9)}
    lines = ["当前 C++ 策略", f"2 人：{versions['2']}", f"3 人：{versions['3']}"]
    if len({versions[str(size)] for size in range(4, 9)}) == 1:
        lines.append(f"4+ 人：{versions['4']}")
    else:
        lines.extend(f"{size} 人：{versions[str(size)]}" for size in range(4, 9))
    return "\n".join(lines)


class Controls:
    def __init__(self, session):
        self.session = session
        self.config = session.config
        self.journal = session.journal
        self.settings = self.config.get("controls",{})
        self.journal.db.execute("CREATE TABLE IF NOT EXISTS control_messages "
                                "(source TEXT PRIMARY KEY, sender TEXT, charged REAL)")

    @property
    def prefix(self):
        return self.prefix_for(self.config.get("group",""))

    def prefix_for(self, group):
        key = "referee_prefix/"+group if "groups" in self.config else "referee_prefix"
        return self.journal.flag(key,self.settings.get("referee_prefix","/"))

    def announcement(self, text, group):
        match = re.search(r'[「『“"]\s*([#/!])加入',text)
        if match:
            self.journal.mark("referee_prefix/"+group if "groups" in self.config else "referee_prefix",match[1])

    async def dispatch(self, event, driver, c):
        sender = str(event.get("user_id",""))
        if (event.get("post_type") != "message" or event.get("message_type") != "group"
                or str(event.get("self_id")) != c["account"] or str(event.get("group_id")) != c["group"]
                or sender == c["referee"] or not sender or event.get("message_id") is None):
            return False
        fields = plain(event).split(None,1)
        if self.settings.get("mode") == "off" or not fields or fields[0] not in self.settings.get("prefixes",["#宽松"]):
            return False
        body = fields[1].strip() if len(fields)>1 else ""
        help_requested = body.lower() in ("","帮助","help","说明")
        join = re.fullmatch(r"(?:加入|进游戏|join)\s*([a-z0-9]*)",body,re.I)
        leave = body.lower() in ("退出","离开","leave")
        solo = re.match(r"^单机(?:对局)?(?:\s|$)",body)
        if not (help_requested or join or leave or solo or body in ("重置","战绩","版本")):
            return True
        db = self.journal.db
        key = f"{c['group']}/{event['message_id']}"
        with db:
            if not db.execute("INSERT OR IGNORE INTO control_messages VALUES (?,?,NULL)",(key,sender)).rowcount:
                return True

        async def reply(text):
            target = self.settings.get("reply_to","group")
            parts = []
            if self.settings.get("quote",True):
                parts.append({"type":"reply","data":{"id":str(event["message_id"])}})
            if sender != c["account"] and self.settings.get("at_sender",True):
                parts.append({"type":"at","data":{"qq":sender}})
            if target in ("group","both"):
                parts.append({"type":"text","data":{"text":" " + text}})
                await driver.call("send_group_msg",{"group_id":int(c["group"]),"message":parts})
            if target in ("private","both"):
                await driver.call("send_private_msg",{"user_id":int(sender),"message":[{"type":"text","data":{"text":text}}]})
            return True

        async def done(text):
            if self.settings.get("confirm",True):
                await reply(text)
            return True

        if help_requested:
            return await reply(HELP.replace("#宽松",fields[0]))
        if body == "版本":
            return await reply(strategy_version(c["player"]))
        if not self.settings.get("enabled",True):
            return True
        other = self.session.active_group and self.session.active_group != c["group"]
        admin = sender in {str(x) for x in self.settings.get("admin_ids",[])}
        if solo:
            return await reply("请先向裁判创建漫漫长夜常规房，再发送 #宽松 加入。".replace("#宽松",fields[0])
                               if admin else "只有配置中的管理员可以开启单机对局。")
        if body == "重置":
            if admin:
                if other:
                    return await reply("请在当前对局所在群重置。")
                self.session.release()
                return await done("本群宽松状态已重置，可以重新加入。")
            return True
        if join and join[1]:
            return await reply("只支持加入当前群房间。")
        if not (sender==c["account"] or sender in {str(x) for x in self.settings.get("allow_from",[])}
                or self.settings.get("allow_group_members",True)):
            return await reply("没有权限操作宽松账号。")
        now = time.time()
        with db:
            hits = db.execute("SELECT COUNT(*) FROM control_messages WHERE sender=? AND charged>?",
                              (sender,now-60)).fetchone()[0]
            limited = hits >= self.settings.get("rate_per_minute",6)
            if not limited:
                db.execute("UPDATE control_messages SET charged=? WHERE source=?",(now,key))
        if limited:
            return await reply("操作太频繁了，等一分钟再试。")
        if other and (join or leave):
            return await reply("已有其他群对局，请在原群退出。")
        prefix = self.prefix_for(c["group"])
        if join:
            if self.journal.flag("reserved") or (self.session.origin and self.session.table.public.round):
                return await reply("已有进行中或正在加入的游戏，请先在原群退出。")
            self.session.reserve(c["group"])
            try:
                info = await driver.room_info(c,prefix)
            except (OSError,TimeoutError,RuntimeError):
                self.session.cancel_reservation()
                return await reply("没有收到可信裁判的游戏信息，本次未加入。")
            reason = room_error(info)
            if reason:
                self.session.cancel_reservation()
                return await reply(reason)
        command = prefix + ("加入" if join else "退出" if leave else "战绩")
        try:
            await driver.referee_command(c,command)
        except (OSError,TimeoutError,RuntimeError):
            if join or leave:
                self.journal.mark("paused","群控发送结果待核对")
            return await reply("发送结果未确认，请核对裁判回应。")
        if leave:
            self.session.release()
        return await done("已向裁判发送「"+command+"」。")
