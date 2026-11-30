import json
import time

from field.record import SEND_UNKNOWN, WAIT_FOR_PROMPT


async def catch_up(driver, config, session):
    """Reconcile both streams before resuming on an authoritative new prompt."""
    if not session.origin:
        return
    config = {**config,"group":session.active_group}
    db = session.journal.db
    paused = session.journal.flag("paused")
    recovering_send = paused in (SEND_UNKNOWN, WAIT_FOR_PROMPT)
    if paused not in ("", "历史缺口", SEND_UNKNOWN, WAIT_FOR_PROMPT):
        return
    events = [json.loads(row[0])["raw"] for row in db.execute(
        "SELECT frame FROM events WHERE seq>=? ORDER BY seq",(session.origin,))]
    since = min((r.get("time",0) for r in events), default=0)
    pending = []
    for scope,action,params in [
            ("group","get_group_msg_history",{"group_id":int(config["group"])}),
            ("private","get_friend_msg_history",{"user_id":int(config["referee"])})]:
        anchors = [str(r["message_id"]) for r in events if r["message_type"] == scope]
        anchor = anchors[-1] if anchors else None
        found = False
        seen = set()
        cursor = {}
        for _ in range(100):
            data = await driver.call(action,{**params,**cursor,"count":100})
            rows = data["messages"]
            if not isinstance(rows,list):
                raise ValueError("invalid history page")
            ordered = sorted(rows, key=lambda r:(r["time"], r.get("message_seq") or 0))
            for row in reversed(ordered):
                key = str(row["message_id"])
                if key == anchor or (not anchor and row["time"] < since):
                    found = True
                    break
                if key not in seen:
                    seen.add(key)
                    pending.append({**row,"message_type":scope,"post_type":"message",
                                    "self_id":config["account"],**({"group_id":config["group"]} if scope=="group" else {})})
            if found or len(rows)<100:
                found = found or anchor is None
                break
            next_id = ordered[0]["message_id"]
            if next_id == cursor.get("message_id"):
                break
            cursor = {"message_id":next_id}
        if not found:
            if not recovering_send:
                session.journal.mark("paused","历史缺口")
            raise ValueError("history boundary missing")
    ordered = sorted(reversed(pending), key=lambda r:r["time"])
    newest_group = next((r for r in reversed(ordered) if r["message_type"]=="group"), None)
    if recovering_send:
        session.journal.mark("paused", WAIT_FOR_PROMPT)
    elif paused == "历史缺口":
        session.journal.mark("paused", "")
    origin = session.origin
    for raw in ordered:
        # A prompt already delivered during reconnect can also be in the socket queue.
        # Ingest it once, and only act when the referee has demonstrably advanced.
        fresh = (recovering_send and session.origin == origin and raw is newest_group
                 and str(raw["user_id"]) == config["referee"]
                 and 0 <= time.time() - raw["time"] < 5
                 and session.journal.flag("paused") == WAIT_FOR_PROMPT)
        await session.ingest(raw,driver,replaying=not fresh)
