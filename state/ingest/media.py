import hashlib
import json
import subprocess
from pathlib import Path

SIGNATURES = Path(__file__).resolve().parents[1] / "games/long_night/vision/block-signatures.json"


def opening_sheet(parts):
    return any("本局可能出现的区块" in p.get("text","") for p in parts)


def describe_image(path, reader, opening):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    part = {"image":digest}
    if opening:
        req = {"image":str(path.resolve()),"signatures":str(SIGNATURES)}
        proc = subprocess.run([reader],input=json.dumps(req),capture_output=True,encoding="utf-8",timeout=10)
        if proc.returncode == 0:
            report = json.loads(proc.stdout)
            if report["ok"]:
                part["blocks"] = report["ids"]
                part["confidence"] = report["confidence"]
    return part


def local_images(frame, folder, reader):
    opening = opening_sheet(frame["parts"])
    for i,part in enumerate(frame["parts"]):
        if "image" not in part:
            continue
        path = Path(part["image"]).resolve()
        # Only generated artifacts inside this match may enter its archive.
        if path.is_relative_to(folder) and path.is_file():
            frame["parts"][i] = describe_image(path,reader,opening)
        else:
            frame["parts"][i] = {"image":"unavailable"}
