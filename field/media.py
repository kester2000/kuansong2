import asyncio
import base64
import hashlib
import re
from pathlib import Path
from urllib.request import HTTPRedirectHandler, build_opener

from state.ingest.media import describe_image, opening_sheet


MAX_IMAGE_BYTES = 24*1024*1024
QQ_IMAGE = re.compile(r"!\[[^\]\r\n]{0,128}\]\((https://qqbot\.ugcimg\.cn/[^)\s]+)\)")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_opening_png(url):
    with build_opener(NoRedirect()).open(url,timeout=8) as stream:
        data = stream.read(MAX_IMAGE_BYTES+1)
    if len(data)>MAX_IMAGE_BYTES or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("invalid opening PNG")
    return data


def archive(content, config, opening):
    key = hashlib.sha256(content).hexdigest()
    root = Path(config["data"]) / "media"
    path = root / key
    root.mkdir(parents=True,exist_ok=True)
    if not path.exists():
        path.write_bytes(content)
    return describe_image(path,Path(config.get("reader","build/linux/pool_reader")),opening)


async def enrich(raw, frame, config, driver):
    opening = opening_sheet(frame["parts"])
    if not any("image" in p for p in frame["parts"]):
        if opening and frame["scope"] == "public":
            for part in frame["parts"]:
                match = QQ_IMAGE.search(part.get("text",""))
                if match:
                    part["text"] = QQ_IMAGE.sub("",part["text"])
                    try:
                        data = await asyncio.to_thread(fetch_opening_png,match[1])
                        frame["parts"].append(await asyncio.to_thread(archive,data,config,True))
                    except (ValueError,OSError,KeyError,RuntimeError,TimeoutError):
                        pass
                    break
        return
    image_parts = [p for p in frame["parts"] if "image" in p]
    images = [s["data"] for s in raw["message"] if s["type"] == "image"]
    for part,source in zip(image_parts,images):
        try:
            info = await driver.call("get_image",{"file":source["file"]})
            if info.get("base64"):
                if len(info["base64"]) > MAX_IMAGE_BYTES*4//3:
                    continue
                content = base64.b64decode(info["base64"],validate=True)
            elif config.get("image_root") and info.get("file"):
                path = Path(info["file"]).resolve()
                if not path.is_relative_to(Path(config["image_root"]).resolve()) or path.stat().st_size > MAX_IMAGE_BYTES:
                    continue
                content = path.read_bytes()
            else:
                continue
            part.update(await asyncio.to_thread(archive,content,config,opening))
        except (ValueError,OSError,KeyError,RuntimeError,TimeoutError):
            # Text and the stable image reference still remain replayable.
            continue
