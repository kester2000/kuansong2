import asyncio
import base64
import hashlib
import logging
import re
import tempfile
from pathlib import Path
from urllib.request import HTTPRedirectHandler, build_opener

from state.ingest.media import describe_image, opening_sheet


MAX_IMAGE_BYTES = 24*1024*1024
QQ_IMAGE = re.compile(r"!\[[^\]\r\n]{0,128}\]\((https://qqbot\.ugcimg\.cn/[^)\s]+)\)")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_qq_png(url):
    with build_opener(NoRedirect()).open(url,timeout=8) as stream:
        data = stream.read(MAX_IMAGE_BYTES+1)
    if len(data)>MAX_IMAGE_BYTES or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("invalid QQ PNG")
    return data


fetch_opening_png = fetch_qq_png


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


def store_result_image(folder, role, parts):
    """Keep named originals so a match can be reviewed after CDN links expire."""
    media = folder.parents[2] / "media"
    text = "".join(p.get("text","") for p in parts)
    link = QQ_IMAGE.search(text)
    digests = [p["image"] for p in parts if re.fullmatch("[0-9a-f]{64}",p.get("image",""))]
    path = next((media / digest for digest in digests if (media / digest).is_file()),None)
    if path:
        content = path.read_bytes()
    elif link:
        content = fetch_qq_png(link[1])
    else:
        raise ValueError("result image unavailable")
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        extension = "png"
    elif content.startswith(b"\xff\xd8\xff"):
        extension = "jpg"
    elif content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        extension = "webp"
    else:
        raise ValueError("unsupported result image")
    folder.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder,delete=False) as tmp:
        temporary = Path(tmp.name)
        try:
            tmp.write(content)
            tmp.close()
            temporary.replace(folder / f"{role}.{extension}")
        finally:
            temporary.unlink(missing_ok=True)


async def settlement_images(frame, config, journal, origin):
    if not origin or frame["scope"] != "public":
        return
    parts = frame["parts"]
    text = "".join(p.get("text","") for p in parts)
    # The final board is a standalone image immediately after the labelled
    # score sheet. Round summaries contain a player's number before the title.
    label = re.search(r"(?m)^\s*(完整行动轨迹|玩家分数细则)[：:]\s*",text)
    state_key = "settlement_image"
    prefix = f"{origin}/"
    if label:
        role = "track" if label[1] == "完整行动轨迹" else "scores"
        journal.mark(state_key,prefix+role)
    else:
        pending = journal.flag(state_key)
        caption = re.sub(r"\[\]\(%7B[^()\s]*%7D\)","",QQ_IMAGE.sub("",text),flags=re.I)
        if not pending.startswith(prefix) or caption.strip():
            return
        role = pending[len(prefix):]
        if role not in ("track","scores","map"):
            return
    if not (QQ_IMAGE.search(text) or any("image" in p for p in parts)):
        return
    folder = Path(config["data"]) / "recordings" / config["account"] / f"match-{origin}"
    for attempt in range(2):
        try:
            await asyncio.to_thread(store_result_image,folder,role,parts)
            break
        except (ValueError,OSError,TimeoutError) as error:
            if attempt:
                logging.warning("Result image %s/%s unavailable: %s",origin,role,type(error).__name__)
    # Advance even if the CDN failed, so the next image keeps its correct name.
    journal.mark(state_key,prefix+"map" if role in ("scores","track") else "")
