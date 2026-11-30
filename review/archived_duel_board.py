"""Recover a completed duel's two-panel board using its referee event and image cache."""
import base64
from io import BytesIO
import json
from pathlib import Path
import re
import sqlite3
import sys

from PIL import Image
from field.media import QQ_IMAGE, fetch_qq_png


def recover(dbfile, origin):
    with sqlite3.connect(dbfile.resolve().as_uri()+"?mode=ro",uri=True) as db:
        db.execute("pragma query_only=on")
        rows=db.execute("select seq,frame from events where seq>=? order by seq",(origin,))
        room=None
        end=None
        for seq,body in rows:
            frame=json.loads(body)
            raw=frame["raw"]
            if frame["normalized"]["scope"]!="public":continue
            text="".join(p.get("text","") for p in frame["normalized"]["parts"])
            if seq==origin:
                if not re.search(r"本局游戏人数为\s*2\s*人",text):return
                room=raw["group_id"]
            if room is None or room!=raw.get("group_id"):continue
            if seq>origin and "本局游戏人数为" in text:return
            if "游戏结束，公布分数" in text:end=raw["time"]
            if end is None:continue
            if raw["time"]>end+90:return
            segments=raw["message"]
            rawtext=segments if isinstance(segments,str) else "".join(
                s.get("data",{}).get("text","") for s in segments if s.get("type")=="text")
            media=dbfile.parents[2]/"media"
            contents=[]
            for p in frame["normalized"]["parts"]:
                digest=p.get("image","")
                if re.fullmatch(r"[a-f0-9]{64}",digest) and (media/digest).is_file():
                    contents.append((media/digest).read_bytes())
            if not contents:
                for link in QQ_IMAGE.findall(rawtext):
                    try:
                        contents.append(fetch_qq_png(link))
                    except (OSError,ValueError):
                        continue
            for data in contents:
                with Image.open(BytesIO(data)) as src:
                    if src.width!=1186 or not 710<=src.height<=860:continue
                    crop=src.convert("RGB").crop((0,src.height-572,1186,src.height))
                    output=BytesIO()
                    crop.save(output,format="PNG")
                    return dict(event=seq,size=src.size,crop=base64.b64encode(output.getvalue()).decode())


if __name__=="__main__":
    origin=int(sys.argv[1])
    found=[r for path in Path("/opt/kuansong/private/data/recordings").rglob("matches.sqlite3")
           if (r:=recover(path,origin))]
    print(json.dumps(found))
