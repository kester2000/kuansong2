"""Exercise real Linux matches, replay, isolation, seed pairing and the review endpoints."""
import base64
import json
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request,urlopen
import uuid

from contracts.validate import validate
from relay.session import run
from review.replay import verify
from review.report import catalog,read_rows
from review.web.server import handler

ROOT = Path(__file__).resolve().parents[1]


def main():
    base = ROOT / "build/verified-matches"
    batch = base / uuid.uuid4().hex
    batch.mkdir(parents=True)
    players = [ROOT / "build/linux-players/long_night" / name for name in ("greedy_walk","random_walk")]
    def play(i):
        return run(ROOT/"build/linux/kuansong_cli",players,42,batch/f"{i}-0",300)
    with ThreadPoolExecutor(2) as pool:
        a,b = pool.map(play,range(2))
    assert a["status"] == b["status"] == "settled", (a,b)
    assert a["scores"] == b["scores"] and not a["faults"] and not b["faults"]
    for i,path in enumerate(players,1):
        streams = []
        for j in range(2):
            trace=batch/f"{j}-0"/f"trace-{i}.jsonl"
            count=verify(trace,path)
            assert count>0
            rows=list(read_rows(trace))
            for row in rows:
                if row["phase"]=="start":
                    validate(row["view"],"view.schema.json")
                else:
                    validate(row["response"],"action.schema.json")
            streams.append([r["response"] for r in rows if r["phase"]=="finish"])
        assert streams[0]==streams[1]
    frames=list(read_rows(batch/"0-0/events.jsonl"))
    assert any("blocks" in p for e in frames for p in e.get("parts",[]))
    for i in ("1","2"):
        others={e["id"] for e in frames if e.get("scope")=="private" and e.get("target")!=i}
        assert others
        for row in read_rows(batch/"0-0"/f"trace-{i}.jsonl"):
            if row["phase"]=="start":
                assert not others.intersection(o["event_id"] for o in row["view"]["observations"])
    server=ThreadingHTTPServer(("127.0.0.1",0),handler(base,"test-only",batch/"published"))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    url=f"http://127.0.0.1:{server.server_port}"
    auth={"Authorization":"Basic "+base64.b64encode(b"review:test-only").decode()}
    try:
        try:
            urlopen(url,timeout=10)
            raise AssertionError("authentication missing")
        except HTTPError as error:
            assert error.code==401
        for path in ("/","/api/results",f"/match/{batch.name}/0","/api/recordings","/field"):
            with urlopen(Request(url+path,headers=auth),timeout=10) as res:
                assert res.status==200
        try:
            urlopen(Request(url+"/private",headers=auth),timeout=10)
            raise AssertionError("unexpected route")
        except HTTPError as error:
            assert error.code==404
    finally:
        server.shutdown()
        server.server_close()
    print(json.dumps({"batch":str(batch),"scores":a["scores"],"decisions_per_match":a["decisions"],
                      "replay":"identical","isolation":"verified","dashboard":"verified"},ensure_ascii=False))


if __name__ == "__main__":
    main()
