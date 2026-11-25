import os
import unittest

from runtime.process.player import decide, player


def moving_stops_view(audible):
    observations = []

    def append(*parts, scope="public"):
        observations.append({
            "event_id": len(observations) + 1, "scope": scope,
            "parts": [{"text": part} if isinstance(part, str) else part for part in parts],
        })

    def turn(seat):
        append(f"请 [{seat}号：", {"mention": str(seat)}, "] 在公屏选择方向移动")

    def walk(step, direction, heard=False):
        terrain = "移动进入【树丛】，请其他玩家留意私信声响信息！" if heard else ""
        append(f"[第 {step} 步] 向 {direction} 移动。{terrain} 请继续行动（剩余时间 90 秒）")

    def stop(seat, arrows):
        append(f"[第 {len(arrows)+1} 步] 您选择主动停止行动，本回合结束！")
        append(f"[{seat}号]玩家本回合的完整行动轨迹：\n{arrows}(停止)")

    append("本局游戏人数为 2 人，逃生舱数量为 1 个。")
    for round_number in (1, 2, 3):
        append(f"主阶段 >> 第 {round_number} 回合")
        turn(0)
        walk(1, "左")
        stop(0, "←")
        turn(1)
        if round_number == 1:
            append("【开局】\n您所在位置的四周墙壁信息，按照 上下左右 顺序分别是：\n空空空空", scope="private")
        if round_number == 3:
            walk(1, "上")
            walk(2, "上", audible)
            walk(3, "上", audible)
            break
        walk(1, "右")
        walk(2, "右")
        stop(1, "→→")
        if round_number == 1:
            append("金币公示\n[1号：", {"mention": "1"}, "] 获得了 1 枚金币，当前共持有 1 枚金币。")
    return {
        "version": 1, "game": "long_night", "seat": "1", "can_act": True, "round": 3,
        "step": 3, "exits": 1, "target_position": 0, "walls": None,
        "block_pool": [str(i) for i in range(1, 14)] + ["E1", "E2", "E3"],
        "event_id": len(observations), "observations": observations,
    }


@unittest.skipUnless(os.environ.get("TEST_REVIEWED_DUEL"), "requires a compiled reviewed duel player")
class HandoverTests(unittest.TestCase):
    def test_leading_second_seat_after_repeated_moving_stops(self):
        # The rival has stopped, we hold a coin, and two preceding rounds
        # continued after the same two moving stops. We still need to play.
        for audible in (False, True):
            with self.subTest(audible=audible), player(os.environ["TEST_REVIEWED_DUEL"]) as handle:
                response = decide(handle, moving_stops_view(audible))
                self.assertIn(response["action"], ("上", "下", "左", "右"))
