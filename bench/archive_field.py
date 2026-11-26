"""Package completed paired-map challenges with the maps' original referee scores."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path

from bench.adaptive_round import read, write
from bench.field_release import audit


def archive(root, destination):
    index_path = destination / "index.json"
    destination.mkdir(parents=True,exist_ok=True)
    index = read(index_path) if index_path.exists() else {}
    for report_path in sorted(root.glob("*/report.json")):
        gate = report_path.parent
        manifest = gate / "manifest.json"
        if not manifest.exists():
            continue
        key = gate.name
        journal = destination / (key + ".jsonl.gz")
        report_sha = hashlib.sha256(report_path.read_bytes()).hexdigest()
        if (key in index and index[key]["report_sha256"] == report_sha and journal.is_file()
            and hashlib.sha256(journal.read_bytes()).hexdigest() == index[key]["journal_sha256"]):
            continue
        report = audit(gate)
        inputs = report["inputs"]
        candidate = Path(inputs["candidate"]).name
        incumbent = Path(inputs["incumbent"]).name
        head = Counter()
        records = [dict(manifest=inputs, report={k:v for k,v in report.items() if k!="inputs"})]
        for seed in range(inputs["first_seed"],inputs["first_seed"]+inputs["seeds"]):
            row = read(gate / f"{seed}.json")
            records.append(row)
            if row["direct"]:
                for match in row["games"]:
                    scores = {name:match["raw"][str(i)] for i,name in enumerate(match["order"],1)}
                    delta = scores[candidate]-scores[incumbent]
                    head["ahead" if delta>0 else "behind" if delta<0 else "tied"] += 1
        raw = "".join(json.dumps(r,sort_keys=True,separators=(",",":"))+"\n" for r in records).encode()
        blob = gzip.compress(raw,mtime=0)
        journal.write_bytes(blob)
        index[key] = dict(candidate=candidate, incumbent=incumbent, size=inputs["size"],
                          head_finish_order=dict(head), report=records[0]["report"], report_sha256=report_sha,
                          journal=journal.name,journal_sha256=hashlib.sha256(blob).hexdigest())
        write(index_path,index)
    print(f"{len(index)} completed challenges archived")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("destination",type=Path)
    args = parser.parse_args()
    archive(args.root,args.destination)
