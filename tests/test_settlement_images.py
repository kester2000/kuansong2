import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from field.media import settlement_images
from field.record import Journal


class SettlementImagesTests(unittest.IsolatedAsyncioTestCase):
    async def test_named_images_follow_match_and_public_result_headers(self):
        png = b"\x89PNG\r\n\x1a\n"
        with tempfile.TemporaryDirectory() as tmp:
            journal = Journal(":memory:")
            self.addCleanup(journal.db.close)
            config = {"data":tmp,"account":"123"}
            folder = Path(tmp,"recordings","123","match-18")

            async def ingest(text, origin=18, scope="public", parts=()):
                await settlement_images({"scope":scope,"parts":[{"text":text},*parts]},config,journal,origin)

            with patch("field.media.fetch_qq_png",side_effect=[OSError(),png+b"track",png+b"map"]) as fetch:
                link = "![image](https://qqbot.ugcimg.cn/example)"
                await ingest("[0号]玩家本回合的完整行动轨迹：\n"+link)
                await ingest("完整行动轨迹：\n"+link,scope="private")
                fetch.assert_not_called()
                await ingest("完整行动轨迹：\n"+link)
                await ingest("玩家分数细则：")
                content = png+b"scores"
                digest = hashlib.sha256(content).hexdigest()
                Path(tmp,"media").mkdir()
                Path(tmp,"media",digest).write_bytes(content)
                await ingest("",parts=[{"image":digest}])
                await ingest(link,origin=19)
                await ingest("[](%7B%22version%22%3A2%7D)\n"+link)
                await ingest(link)
                self.assertEqual(fetch.call_count,3)
            self.assertEqual({p.name:p.read_bytes() for p in folder.iterdir()},
                             {name+".png":png+name.encode() for name in ("track","scores","map")})
