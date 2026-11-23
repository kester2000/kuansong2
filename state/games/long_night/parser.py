"""Interpret visible Long Night referee messages from either transport."""
import re

TURN = re.compile(r"请\s*(?:\[\d+号：)?@([^\s\]]+)\]?\s+在公屏选择方向移动")
MARKDOWN_TURN = re.compile(
    r"(\s*请\s*(?:\[\d+号：)?)\[@[^\]\r\n]+\]"
    r"\(mqqapi://markdown/mention\?[^)\r\n]+\)(\]?\s+在公屏选择方向移动)"
)
WALLS = re.compile(r"[空墙]{4}")
SEAT = re.compile(r"\[(\d+)号：@([^\s\]]+)\]")


def canonical_turn_parts(parts):
    if parts and "mention" in parts[0] and all("text" in part for part in parts[1:]):
        body = "".join(part["text"] for part in parts[1:])
        turn = MARKDOWN_TURN.match(body)
        if turn:
            # The leading OneBot mention identifies the player. The link label is a display name.
            return [{"text":turn[1]}, parts[0], {"text":turn[2]+body[turn.end():]}]
    return parts


def text_of(parts):
    return "".join(p["text"] if "text" in p else "@"+p["mention"] if "mention" in p else ""
                   for p in canonical_turn_parts(parts))


def update_public(state, text, parts):
    for position, peer in SEAT.findall(text):
        state.positions[peer] = int(position)
    opening = re.search(r"本局游戏人数为 (\d+) 人，逃生舱数量为 (\d+) 个", text)
    if opening:
        state.player_count, state.exits = map(int,opening.groups())
    if "捕捉目标变更为下家" in text:
        state.target_direction = 1
    if "本局可能出现的区块" in text:
        sheet = next((part for part in parts if "blocks" in part), {})
        state.pool = sheet.get("blocks",[])
        state.confidence = sheet.get("confidence")
    phase = re.search(r"主阶段 >> 第 (\d+) 回合",text)
    if phase:
        state.round = int(phase[1])
    if "首轮玩家保护" not in text:
        for peer in re.findall(r"@([^\s\]]+)\]? (?:被捕捉！|退出游戏|已抵达【逃生舱】！不再参与)",text):
            state.eliminated.add(peer)
