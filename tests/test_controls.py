import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock

from field.record import Journal
from field.session import Session
from field.controls import strategy_version
from bench.strategy_router import write_versions


RULES = """模式 幻变
边长 9
纹理 经典
捕捉目标 上家
停止信息 无
特殊事件 无
隐匿 关闭
点杀 开启
炸弹 0
大乱斗 关闭
谋定后动 关闭
静音 关闭
区块 默认
BOSS 无
教程 关闭
摸黑 关闭
回合数 20
思考时限 60
行动时限 120"""
ROOM = "游戏名称：漫漫长夜\n配置信息：\n" + "\n".join(
    f"- 格式：{key}\n- 当前：{value}" for key,value in
    (line.split() for line in RULES.splitlines()))


class ControlsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.config = {"account":"1","referee":"2","group":"3","controls":{"admin_ids":["5"]}}
        self.db = Journal(":memory:")
        self.addCleanup(self.db.db.close)
        self.session = Session(self.config,self.db)
        self.addCleanup(self.session.close)
        self.driver = AsyncMock()
        self.driver.room_info.return_value = ROOM
        self.seq = 0

    async def send(self, command, sender="4", historical=False, **kwargs):
        self.seq += 1
        event = {"self_id":1,"post_type":"message","message_type":"group","group_id":3,
                 "user_id":sender,"message_id":self.seq,"message":command}
        await self.session.ingest({**event,**kwargs},self.driver,historical)

    async def test_public_aliases(self):
        for alias in ("","#宽松说明"," 帮助"," HeLp"," 说明"):
            before = self.driver.call.await_count
            await self.send("#宽松"+alias)
            self.assertEqual(self.driver.call.await_count,before+int(alias!="#宽松说明"))
        for join,leave in zip(("加入","进游戏","JOIN"),("退出","离开","Leave")):
            await self.send("#宽松 "+join)
            self.driver.referee_command.assert_awaited_with(self.config,"/加入")
            self.assertTrue(self.db.flag("reserved"))
            await self.send("#宽松 "+leave)
            self.driver.referee_command.assert_awaited_with(self.config,"/退出")
            self.assertFalse(self.db.flag("reserved"))

    async def test_version_reports_strategy_without_contacting_referee(self):
        self.config["player"] = "build/linux-players/long_night/kuansong_11_23"
        await self.send("#宽松 版本")
        parts = self.driver.call.await_args.args[1]["message"]
        self.assertEqual(parts[-1]["data"]["text"].strip(),"当前 C++ 策略：kuansong_11_23")
        self.driver.referee_command.assert_not_awaited()

    async def test_version_lists_all_sizes_with_exact_override(self):
        with TemporaryDirectory() as directory:
            player = Path(directory) / "round-80"
            self.config["player"] = str(player)
            # The previously deployed router wrote only the old version numbers.
            sidecar = Path(str(player) + ".versions.json")
            sidecar.write_text(json.dumps({"2":"v72", "3":"v60", **{str(n):"v44" for n in range(4,9)}}))
            await self.send("#宽松 版本")
            parts = self.driver.call.await_args.args[1]["message"]
            self.assertEqual(parts[-1]["data"]["text"].strip(),
                             "当前 C++ 策略\n2 人：2-Endgame-v001\n3 人：3-Orbit-v002\n4+ 人：4+-Orbit-v001")
            # An exact-size override still gets its own line.
            versions = json.loads(sidecar.read_text())
            versions["2"] = "2-Endgame-v002"
            versions["4"] = "4+-Orbit-v001"
            versions["5"] = "v78"
            sidecar.write_text(json.dumps(versions))
            await self.send("#宽松 版本")
        parts = self.driver.call.await_args.args[1]["message"]
        self.assertEqual(parts[-1]["data"]["text"].strip(),
                         "当前 C++ 策略\n2 人：2-Endgame-v002\n3 人：3-Orbit-v002\n4 人：4+-Orbit-v001\n5 人：v78\n6 人：4+-Orbit-v001\n7 人：4+-Orbit-v001\n8 人：4+-Orbit-v001")
        self.driver.referee_command.assert_not_awaited()

    def test_direct_tuned_names_and_registered_binary_identity(self):
        with TemporaryDirectory() as directory:
            player = Path(directory) / "kuansong_v72.1"
            self.assertEqual(strategy_version(player), "当前 C++ 策略：2-Endgame-v002")
            player.write_bytes(b"different binary")
            with self.assertRaisesRegex(ValueError, "digest differs"):
                write_versions(Path(directory)/"router", [player, player, player], {})

    async def test_multi_group_shares_one_reservation(self):
        del self.config["group"]
        self.config["groups"] = []
        await self.send("通过「!加入」报名",sender="2",group_id=9)
        await self.send("#宽松 加入",group_id=9)
        self.assertEqual(self.session.active_group,"9")
        self.assertEqual(self.driver.referee_command.await_args.args[1],"!加入")
        await self.send("#宽松 加入",group_id=10)
        await self.send("#宽松 重置",sender="5",group_id=10)
        await self.send("房间已解散",sender="2",group_id=10)
        self.assertEqual(self.session.active_group,"9")
        self.driver.referee_command.assert_awaited_once()
        await self.send("#宽松 退出",group_id=9)
        await self.send("#宽松 加入",group_id=10)
        self.assertEqual(self.session.active_group,"10")
        self.assertEqual(self.driver.referee_command.await_args.args[1],"/加入")

    async def test_identity_prefix_and_replay(self):
        await self.send("#宽松 战绩",group_id=10)
        await self.send("#宽松 战绩",self_id=10)
        await self.send("#宽松 战绩",message_type="private")
        await self.send("#宽松 战绩",historical=True)
        await self.send("通过「!加入」报名",sender="4")
        self.assertEqual(self.session.controls.prefix,"/")
        await self.send("通过「!加入」报名",sender="2")
        await self.send("#宽松 战绩",message_id=100)
        self.session = Session(self.config,self.db)
        await self.send("#宽松 战绩",message_id=100)
        self.driver.referee_command.assert_awaited_once_with(self.config,"!战绩")

    async def test_permissions_reset_and_solo(self):
        self.config["controls"].update(allow_group_members=False,allow_from=["6"])
        await self.send("#宽松 战绩")
        self.driver.referee_command.assert_not_awaited()
        for sender in ("6","1"):
            await self.send("#宽松 战绩",sender)
        self.assertEqual(self.driver.referee_command.await_count,2)
        self.db.mark("reserved","1")
        await self.send("#宽松 重置","6")
        self.assertTrue(self.db.flag("reserved"))
        await self.send("#宽松 重置","5")
        self.assertFalse(self.db.flag("reserved"))
        for alias,sender,reason in (("单机","6","管理员"),("单机对局 幻变","5","创建漫漫长夜常规房")):
            await self.send("#宽松 "+alias,sender)
            self.assertIn(reason,self.driver.call.await_args.args[1]["message"][-1]["data"]["text"])
        self.assertEqual(self.driver.referee_command.await_count,2)

    async def test_join_checks_and_uncertain_send(self):
        await self.send("#宽松 加入 abc12")
        self.driver.room_info.assert_not_awaited()
        for room in ("该房间未进行游戏",ROOM.replace("当前：9","当前：12"),ROOM.split("行动时限")[0]):
            self.driver.room_info.return_value = room
            await self.send("#宽松 加入")
            self.assertFalse(self.db.flag("reserved"))
        self.driver.referee_command.assert_not_awaited()
        self.driver.room_info.return_value = ROOM
        self.driver.referee_command.side_effect = TimeoutError()
        await self.send("#宽松 加入")
        await self.send("#宽松 加入")
        self.driver.referee_command.assert_awaited_once()
        self.assertTrue(self.db.flag("paused"))
        await self.send("房间已解散",sender="2")
        self.assertFalse(self.db.flag("reserved"))

    async def test_rate_and_confirmation(self):
        self.config["controls"].update(rate_per_minute=1,confirm=False)
        await self.send("#宽松 战绩")
        self.driver.call.assert_not_awaited()
        await self.send("#宽松 战绩")
        self.driver.referee_command.assert_awaited_once()
        self.assertIn("频繁",self.driver.call.await_args.args[1]["message"][-1]["data"]["text"])

    async def test_rejected_join_only_releases_own_request(self):
        await self.send("#宽松 加入")
        for recipient in ("8","1"):
            await self.send([{"type":"at","data":{"qq":recipient}},
                             {"type":"text","data":{"text":"[错误] 加入失败：游戏已经开始"}}],sender="2")
            self.assertEqual(bool(self.db.flag("reserved")),recipient=="8")
