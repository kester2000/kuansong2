"""Recompute a field challenge from raw referee scores and build a verified lane router."""
import argparse
import re
import statistics
from pathlib import Path

from bench.adaptive_round import read, write
from bench.field_challenge import summarize
from bench.selection import binary_hash
from bench.strategy_router import build
from bench.zero_sum import zero_sum_scores
from runtime.process.player import decide, player
from runtime.strategy_names import BY_NAME, strategy_name


def audit(directory):
    inputs = read(directory / "manifest.json")
    candidate = Path(inputs["candidate"]).name
    incumbent = Path(inputs["incumbent"]).name
    rivals = [Path(path).name for path in inputs["rivals"]]
    size = inputs["size"]
    swap_seats = inputs.get("seat_order") == "swap_candidate_incumbent"
    if "seat_order" in inputs and (not swap_seats or size < 3):
        raise ValueError("unknown direct seat rotation")
    rows = []
    for index in range(inputs["seeds"]):
        seed = inputs["first_seed"] + index
        row = read(directory / f"{seed}.json")
        direct = index % 2 == 0
        offset = index // 2 % len(rivals)
        fixed = (rivals[offset:] + rivals[:offset])[:size-1]
        lineups = [[candidate, incumbent, *fixed[:size-2]]] if direct else [
            [candidate, *fixed], [incumbent, *fixed]]
        if direct and swap_seats:
            lineups.append([incumbent, candidate, *fixed[:size-2]])
        if row["seed"] != seed or row["direct"] != direct or len(row["games"]) != size*len(lineups):
            raise ValueError(f"incomplete or incorrect rotations at {seed}")
        differences = []
        for seat in range(size):
            scores = {}
            for i, lineup in enumerate(lineups):
                game = row["games"][seat*len(lineups)+i]
                order = lineup[seat:] + lineup[:seat]
                raw = game["raw"]
                if game["order"] != order or set(raw) != {str(k+1) for k in range(size)}:
                    raise ValueError(f"unexpected seat or score at {seed}")
                points = zero_sum_scores(raw)
                scores.update({name:points[str(j)] for j,name in enumerate(order,1)
                               if name in (candidate,incumbent)})
                if direct:
                    differences.append(scores[candidate] - scores[incumbent])
            if not direct:
                differences.append(scores[candidate] - scores[incumbent])
        if statistics.mean(differences) != row["gain"]:
            raise ValueError(f"incorrect stored gain at {seed}")
        rows.append(row)
    report = summarize(inputs,rows)
    if report != read(directory/"report.json"):
        raise ValueError("report differs from the raw seed journals")
    return report


def release(previous, output, gates, duel_check=None, confirmation_first=None):
    if not re.fullmatch(r"round-[0-9]{2}",output.name):
        raise ValueError("expected a numbered release directory")
    baseline = read(previous)
    previous_router = baseline["winner"]
    if binary_hash(Path(previous_router["path"])) != previous_router["sha256"]:
        raise ValueError("previous router digest changed")
    lanes = {size:dict(baseline["lanes"][size]["winner"]) for size in ("2","3","4")}
    exact = dict(baseline.get("exact_seats",{}))
    approvals = {}
    if confirmation_first and len(gates) != 1:
        raise ValueError("specify a single replication for its original comparison")
    for directory in gates:
        result = audit(directory)
        inputs = result["inputs"]
        size = str(inputs["size"])
        if not result["pass_gate"] or not 2 <= int(size) <= 8 or size in approvals:
            raise ValueError("this gate cannot authorize the requested lane")
        if int(size)>2 and inputs.get("seat_order") != "swap_candidate_incumbent":
            raise ValueError("multiplayer promotion requires exchanging both policies with the same other seats")
        current = lanes[size] if int(size)<4 else exact.get(size,lanes["4"])
        if inputs["players"][inputs["incumbent"]] != current["sha256"]:
            raise ValueError("the tested incumbent differs from the live lane")
        if inputs["environment"]["plugin_sha256"] != binary_hash(Path("build/linux/plugins/long_night/libgame.so")):
            raise ValueError("the promotion gate must use the pinned reference judge")
        candidate = Path(inputs["candidate"])
        sha = binary_hash(candidate)
        if sha != inputs["players"][str(candidate)]:
            raise ValueError("tested candidate digest changed")
        updated = dict(name=candidate.name,path=candidate.relative_to(Path.cwd()).as_posix(),sha256=sha)
        if int(size)<4:
            lanes[size] = updated
        else:
            exact[size] = updated
        approvals[size] = dict(report=(directory/"report.json").as_posix(),
                               sha256=binary_hash(directory/"report.json"))
        if confirmation_first:
            from bench.field_confirmation import confirm
            replication = confirm(confirmation_first,directory)
            if not replication["confirmed"]:
                raise ValueError("the independent replication and its pooled results must both pass")
            approvals[size]["confirmation"] = replication
        if size == "2":
            if duel_check is None:
                raise ValueError("the online walked-stop difference requires a duel cross-check")
            checked = audit(duel_check)
            other = checked["inputs"]
            if not checked["pass_gate"] or any(other[k] != inputs[k] for k in ("candidate","incumbent","size")):
                raise ValueError("online-rule cross-check did not verify this exact duel")
            if not all(other["players"][other[k]] == inputs["players"][inputs[k]] for k in ("candidate","incumbent")):
                raise ValueError("cross-check used different strategies")
            expected = dict(inputs["environment"])
            expected["plugin_sha256"] = binary_hash(Path("build/field-stop-referee/plugins/long_night/libgame.so"))
            if other["environment"] != expected or expected == inputs["environment"]:
                raise ValueError("unexpected sensitivity judge")
            a, b = inputs["first_seed"], other["first_seed"]
            if a < b + other["seeds"] and b < a + inputs["seeds"]:
                raise ValueError("overlapping verification maps")
            approvals[size]["walked_stop_check"] = dict(report=(duel_check/"report.json").as_posix(),
                                                        sha256=binary_hash(duel_check/"report.json"))
    for size, lane in [*lanes.items(), *exact.items()]:
        if binary_hash(Path(lane["path"])) != lane["sha256"]:
            raise ValueError("route input digest mismatch")
        entry = BY_NAME.get(lane["name"])
        if entry and lane["sha256"] == entry["sha256"]:
            lane["name"] = strategy_name(lane["name"], int(size))
    output.mkdir(parents=True,exist_ok=True)
    executable = output / ("kuansong_20261124_lanes_" + output.name)
    build(executable, [Path(lanes[s]["path"]) for s in ("2","3","4")],
          {int(s):Path(lane["path"]) for s,lane in exact.items()})
    verify_routes(executable,lanes,exact)
    release_report = dict(previous_sha256=previous_router["sha256"], approvals=approvals,
                          lanes={size:dict(winner=entry) for size,entry in lanes.items()},exact_seats=exact,
                          winner=dict(name=executable.name,path=executable.as_posix(),sha256=binary_hash(executable)))
    write(output/"report.json",release_report)
    return release_report


def verify_routes(router, lanes, exact):
    for size in range(2,9):
        winner=exact.get(str(size),lanes[str(min(size,4))])
        exits=size//2
        observations=[{"event_id":1,"scope":"public","parts":[
            {"text":f"本局游戏人数为 {size} 人，逃生舱数量为 {exits} 个。"}]}]
        for seat in range(size):
            observations.append({"event_id":len(observations)+1,"scope":"public","parts":[
                {"text":f"[{seat}号："},{"mention":str(seat)},{"text":"]"}]})
        observations.extend([
            {"event_id":size+2,"scope":"private","parts":[
                {"text":"【开局】您所在位置的四周墙壁信息，按照 上下左右 顺序分别是：\n空空空空"}]},
            {"event_id":size+3,"scope":"public","parts":[
                {"text":"请 [0号："},{"mention":"0"},{"text":"] 在公屏选择方向移动"}]}])
        view=dict(version=1,game="long_night",seat="0",event_id=size+3,can_act=True,
                  walls="空空空空",step=0,round=1,exits=exits,target_position=size-1,
                  pool_confidence="high",block_pool=["2","4","5","6","8","9","10","12","13","24","45","46","E1","E4","E5","E6"],
                  observations=observations)
        with player(router.resolve()) as routed,player(Path(winner["path"]).resolve()) as direct:
            if decide(routed,view)!=decide(direct,view):
                raise ValueError(f"router differs from the approved {size}-seat binary")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command",required=True)
    check = sub.add_parser("audit")
    check.add_argument("gate",type=Path)
    package = sub.add_parser("build")
    package.add_argument("previous",type=Path)
    package.add_argument("output",type=Path)
    package.add_argument("gates",nargs="+",type=Path)
    package.add_argument("--duel-check",type=Path)
    package.add_argument("--confirmation-first",type=Path)
    args = parser.parse_args()
    if args.command == "audit":
        result = audit(args.gate)
        print({k:v for k,v in result.items() if k!="inputs"})
    else:
        print(release(args.previous,args.output,args.gates,args.duel_check,args.confirmation_first)["winner"])
