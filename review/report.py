import json
import re
from collections import defaultdict
from pathlib import Path


def read_rows(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def classify(events):
    text = "".join(p.get("text","") for e in events for p in e.get("parts",[]))
    if "碰撞【墙壁】" in text:
        return "撞墙"
    if "选择主动停止行动" in text:
        return "停止"
    if re.search(r"第\s*\d+\s*步\]\s*向",text):
        return "移动"
    return "未知"


def describe(folder):
    result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    frames = list(read_rows(folder / "events.jsonl")) if (folder / "events.jsonl").exists() else []
    steps = []
    for file in folder.glob("trace-*.jsonl"):
        seat = file.stem.removeprefix("trace-")
        view = None
        for row in read_rows(file):
            if row["phase"] == "start":
                view = row["view"]
            elif row["phase"] == "finish" and view:
                response = row["response"]
                steps.append((view["event_id"],seat,response,view.get("round",0)))
    steps.sort(key=lambda item:item[0])
    actions = []
    boundaries = [event["id"] for event in frames if event["type"] == "ack"]
    for i,(seq,seat,response,round_number) in enumerate(steps):
        # Commands are dispatched after the ack draining the preceding command.
        floor = next((n for n in boundaries if n >= seq), seq)
        end = next((n for n in boundaries if n > floor), frames[-1]["id"] if frames else floor)
        visible = [e for e in frames if floor < e["id"] <= end and
                   (e.get("scope") == "public" or e.get("target") == seat)]
        outcome = classify(visible)
        action = response["action"]
        trace = response["trace"]
        expectation = trace["expected"]
        expected = {"本座位结束当前行动轮":"停止","移动一步":"移动"}.get(expectation)
        evidence = {"expected_text":expectation,"evidence":trace["evidence"],
                    "candidates":trace["candidates"],"rejected":trace["rejected"]}
        actions.append(dict(index=i+1,seat=seat,round=round_number,event=seq,action=action,expected=expected,
                            actual=outcome,trace=evidence,matched=None if outcome=="未知" or expected is None else outcome==expected))
    return {"game":"long_night","status":result["status"],"seed":result["seed"],
            "scores":result["scores"],"rank":result["rank"],"faults":list(result["faults"]),
            "strategies":{s:v["name"] for s,v in result["strategies"].items()},
            "steps":actions,"turning_points":[s["index"] for s in actions if s["matched"] is False]}


def catalog(root):
    reports = {}
    stats = defaultdict(lambda: {"games":0,"first":0,"faults":0})
    for batch in sorted(root.glob("*")):
        if not re.fullmatch(r"[a-f0-9]{32}",batch.name):
            continue
        latest = {}
        for file in batch.glob("*-*/result.json"):
            if not re.fullmatch(r"\d+-\d+",file.parent.name):
                continue
            game,attempt = map(int,file.parent.name.split("-"))
            if game not in latest or attempt > latest[game][0]:
                latest[game] = attempt,file.parent
        for game,(_,folder) in sorted(latest.items()):
            report = describe(folder)
            reports[f"{batch.name}/{game}"] = report
            for seat,strategy in report["strategies"].items():
                row = stats[strategy]
                row["faults"] += seat in report["faults"]
                if report["status"]=="settled":
                    row["games"] += 1
                    row["first"] += report["rank"][seat]==1 and seat not in report["faults"]
    return reports,dict(stats)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("match", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    text = json.dumps(describe(args.match), ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(text + "\n",encoding="utf-8")
    else:
        print(text)
