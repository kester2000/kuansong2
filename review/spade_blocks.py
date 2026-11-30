"""Match the interior walls of each postgame block to the public opening pool."""
import argparse
import gzip
import json
from pathlib import Path

from PIL import Image


WALL_COLOR={(255,255,255):"空",(0,0,0):"普通",(0,240,119):"树篱",
            (248,205,225):"门",(234,104,162):"门"}

def load_catalog(path):
    raw=path.read_text(encoding="utf-8").split('k_block_json = R"json(',1)[1].split(')json"',1)[0]
    return json.loads(raw)


def recover(image,ids,catalog):
    result={}
    for br in range(3):
        for bc in range(3):
            possible=[]
            for ident in ids:
                ok=True
                for cell in catalog[ident]["cells"]:
                    r,c=cell["pos"]["y"],cell["pos"]["x"]
                    x,y=56+60*(3*bc+c),37+60*(3*br+r)
                    # Use only internal edges, as joining two blocks can put
                    # an additional wall on either side of their boundary.
                    for include,d,dx,dy in ((c<2,"right",30,0),(r<2,"bottom",0,30)):
                        if not include:continue
                        observed=WALL_COLOR.get(image.getpixel((x+dx,y+dy)))
                        expected=cell[d]["type"].split(" ")[0]
                        if observed and observed!=expected:ok=False
                    terrain=image.getpixel((x+17,y+19))
                    group={(255,219,96):("逃生舱",),(115,48,154):("传送门","单向传送门"),
                           (133,99,255):("单向传送门","传送门"),
                           (1,176,241):("水洼","传送门","单向传送门")}.get(terrain)
                    if group and cell["ground"]["type"] not in group:ok=False
                    if cell["ground"]["type"]=="逃生舱" and terrain!=(255,219,96):ok=False
                    if not ok:break
                if ok:possible.append(dict(id=ident,name=catalog[ident]["name"]))
            result[f"{br+1},{bc+1}"]=possible
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("catalog","packets","boards","output"):p.add_argument(arg,type=Path)
    a=p.parse_args()
    catalog=load_catalog(a.catalog)
    packets=json.loads(gzip.decompress(a.packets.read_bytes()))
    results={}
    for crop in sorted(a.boards.glob("*.png")):
        with Image.open(crop) as source:
            results[crop.stem]=recover(source.convert("RGB"),packets[crop.stem][0]["view"]["block_pool"],catalog)
    a.output.write_text(json.dumps(results,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print({k:[len(options) for options in row.values()] for k,row in results.items()})
