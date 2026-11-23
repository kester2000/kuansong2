import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import uuid
from relay.session import run


def measure(root, executable, counts):
    root.mkdir(parents=True,exist_ok=False)
    rows=[]
    for width in counts:
        begin=time.monotonic()
        def job(i):
            return run(Path("build/linux/kuansong_cli").resolve(),[executable]*2,42+i,
                       root/f"p{width}-{i}",300)
        with ThreadPoolExecutor(width) as pool:
            outcomes=list(pool.map(job,range(width)))
        wall=time.monotonic()-begin
        finished=sum(x["status"]=="settled" for x in outcomes)
        rows.append({"parallel":width,"settled":finished,"batch_seconds":wall,
                     "matches_per_second":finished/wall,
                     "state_seconds":sum(x["profile"]["state"] for x in outcomes),
                     "python_cpu_fraction":sum(x["profile"]["python_cpu"] for x in outcomes) / sum(x["profile"]["wall"] for x in outcomes),
                     "strategy_seconds":sum(x["profile"]["strategy"] for x in outcomes)})
        (root/"profile.json").write_text(json.dumps(rows,indent=2))
    return rows


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--width",nargs="+",type=int,default=[1,2,4,8,16])
    p.add_argument("--player",type=Path,default=Path("build/linux-players/long_night/stop_baseline"))
    p.add_argument("--output",type=Path,default=Path("build/profiles"))
    a=p.parse_args()
    if min(a.width)<1 or len(set(a.width))!=len(a.width):
        p.error("widths must be distinct positive numbers")
    print(json.dumps(measure(a.output/uuid.uuid4().hex,a.player.resolve(),a.width),indent=2))
