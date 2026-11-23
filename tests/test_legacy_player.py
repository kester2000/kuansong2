import os
import unittest

from runtime.process.player import decide, player


def view_for(moves, new_wall=None):
    observations = []

    def observe(scope, *parts):
        observations.append({"event_id":len(observations)+1,"scope":scope,"parts":list(parts)})

    observe("public",{"text":"主阶段 >> 第 2 回合"})
    observe("public",{"text":"请 [0号："},{"mention":"1"},{"text":"] 在公屏选择方向移动"})
    observe("private",{"text":"我的墙壁：空空空空"})
    for step, direction in enumerate(moves,1):
        observe("public",{"mention":"1"},{"text":f"[第 {step} 步] 向 {direction} 移动\n请继续行动（剩余时间 90 秒）"})
    if new_wall:
        observe("private",{"text":"我的墙壁："+new_wall})
    return {"version":1,"game":"long_night","seat":"1","can_act":True,
            "event_id":len(observations),"observations":observations,"step":len(moves),
            "round":2,"block_pool":[],"exits":1,"walls":new_wall}


@unittest.skipUnless(os.environ.get("TEST_OLD_PLAYER"),"requires the compiled kuansong_old")
class LegacyTurnProgressTests(unittest.TestCase):
    def test_repeated_action_is_redirected_until_new_evidence(self):
        loop = "右左"*5
        with player(os.environ["TEST_OLD_PLAYER"]) as handle:
            repeated = decide(handle,view_for(loop))
            changed = decide(handle,view_for(loop,"墙空空空"))
        self.assertNotEqual(repeated["action"],"右")
        self.assertTrue(any(row["action"]=="右" and "新线索" in row["reason"]
                            for row in repeated["trace"]["rejected"]))
        self.assertFalse(any("新线索" in row["reason"] for row in changed["trace"]["rejected"]))

    def test_progress_can_continue_after_twelve_moves(self):
        with player(os.environ["TEST_OLD_PLAYER"]) as handle:
            result = decide(handle,view_for("右"*8+"下"+"左"*6))
        self.assertIn(result["action"],"上下左右")
        self.assertFalse(any("新线索" in row["reason"] for row in result["trace"]["rejected"]))
