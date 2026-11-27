"""Recompute island payoffs from the referee scores and publish a portable journal."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path

from bench.adaptive_round import read, write
from bench.field_release import audit
from bench.zero_sum import zero_sum_scores


def archive(root, output):
    result=read(root/"result.json")
    plan=read(root/"plan.json")
    output.mkdir(parents=True,exist_ok=True)
    index={"plan":plan,"specialist_plan":read(root/"portal-plan.json"),"training":[],
           "holdouts":{},"decision":result}
    last=result["generations"]
    journal=output/"raw-games.jsonl.gz"
    train_count=0
    with gzip.GzipFile(filename=str(journal),mode="wb",mtime=0) as raw:
        def record(**values):
            raw.write((json.dumps(values,sort_keys=True,separators=(",",":"))+"\n").encode())

        def challenge(name):
            folder=root/name
            gate=audit(folder)
            inputs=gate["inputs"]
            record(study=name,manifest=inputs)
            for seed in range(inputs["first_seed"],inputs["first_seed"]+inputs["seeds"]):
                record(study=name,**read(folder/f"{seed}.json"))
            return {**{k:v for k,v in gate.items() if k!="inputs"},"study":name,
                    "candidate":Path(inputs["candidate"]).name,"incumbent":Path(inputs["incumbent"]).name}

        for n in range(1,last+1):
            generation=read(root/f"generation-{n:03}.json")
            specialist={s:read(root/f"{s}-generation-{n:03}.json") for s in ("portal","acoustic")}
            reports=[challenge(f"g{n:03}-{s}") for s in (0,1,2,"portal","acoustic")]
            for i,r in enumerate(reports[:3]):
                winner=(generation["offspring"] if r["mean_gain"]>0 else generation["parents"])[i]
                assert r["mean_gain"]==generation["gains"][i] and winner==generation["winners"][i]
            for family,r in zip(("portal","acoustic"),reports[3:]):
                s=specialist[family]
                assert r["mean_gain"]==s["gain"] and s["winner"]==(s["trial"] if s["gain"]>0 else s["parent"])
            train_count+=sum(r["games"] for r in reports)
            index["training"].append(dict(generation=generation,specialists=specialist,reports=reports))

        finals=root/"finalists"
        manifest=read(finals/"manifest.json")
        expected=set(manifest["players"])
        totals={p:0 for p in expected}
        games=0
        record(study="finalists",manifest=manifest)
        for seed in range(manifest["first_seed"],manifest["first_seed"]+manifest["maps"]):
            seen=set()
            for path in sorted(finals.glob(f"{seed}-*.json")):
                pair=read(path)
                assert len(pair)==2 and pair[0]["order"]==list(reversed(pair[1]["order"]))
                key=frozenset(pair[0]["order"])
                assert len(key)==2 and key<=expected and key not in seen
                seen.add(key)
                for game in pair:
                    points=zero_sum_scores(game["raw"])
                    for i,p in enumerate(game["order"],1):
                        totals[p]+=points[str(i)]
                games+=2
                record(study="finalists",seed=seed,paired_games=pair)
            assert len(seen)==len(expected)*(len(expected)-1)//2
        final_report=read(finals/"report.json")
        assert totals==final_report["totals"] and games==final_report["games"]
        assert result["candidate"]==final_report["ranking"][0]
        index["finalists"]=final_report
        for name in ("official","field"):
            if (root/name/"report.json").is_file():
                index["holdouts"][name]=challenge(name)
        gates=index["holdouts"]
        assert result["confirmed"]==(len(gates)==2 and all(r["pass_gate"] for r in gates.values()))
    index.update(training_games=train_count,finalist_games=games,
                 holdout_games=sum(r["games"] for r in index["holdouts"].values()),
                 journal=journal.name,journal_sha256=hashlib.sha256(journal.read_bytes()).hexdigest())
    write(output/"index.json",index)
    print(index["decision"],index["training_games"],index["finalist_games"],index["holdout_games"])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    archive(args.root,args.output)
