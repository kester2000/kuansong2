import asyncio
import json
import uuid
from collections import deque
from contextlib import asynccontextmanager

from websockets.asyncio.client import connect


class SnowLuma:
    def __init__(self, ws):
        self.ws = ws
        self.events = asyncio.Queue(maxsize=4096)
        # The consumer may be preparing an action while the pump already
        # holds the corresponding private receipt behind the public prompt.
        self.recent_private = deque(maxlen=256)
        self.pending = {}
        self.info_waiter = None

    async def pump(self):
        try:
            async for raw in self.ws:
                item = json.loads(raw)
                future = self.pending.get(item.get("echo"))
                if future and not future.done():
                    future.set_result(item)
                elif item.get("post_type") == "message":
                    if item.get("message_type") == "private" and item.get("message_id") is not None:
                        self.recent_private.append(item)
                    if self.info_waiter:
                        config, future = self.info_waiter
                        text = self.info_reply(item,config)
                        if text and not future.done():
                            future.set_result(text)
                    self.events.put_nowait(item)
        finally:
            for future in self.pending.values():
                if not future.done():
                    future.set_exception(ConnectionError("SnowLuma disconnected"))
            await self.events.put(None)

    async def receive(self):
        item = await self.events.get()
        if item is None:
            raise ConnectionError("SnowLuma disconnected")
        return item

    async def call(self, action, params):
        echo = uuid.uuid4().hex
        future = asyncio.get_running_loop().create_future()
        self.pending[echo] = future
        try:
            await self.ws.send(json.dumps(dict(action=action, params=params, echo=echo)))
            response = await asyncio.wait_for(future, 15)
            if response.get("status") != "ok" or response.get("retcode") != 0:
                raise RuntimeError(f"{action} failed: {response.get('retcode')}")
            return response["data"]
        finally:
            self.pending.pop(echo, None)

    @staticmethod
    def info_reply(item,config):
        if (item.get("message_type") != "group" or str(item.get("user_id"))!=config["referee"]
                or str(item.get("group_id"))!=config["group"] or str(item.get("self_id"))!=config["account"]):
            return None
        parts=item.get("message",[])
        if not isinstance(parts,list) or not any(p.get("type")=="at" and str(p["data"].get("qq"))==config["account"] for p in parts):
            return None
        text="".join(p["data"]["text"] for p in parts if p.get("type")=="text")
        return text if "该房间未进行游戏" in text or ("游戏名称" in text and "配置信息" in text) else None

    async def referee_command(self,config,command):
        result=await self.call("send_group_msg",{"group_id":int(config["group"]),"message":[
            {"type":"at","data":{"qq":config["referee"]}},{"type":"text","data":{"text":" "+command}}]})
        return str(result["message_id"])

    async def room_info(self,config,prefix):
        future=asyncio.get_running_loop().create_future()
        self.info_waiter=(config,future)
        try:
            sent=await self.referee_command(config,prefix+"游戏信息")
            try:
                return await asyncio.wait_for(asyncio.shield(future),5)
            except TimeoutError:
                data=await self.call("get_group_msg_history",{"group_id":int(config["group"]),"count":30})
                rows=data.get("messages",[])
                anchor=next((i for i,r in enumerate(rows) if str(r.get("message_id"))==sent),None)
                if anchor is not None:
                    for row in rows[anchor+1:]:
                        text=self.info_reply({**row,"message_type":"group","self_id":config["account"]},config)
                        if text:
                            return text
                return await asyncio.wait_for(future,3)
        finally:
            self.info_waiter=None
            future.cancel()

    async def send_group(self, group, text):
        data = await self.call("send_group_msg", {"group_id":int(group),"message":[
            {"type":"text","data":{"text":text}}]})
        return str(data["message_id"])


@asynccontextmanager
async def connection(url, token):
    async with connect(url, additional_headers={"Authorization":"Bearer " + token} if token else {},
                       max_size=8 * 1024 * 1024) as ws:
        driver = SnowLuma(ws)
        task = asyncio.create_task(driver.pump())
        try:
            yield driver
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
