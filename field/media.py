import base64
import hashlib
from pathlib import Path

from state.ingest.media import describe_image, opening_sheet


async def enrich(raw, frame, config, driver):
    if not any("image" in p for p in frame["parts"]):
        return
    image_parts = [p for p in frame["parts"] if "image" in p]
    images = [s["data"] for s in raw["message"] if s["type"] == "image"]
    root = Path(config["data"]) / "media"
    root.mkdir(parents=True,exist_ok=True)
    for part,source in zip(image_parts,images):
        try:
            info = await driver.call("get_image",{"file":source["file"]})
            if info.get("base64"):
                if len(info["base64"]) > 32*1024*1024:
                    continue
                content = base64.b64decode(info["base64"],validate=True)
            elif config.get("image_root") and info.get("file"):
                path = Path(info["file"]).resolve()
                if not path.is_relative_to(Path(config["image_root"]).resolve()) or path.stat().st_size > 24*1024*1024:
                    continue
                content = path.read_bytes()
            else:
                continue
            key = hashlib.sha256(content).hexdigest()
            path = root / key
            if not path.exists():
                path.write_bytes(content)
            part.update(describe_image(path,Path(config.get("reader","build/linux/pool_reader")),
                                       opening_sheet(frame["parts"])))
        except (ValueError,OSError,KeyError,RuntimeError,TimeoutError):
            # Text and the stable image reference still remain replayable.
            continue
