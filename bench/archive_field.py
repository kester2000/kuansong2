"""Package completed paired-map challenges with the maps' original referee scores."""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import statistics

from bench.adaptive_round import read, write
from bench.field_release import audit


def archive(root, destination):
    index_path = destination / "index.json"
    destination.mkdir(parents=True,exist_ok=True)
    index = read(index_path) if index_path.exists() else {}
    for report_path in sorted(root.glob("*/report.json")):
        gate = report_path.parent
        if not (gate / "manifest.json").exists():
            continue
        key = gate.name
        original = None
        if (gate/"paired-order/report.json").is_file():
            original = gate
            gate = gate/"paired-order"
            report_path = gate/"report.json"
        journal = destination / (key + ".jsonl.gz")
        report_sha = hashlib.sha256(report_path.read_bytes()).hexdigest()
        if (key in index and "matched_opponents" in index[key] and (index[key]["size"]==2 or "seat_order" in index[key])
            and index[key]["report_sha256"] == report_sha and journal.is_file()
            and hashlib.sha256(journal.read_bytes()).hexdigest() == index[key]["journal_sha256"]):
            continue
        report = audit(gate)
        inputs = report["inputs"]
        original_summary = {}
        if original:
            old = audit(original)
            if {k:v for k,v in inputs.items() if k!="seat_order"} != old["inputs"]:
                raise ValueError("the two orientations used different frozen inputs")
            original_summary = dict(original_orientation={k:v for k,v in old.items() if k!="inputs"})
        if inputs["size"]>2:
            original_summary["seat_order"] = inputs.get("seat_order","cyclic")
        candidate = Path(inputs["candidate"]).name
        incumbent = Path(inputs["incumbent"]).name
        head = Counter()
        by_opponents = defaultdict(list)
        records = [dict(manifest=inputs, report={k:v for k,v in report.items() if k!="inputs"})]
        for seed in range(inputs["first_seed"],inputs["first_seed"]+inputs["seeds"]):
            row = read(gate / f"{seed}.json")
            if original:
                old_row = read(original/f"{seed}.json")
                preserved = row["games"][::2] if row["direct"] else row["games"]
                if preserved != old_row["games"]:
                    raise ValueError(f"original scores changed while extending seed {seed}")
            records.append(row)
            if row["direct"]:
                for match in row["games"]:
                    scores = {name:match["raw"][str(i)] for i,name in enumerate(match["order"],1)}
                    delta = scores[candidate]-scores[incumbent]
                    head["ahead" if delta>0 else "behind" if delta<0 else "tied"] += 1
            else:
                # At rotation zero the challenger sits first. Keep the cyclic
                # order of the remaining seats because it determines who hunts whom.
                opponents = tuple(row["games"][0]["order"][1:])
                by_opponents[opponents].append(row["gain"])
        matched = []
        for opponents, gains in sorted(by_opponents.items()):
            remaining = [v for others, values in by_opponents.items() if others != opponents for v in values]
            matched.append(dict(opponents=opponents, maps=len(gains), mean_gain=statistics.mean(gains),
                                improved_maps=sum(g>0 for g in gains), worse_maps=sum(g<0 for g in gains),
                                other_lineups_mean=statistics.mean(remaining) if remaining else None))
        raw = "".join(json.dumps(r,sort_keys=True,separators=(",",":"))+"\n" for r in records).encode()
        blob = gzip.compress(raw,mtime=0)
        journal.write_bytes(blob)
        index[key] = dict(candidate=candidate, incumbent=incumbent, size=inputs["size"],
                          head_finish_order=dict(head), matched_opponents=matched, report=records[0]["report"], report_sha256=report_sha,
                          journal=journal.name,journal_sha256=hashlib.sha256(blob).hexdigest(),**original_summary)
        write(index_path,index)
    print(f"{len(index)} completed challenges archived")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("destination",type=Path)
    args = parser.parse_args()
    archive(args.root,args.destination)
