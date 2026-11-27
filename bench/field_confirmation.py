"""Audit an independent replication and pool only maps with the same frozen experiment."""
import argparse
from pathlib import Path

from bench.adaptive_round import read, write
from bench.field_challenge import summarize
from bench.field_release import audit
from bench.selection import binary_hash


def confirm(first, second):
    rows = []
    seeds = set()
    frozen = None
    probes = []
    for directory in (first, second):
        probe = audit(directory)
        inputs = probe["inputs"]
        settings = {k:v for k,v in inputs.items() if k not in ("first_seed","seeds")}
        if frozen is not None and frozen != settings:
            raise ValueError("replication changed competitors, referee or seat design")
        frozen = settings
        for seed in range(inputs["first_seed"], inputs["first_seed"]+inputs["seeds"]):
            if seed in seeds:
                raise ValueError("replication maps overlap")
            seeds.add(seed)
            rows.append(read(directory/f"{seed}.json"))
        probes.append(dict(report=(directory/"report.json").as_posix(), sha256=binary_hash(directory/"report.json"),
                           pass_gate=probe["pass_gate"], lower_995=probe["lower_995"], mean_gain=probe["mean_gain"]))
    combined = summarize({**frozen, "first_seed":rows[0]["seed"], "seeds":len(rows)}, rows)
    del combined["inputs"]
    return dict(probes=probes, pooled=combined, confirmed=probes[1]["pass_gate"] and combined["pass_gate"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("first","second","output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    result = confirm(args.first, args.second)
    write(args.output, result)
    print(result, flush=True)
