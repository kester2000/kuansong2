import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from field.record import Journal
from field.session import Session, normalize
from field.history import catch_up
from field.export import export
from state.table import Table
from review.report import classify


def message(seq, *segments, scope="group", sender="2"):
    body = [{"type":"text","data":{"text":s}} if isinstance(s,str) else
            {"type":"at","data":{"qq":s[0]}} for s in segments]
    return {"message_type":scope,"post_type":"message","self_id":1,"group_id":3,
            "user_id":sender,"message_id":seq,"time":seq,"message":body}


class FieldTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.config = {"account":"1","referee":"2","group":"3","data":str(self.root),
                       "player":os.environ["TEST_PLAYER"]}
        self.path = self.root/"events.sqlite"
        self.db = Journal(self.path)
        self.session = Session(self.config,self.db)
        self.driver = AsyncMock()
        self.driver.send_group.return_value = "receipt-1"
        self.opening = message(1,"报名比赛 游戏名称：漫漫长夜")
        self.secret = message(2,"我的墙壁：空墙墙空",scope="private")
        self.turn = message(3,"请 [0号：",("1",),"] 在公屏选择方向移动（等待时间 120 秒）")

    async def asyncTearDown(self):
        self.session.close()
        self.db.db.close()
        self.tmp.cleanup()

    async def test_duplicate_and_restart(self):
        for raw in (self.opening,self.secret,self.turn,self.turn):
            await self.session.ingest(raw,self.driver)
        self.driver.send_group.assert_awaited_once_with("3","停止")
        self.session.close()
        self.session = Session(self.config,self.db)
        await self.session.ingest(self.turn,self.driver)
        self.driver.send_group.assert_awaited_once()
        view = json.loads(self.db.db.execute("SELECT view FROM actions").fetchone()[0])
        self.assertEqual(view["walls"],"空墙墙空")
        self.assertEqual(self.db.flag("paused"),"")
        summary = export(self.path,self.root/"summary.json")
        self.assertEqual(summary,{"events":3,"decisions":1,"acknowledged":1})

    async def test_markdown_turn_uses_structured_mention(self):
        turn = ("请 [0号：[@宽松](mqqapi://markdown/mention?at_type=1&at_tinyid=123)] "
                "在公屏选择方向移动（等待时间 120 秒）")
        await self.session.ingest(self.opening,self.driver)
        await self.session.ingest(message(2,turn),self.driver)
        await self.session.ingest(message(3,("9",),turn),self.driver)
        self.driver.send_group.assert_not_awaited()

        await self.session.ingest(message(4,("1",),turn),self.driver)
        self.driver.send_group.assert_awaited_once_with("3","停止")
        self.assertEqual(self.session.table.public.positions["self"],0)
        self.assertEqual(self.db.db.execute("SELECT seq,receipt FROM actions").fetchall(),
                         [(4,"receipt-1")])
        view = json.loads(self.db.db.execute("SELECT view FROM actions WHERE seq=4").fetchone()[0])
        self.assertEqual(view["observations"][-1]["parts"][:2],[{"text":"请 [0号："},{"mention":"self"}])

    async def test_opening_sheet_reads_only_the_qq_markdown_image(self):
        await self.session.ingest(self.opening,self.driver)
        with patch("field.media.fetch_opening_png",return_value=b"png") as fetch, patch(
                "field.media.describe_image",return_value={"image":"digest","blocks":["4","E1"],"confidence":"high"}):
            text = "本局游戏人数为 2 人，逃生舱数量为 1 个。\n本局可能出现的区块\n"
            await self.session.ingest(message(2,text+"![图](https://example.org/not-the-sheet)"),self.driver)
            fetch.assert_not_called()
            self.assertEqual(self.session.table.public.pool,[])
            await self.session.ingest(message(3,text+"![图](https://qqbot.ugcimg.cn/opening.png)"),self.driver)
            fetch.assert_called_once_with("https://qqbot.ugcimg.cn/opening.png")
        self.assertEqual(self.session.table.public.pool,["4","E1"])
        self.assertNotIn("ugcimg",self.session.table.history["self"][-1]["parts"][0]["text"])

    async def test_unknown_receipt_survives_restart(self):
        self.driver.send_group.side_effect = TimeoutError()
        await self.session.ingest(self.opening,self.driver)
        with self.assertRaises(TimeoutError):
            await self.session.ingest(self.turn,self.driver)
        self.session.close()
        self.session = Session(self.config,self.db)
        await self.session.ingest(message(4,"请 ",("1",)," 在公屏选择方向移动"),self.driver)
        self.assertTrue(self.db.flag("paused"))
        self.driver.send_group.assert_awaited_once()

    async def test_reconnect_resumes_after_unknown_send_without_repeating_it(self):
        for raw in (self.opening,self.secret):
            await self.session.ingest(raw,self.driver)
        self.driver.send_group.side_effect = RuntimeError("delivery not confirmed")
        with self.assertRaises(RuntimeError):
            await self.session.ingest(self.turn,self.driver)
        self.session.close()
        self.session = Session(self.config,self.db)
        self.driver.send_group.side_effect = None
        # Both messages fall within one second and the old prompt anchors the page.
        advanced = message(4,("1",),"[第 1 步] 向 上 移动\n请继续行动（剩余时间 413 秒）")
        advanced["time"] = self.turn["time"]
        self.driver.call.side_effect = [{"messages":[self.turn,advanced]}, {"messages":[self.secret]}]
        with patch("field.history.time.time",return_value=advanced["time"]+1):
            await catch_up(self.driver,self.config,self.session)
        await self.session.ingest(advanced,self.driver)
        self.assertEqual(self.driver.send_group.await_count,2)
        self.assertEqual(self.db.db.execute("SELECT seq,receipt FROM actions ORDER BY seq").fetchall(),
                         [(3,None),(4,"receipt-1")])
        self.session.close()
        self.session = Session(self.config,self.db)
        self.assertFalse(self.db.flag("paused"))

    async def test_unconfirmed_action_resumes_next_round_after_history_gap(self):
        for raw in (self.opening,self.secret):
            await self.session.ingest(raw,self.driver)
        self.driver.send_group.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            await self.session.ingest(self.turn,self.driver)
        self.driver.call.side_effect = [{"messages":[]}]
        with self.assertRaisesRegex(ValueError,"boundary missing"):
            await catch_up(self.driver,self.config,self.session)
        self.driver.call.side_effect = [{"messages":[self.turn]}, {"messages":[self.secret]}]
        await catch_up(self.driver,self.config,self.session)
        await self.session.ingest(message(4,"请 ",("1",)," 在公屏选择方向移动"),self.driver)
        self.driver.send_group.assert_awaited_once()
        self.driver.send_group.side_effect = None
        await self.session.ingest(message(5,"主阶段 >> 第 3 回合"),self.driver)
        await self.session.ingest(message(6,"请 ",("1",)," 在公屏选择方向移动"),self.driver)
        self.assertEqual(self.driver.send_group.await_count,2)
        self.session.close()
        self.session = Session(self.config,self.db)
        self.assertFalse(self.db.flag("paused"))

    async def test_gap_recovery_is_silent(self):
        await self.session.ingest(self.opening,self.driver)
        await self.session.ingest(self.secret,self.driver)
        self.driver.call.side_effect = [{"messages":[self.opening,self.turn]},{"messages":[self.secret]}]
        await catch_up(self.driver,self.config,self.session)
        self.driver.send_group.assert_not_awaited()
        self.session.close()
        self.session = Session(self.config,self.db)
        self.assertEqual(self.db.flag("paused"),"")

    async def test_player_crash_recovers_without_resending(self):
        await self.session.ingest(self.opening,self.driver)
        await self.session.ingest(self.turn,self.driver)
        proc,_ = self.session.handle
        proc.kill()
        proc.wait()
        await self.session.ingest(message(4,"请 ",("1",)," 在公屏选择方向移动"),self.driver)
        self.assertEqual(self.driver.send_group.await_count,2)
        self.assertEqual(self.db.flag("paused"),"")

    async def test_optional_join_once(self):
        self.config["auto_join"] = True
        await self.session.ingest(self.opening,self.driver)
        await self.session.ingest(self.opening,self.driver)
        self.driver.send_group.assert_awaited_once_with("3","#加入")

    async def test_private_report_replay(self):
        from review.field import reports
        for raw in (self.opening,self.secret,self.turn,message(4,"游戏结束，公布分数：")):
            await self.session.ingest(raw,self.driver)
        self.assertEqual(reports(self.path,self.root/"published",Path(self.config["player"])),1)
        published = next((self.root/"published").glob("field-*.json")).read_text(encoding="utf-8")
        self.assertNotIn("我的墙壁",published)
        self.assertTrue(json.loads(published)["finished"])

    async def test_trust_and_visibility(self):
        self.assertIsNone(normalize(message(20,"请 ",("1",)," 在公屏选择方向移动",sender="7"),self.config))
        t = Table(["1","2"])
        t.ingest({"id":1,"scope":"private","target":"1","parts":[{"text":"墙壁：墙空墙空"}]})
        t.ingest({"id":2,"scope":"public","parts":[{"text":"请 [1号："},{"mention":"2"},{"text":"] 在公屏选择方向移动"}]})
        view=t.decision()
        self.assertIsNone(view["walls"])
        self.assertEqual([e["event_id"] for e in view["observations"]],[2])
        self.assertEqual(classify([]),"未知")
