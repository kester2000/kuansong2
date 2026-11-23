import json


async def catch_up(driver, config, session):
    """Only resume on two contiguous streams and settled sends."""
    if not session.origin:
        return
    config = {**config,"group":session.active_group}
    db = session.journal.db
    if session.journal.flag("paused") and session.journal.flag("paused") != "历史缺口":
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
            for row in sorted(rows,key=lambda r:r["time"],reverse=True):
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
            next_id = min(rows,key=lambda r:r["time"])["message_id"]
            if next_id == cursor.get("message_id"):
                break
            cursor = {"message_id":next_id}
        if not found:
            session.journal.mark("paused","历史缺口")
            raise ValueError("history boundary missing")
    # Recovered observations update state silently. Live decisions require a fresh prompt.
    for raw in sorted(pending,key=lambda r:r["time"]):
        await session.ingest(raw,driver,replaying=True)
    session.journal.mark("paused","")
