import itertools
import json
import unittest
from contextlib import nullcontext
from unittest.mock import AsyncMock,patch

from field.clues import aligned_view, private_history
from field.record import Journal
from field.session import Session,normalize
from state.games.long_night.parser import text_of
from state.table import Table


def event(stamp, body, private=False):
    parts = [{"text":body}] if isinstance(body,str) else body
    return json.dumps({"raw":{"time":stamp},"normalized":{
        "scope":"private" if private else "public","target":"self" if private else None,"parts":parts}})


def turn(stamp, number, name):
    return event(stamp,[{"text":f"请 [{number}号："},{"mention":name},{"text":"] 在公屏选择方向移动"}])


class ClueTests(unittest.IsolatedAsyncioTestCase):
    def test_late_early_and_repeated_steps(self):
        public = [event(10,"本局游戏人数为 2 人"),event(12,"主阶段 >> 第 1 回合"),
                  turn(13,0,"other"), event(15,"[第 1 步] 向 左 移动。请其他玩家留意私信声响信息"),
                  turn(16,1,"self"),event(18,"[第 1 步] 尝试向 左 移动，本回合结束！四周墙壁信息"),
                  event(19,"[1号]玩家本回合的完整行动轨迹"),event(21,"主阶段 >> 第 2 回合"),
                  turn(23,0,"other"),event(24,"[第 1 步] 向 右 移动。请其他玩家留意私信声响信息"),
                  turn(26,1,"self")]
        private = [event(11,"【开局】\n您所在位置的四周墙壁信息：墙墙空空",True),
                   event(14,"[0号(第1步)]正上方",True),event(19,"【第 1 回合】\n您所在位置的四周墙壁信息：空空墙墙",True),
                   event(25,"[0号(第1步)]正下方",True)]
        for order in itertools.permutations(private):
            for delivery in (order+tuple(public),tuple(public)+order):
                rows = list(enumerate(delivery,1))
                prompt = next(i for i,e in rows if e==public[-1])
                view,missing = aligned_view(rows,prompt)
                self.assertFalse(missing)
                self.assertEqual(view["walls"],"空空墙墙")
                texts = [text_of(o["parts"]) for o in view["observations"]]
                self.assertIn("正上方",texts[5])
                self.assertIn("正下方",texts[-2])
                self.assertEqual(view["event_id"],prompt)

    def test_capture_links_bind_by_identity(self):
        raw = {"self_id":1,"user_id":2,"group_id":3,"message_type":"group","post_type":"message",
               "message":[{"type":"at","data":{"qq":"4"}},{"type":"at","data":{"qq":"1"}},
                          {"type":"text","data":{"text":"[2号：[@同名](mqqapi://markdown/mention?at_type=1&at_tinyid=1)] 被捕捉！\n"
                           "[0号：[@同名](mqqapi://markdown/mention?at_type=1&at_tinyid=4)] 被随机传送至地图其他地方"}}]}
        frame = normalize(raw,{"account":"1","referee":"2","group":"3"})
        table = Table(["self"])
        table.ingest({**frame,"id":1})
        self.assertEqual(table.public.eliminated,{"self"})
        self.assertEqual(table.public.positions["self"],2)
        self.assertIn("] 被随机传送",text_of(frame["parts"]))

    async def test_trusted_private_history(self):
        msg = {"time":20,"message_id":1,"user_id":2,"message":[]}
        driver = AsyncMock()
        driver.call.return_value = {"messages":[msg,{**msg,"time":9},{**msg,"user_id":4},{**msg,"self_id":3}]}
        rows = [r async for r in private_history(driver,{"account":"1","referee":"2"},10)]
        self.assertEqual(rows,[{**msg,"self_id":"1","post_type":"message","message_type":"private"}])

    async def test_private_push_queued_behind_prompt_is_used_once(self):
        db = Journal(":memory:")
        self.addCleanup(db.db.close)
        config = {"account":"1","group":"3","referee":"2","player":"fixture"}
        session = Session(config,db)
        self.addCleanup(session.close)
        driver = AsyncMock()
        raw = {"self_id":1,"group_id":3,"message_type":"group","post_type":"message","user_id":2}
        wall = {**raw,"message_type":"private","message_id":9,"time":13,
                "message":"【开局】\n您所在位置的四周墙壁信息：墙空空墙"}
        driver.recent_private = []
        async def history(*args):
            driver.recent_private.append(wall)
            return {"messages":[]}
        driver.call.side_effect = history
        driver.send_group.return_value = "ok"
        with patch("field.session.player",return_value=nullcontext(None)), patch("field.session.decide",
                return_value={"action":"停止"}) as decide:
            await session.ingest({**raw,"time":8,"message_id":1,"message":"报名比赛 游戏名称：漫漫长夜"},driver)
            await session.ingest({**raw,"time":10,"message_id":2,"message":"本局游戏人数为 2 人"},driver)
            prompt = {**raw,"time":12,"message_id":3,"message":[{"type":"text","data":{"text":"请 [0号："}},
                {"type":"at","data":{"qq":"1"}},{"type":"text","data":{"text":"] 在公屏选择方向移动"}}]}
            await session.ingest(prompt,driver)
            await session.ingest(wall,driver)
            await session.ingest(prompt,driver)
        self.assertEqual(decide.call_args.args[1]["walls"],"墙空空墙")
        self.assertEqual(db.db.execute("SELECT COUNT(*) FROM events WHERE source='private/9'").fetchone()[0],1)
        driver.send_group.assert_awaited_once()
