import os
import unittest

from runtime.process.player import decide, player


def last_seat_view(count, caught=None):
    observations=[]
    def observe(scope,*parts):
        observations.append(dict(event_id=len(observations)+1,scope=scope,parts=parts))
    exits=max(1,count//2)
    observe("public",{"text":f"本局游戏人数为 {count} 人，逃生舱数量为 {exits} 个。"})
    observe("public",{"text":"主阶段 >> 第 2 回合"})
    for index in range(count-1):
        observe("public",{"text":f"请 [{index}号："},{"mention":f"p{index}"},{"text":"] 在公屏选择方向移动"})
    if caught is not None:
        observe("public",{"text":f"[{caught}号："},{"mention":f"p{caught}"},{"text":"] 被捕捉！"})
    seat=f"p{count-1}"
    observe("public",{"text":f"请 [{count-1}号："},{"mention":seat},{"text":"] 在公屏选择方向移动"})
    observe("private",{"text":"您所在位置的四周墙壁信息，按照 上下左右 顺序分别是：\n墙墙墙空\n"})
    return dict(version=1,game="long_night",seat=seat,can_act=True,round=2,step=0,
                exits=exits,block_pool=[str(i) for i in range(1,13)]+[f"E{i}" for i in range(1,5)],
                walls="墙墙墙空",event_id=len(observations),observations=observations)


@unittest.skipUnless(os.environ.get("TEST_MULTIPLAYER"),"requires the dated C++ player")
class MultiplayerTests(unittest.TestCase):
    def test_last_seat_uses_its_own_wall_report(self):
        for count in range(3,9):
            with self.subTest(count=count),player(os.environ["TEST_MULTIPLAYER"]) as handle:
                result=decide(handle,last_seat_view(count))
                self.assertEqual(result["action"],"右")
                self.assertIn(f"当前猎物为{count-2}号",result["trace"]["expected"])

    def test_target_skips_captured_predecessor(self):
        with player(os.environ["TEST_MULTIPLAYER"]) as handle:
            result=decide(handle,last_seat_view(8,caught=6))
            self.assertIn("当前猎物为5号",result["trace"]["expected"])
