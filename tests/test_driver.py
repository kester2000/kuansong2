import asyncio
import json
import unittest
from websockets.asyncio.server import serve
from field.drivers.snowluma import connection


class OneBotTests(unittest.IsolatedAsyncioTestCase):
    async def test_room_reply_before_send_receipt(self):
        config = {"account":"1","group":"3","referee":"2"}
        async def endpoint(ws):
            action = json.loads(await ws.recv())
            self.assertEqual(action["params"]["message"][0]["data"]["qq"],"2")
            self.assertEqual(action["params"]["message"][1]["data"]["text"].strip(),"/游戏信息")
            for sender,group,recipient in ((8,3,1),(2,4,1),(2,3,9),(2,3,1)):
                await ws.send(json.dumps({"post_type":"message","message_type":"group",
                    "user_id":sender,"self_id":1,"group_id":group,"message":[
                    {"type":"at","data":{"qq":str(recipient)}},
                    {"type":"text","data":{"text":f"游戏名称：漫漫长夜\n配置信息：{sender}/{group}/{recipient}"}}]}))
            await ws.send(json.dumps({"echo":action["echo"],"status":"ok","retcode":0,"data":{"message_id":7}}))
            await ws.wait_closed()
        async with serve(endpoint,"127.0.0.1",0) as server:
            port = server.sockets[0].getsockname()[1]
            async with connection(f"ws://127.0.0.1:{port}","") as driver:
                self.assertTrue((await driver.room_info(config,"/")).endswith("2/3/1"))

    async def test_event_then_correlated_receipt(self):
        async def endpoint(ws):
            self.assertEqual(ws.request.headers["Authorization"],"Bearer mock")
            await ws.send(json.dumps({"post_type":"message","message_id":7}))
            action = json.loads(await ws.recv())
            self.assertEqual(action["action"],"send_group_msg")
            self.assertEqual(action["params"]["message"][0]["data"]["text"],"停止")
            await ws.send(json.dumps({"echo":action["echo"],"status":"ok","retcode":0,
                                      "data":{"message_id":8}}))
            await ws.wait_closed()
        async with serve(endpoint,"127.0.0.1",0) as server:
            port = server.sockets[0].getsockname()[1]
            async with connection(f"ws://127.0.0.1:{port}","mock") as driver:
                self.assertEqual((await driver.receive())["message_id"],7)
                self.assertEqual(await driver.send_group("3","停止"),"8")
