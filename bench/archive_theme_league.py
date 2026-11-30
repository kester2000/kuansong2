"""Recompute the overnight standings from individual referee scores and save a compact journal."""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import io
import json
from pathlib import Path
import statistics
import tarfile

from bench.adaptive_round import read, write
from bench.all_islands import FIELD_PAIRS, TERMINAL_PAIRS
from bench.field_release import audit
from bench.theme_finals import PAIRS
from bench.theme_league import PLAYERS, WEIGHTS, name, schedule
from bench.zero_sum import zero_sum_scores


def verify_league(folder, report, save):
    manifest=read(folder/"manifest.json")
    names=manifest["order"]
    scores=defaultdict(list)
    games=Counter()
    save(dict(manifest=manifest))
    for seed,order in schedule(names,manifest["first_seed"],manifest["maps"]):
        path=folder/str(seed)/("_".join(str(names.index(n)) for n in order)+".json")
        row=read(path)
        raw=row["raw"]
        if (row["seed"]!=seed or row["order"]!=list(order)
            or set(raw)!={str(i) for i in range(1,len(order)+1)}):
            raise ValueError(f"incorrect game record {path}")
        points=zero_sum_scores(raw)
        for i,n in enumerate(order,1):
            scores[n,len(order)].append(points[str(i)])
        games[len(order)]+=1
        save(row)
    means={n:{str(s):statistics.mean(scores[n,s]) for s in WEIGHTS} for n in names}
    weighted={n:sum(w*means[n][str(s)] for s,w in WEIGHTS.items()) for n in names}
    if means!=report["lane_means"] or weighted!=report["weighted_means"]:
        raise ValueError(f"published scores disagree at {folder}")
    ranking=sorted(names,key=lambda n:-weighted[n])
    if ranking!=report["ranking"]:
        raise ValueError(f"ranking disagrees at {folder}")
    if "entrants" in report:
        for t,gs in report["entrants"].items():
            best=sorted(gs,key=lambda g:-weighted[name(t,g)])[:2]
            if best!=report["two_per_theme"][t]:
                raise ValueError(f"incorrect survivor selection at {folder}")
    if "two_handover" in report:
        members=read(folder/"entrants.json")["members"]
        best=sorted(members,key=lambda g:-weighted["handover-"+"-".join(map(str,g))])[:2]
        if best!=report["two_handover"]:
            raise ValueError(f"incorrect handover selection at {folder}")
    if "families" in report:
        anchors=[n for pair in PAIRS.values() for n in pair]
        if names!=anchors+[n for group in report["families"].values() for n in group]:
            raise ValueError(f"incomplete roster at {folder}")
        for theme,group in report["families"].items():
            if sorted(group,key=lambda n:-weighted[n])[:2]!=report["survivors"][theme]:
                raise ValueError(f"incorrect joint selection at {folder}")
    return games


def verify_eight(folder, selection, save):
    manifest=read(folder/"manifest.json")
    anchors=[n for pair in PAIRS.values() for n in pair]
    groups=selection["survivors"]
    lineups={"finalists":[n for group in groups.values() for n in group],
            **{theme:anchors+group for theme,group in groups.items()}}
    if manifest["lineups"]!=lineups:
        raise ValueError(f"incomplete eight-seat field at {folder}")
    save(dict(manifest=manifest))
    report=read(folder/"report.json")
    count=0
    for group,lineup in lineups.items():
        scores=defaultdict(list)
        for board in range(manifest["seed"],manifest["seed"]+manifest["maps"]):
            for seat in range(8):
                row=read(folder/group/f"{board}-{seat}.json")
                if (row["seed"]!=board or row["order"]!=lineup[seat:]+lineup[:seat]
                        or set(row["raw"])!={str(i+1) for i in range(8)}):
                    raise ValueError(f"invalid eight-seat rotation at {folder}/{group}/{board}-{seat}")
                points=zero_sum_scores(row["raw"])
                for i,n in enumerate(row["order"],1):
                    scores[n].append(points[str(i)])
                save(dict(table=group,**row))
                count+=1
        if {n:statistics.mean(values) for n,values in scores.items()}!=report[group]:
            raise ValueError(f"eight-seat standings disagree at {folder}/{group}")
    return count


def selection_stability(folder, selection):
    plan=read(folder/"manifest.json")
    scores=defaultdict(lambda:defaultdict(list))
    for seed,order in schedule(plan["order"],plan["first_seed"],plan["maps"]):
        filename="_".join(str(plan["order"].index(n)) for n in order)+".json"
        points=zero_sum_scores(read(folder/str(seed)/filename)["raw"])
        for i,n in enumerate(order,1):
            scores[seed][n,len(order)].append(points[str(i)])
    boards={seed:{n:sum(w*statistics.mean(data[n,size]) for size,w in WEIGHTS.items())
                  for n in plan["order"]} for seed,data in scores.items()}
    stability={}
    for theme,group in selection["families"].items():
        survived=Counter()
        for omitted in boards:
            left={n:statistics.mean(values[n] for seed,values in boards.items() if seed!=omitted)
                  for n in group}
            survived.update(sorted(group,key=lambda n:-left[n])[:2])
        ranked=sorted(group,key=lambda n:-selection["weighted_means"][n])
        stability[theme]=dict(boards=len(boards),top_two_when_one_board_omitted={n:survived[n] for n in group},
                              second_over_third=selection["weighted_means"][ranked[1]]-
                                                selection["weighted_means"][ranked[2]])
    return stability


def package_players(root, output, folder, terminal, stability):
    hashes=read(folder/"manifest.json")["hashes"]
    names=list(hashes)
    pairs_by_theme={t:list(pairs) for t,pairs in FIELD_PAIRS.items()}
    for t,pairs in TERMINAL_PAIRS.items():
        pairs_by_theme.setdefault(t,[]).extend(pairs)
    fixed={n for pair in PAIRS.values() for n in pair}
    for theme,pairs in pairs_by_theme.items():
        if any(n not in fixed and n not in terminal["families"][theme] for pair in pairs for n in pair):
            raise ValueError(f"missing parent or tuned strategy in {theme}")
    contents={"original_tuned_pairs":PAIRS,"field_pairs":pairs_by_theme,"survivors":terminal["survivors"],
              "sha256":{n:hashes[n] for n in names},"stability":stability,
              "eight_seats":read(folder/"eight-seats/report.json")}
    path=output/"players.tar.gz"
    temporary=path.with_suffix(".tmp")
    repository=Path(__file__).resolve().parent.parent
    support={f"sources/current/{p.relative_to(repository).as_posix()}":p.read_bytes()
             for directory in ("players","third_party") for p in (repository/directory).rglob("*") if p.is_file()}
    contract="contracts/gen/protocol.hpp"
    support["sources/current/"+contract]=(repository/contract).read_bytes()
    support["sources/rebuild.py"]=(repository/"tools/rebuild_island_player.py").read_bytes()
    support["sources/original-sources.zip"]=(output/"original-sources.zip").read_bytes()
    if hashlib.sha256(support["sources/original-sources.zip"]).hexdigest()!=read(output/"original-sources.json")["package_sha256"]:
        raise ValueError("historical source archive changed")
    contents["sources_sha256"]={name:hashlib.sha256(data).hexdigest() for name,data in support.items()}
    with gzip.GzipFile(str(temporary),mode="wb",mtime=0) as compressed:
        with tarfile.open(fileobj=compressed,mode="w|") as package:
            for n in names:
                binary=root/"players"/n
                if not binary.is_file():
                    binary=PLAYERS/n
                data=binary.read_bytes()
                if hashlib.sha256(data).hexdigest()!=hashes[n]:
                    raise ValueError(f"selected binary changed: {binary}")
                item=tarfile.TarInfo("players/"+n)
                item.size=len(data)
                item.mode=0o755
                package.addfile(item,io.BytesIO(data))
            data=(json.dumps(contents,indent=2)+"\n").encode()
            item=tarfile.TarInfo("selection.json")
            item.size=len(data)
            package.addfile(item,io.BytesIO(data))
            for name,data in support.items():
                item=tarfile.TarInfo(name)
                item.size=len(data)
                package.addfile(item,io.BytesIO(data))
    # Reopen the delivered package and verify every archived executable.
    with tarfile.open(temporary,"r:gz") as package:
        if json.load(package.extractfile("selection.json"))["sha256"]!=contents["sha256"]:
            raise ValueError("archived roster disagrees")
        for n in names:
            if hashlib.sha256(package.extractfile("players/"+n).read()).hexdigest()!=hashes[n]:
                raise ValueError(f"archived bytes differ for {n}")
        for name,digest in contents["sources_sha256"].items():
            if hashlib.sha256(package.extractfile(name).read()).hexdigest()!=digest:
                raise ValueError(f"archived source differs for {name}")
    temporary.replace(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def summarize(root, output):
    output.mkdir(parents=True,exist_ok=True)
    totals=Counter()
    summary={}
    gates={}
    late_stop=read(root/"late-stop-check/report.json")
    probes=late_stop["rows"]
    probe_inputs=late_stop["inputs"]
    first=probe_inputs["first_seed"]
    probe_keys={(row["seed"],row["seat"],row["version"]) for row in probes}
    expected={(n,s,v) for n in range(first,first+probe_inputs["maps"]) for s in (1,2) for v in probe_inputs["versions"]}
    if probe_keys!=expected or len(probes)!=len(expected) or late_stop["games"]!=len(expected):
        raise ValueError("incomplete held-out replay against the late-stopping opponent")
    archive=output/"games.jsonl.gz"
    with gzip.GzipFile(str(archive.with_suffix(".tmp")),mode="wb",mtime=0) as journal:
        journal.write((json.dumps(["late-stop-check",dict(manifest=probe_inputs)])+"\n").encode())
        for row in probes:
            saved=root/"late-stop-check"/str(row["seed"])/f"{row['seat']}-{row['version']}.json"
            if read(saved)!=row or row["zero_sum"]!=zero_sum_scores(row["scores"])[str(row["seat"])]:
                raise ValueError(f"incorrect controlled replay: {saved}")
            journal.write((json.dumps(["late-stop-check",row],separators=(",",":"))+"\n").encode())
        for area in (".","mixed-finals","handover-island","all-islands"):
            rounds=[]
            folder=root/area
            for p in sorted(folder.glob("g*/report.json")):
                report=read(p)
                def save(row):
                    journal.write((json.dumps([area,p.parent.name,row],separators=(",",":"))+"\n").encode())
                count=verify_league(p.parent,report,save)
                if area=="all-islands":
                    count[8]=verify_eight(p.parent/"eight-seats",report,save)
                totals.update(count)
                rounds.append(dict(generation=report["generation"],games=count,winner=report["ranking"][0]))
            summary[area]=rounds
        for folder in [root.parent/"nov29-adaptation-v72",*sorted((root/"confirmation").glob("*/size-*"))]:
            if not (folder/"report.json").exists():
                raise ValueError(f"unfinished confirmation at {folder}")
            checked=audit(folder)
            inputs=checked["inputs"]
            label=str(folder.relative_to(root.parent))
            gates[label]={k:v for k,v in checked.items() if k!="inputs"}
            gates[label].update(candidate=Path(inputs["candidate"]).name,incumbent=Path(inputs["incumbent"]).name)
            for row in [dict(manifest=inputs),*(read(folder/f"{seed}.json") for seed in
                         range(inputs["first_seed"],inputs["first_seed"]+inputs["seeds"]))]:
                journal.write((json.dumps(["confirmation",label,row],separators=(",",":"))+"\n").encode())
    archive.with_suffix(".tmp").replace(archive)
    terminal=read(root/"all-islands/final.json")
    survivors=terminal["survivors"]
    folder=root/"all-islands"/f"g{terminal['generation']:03}"
    stability=selection_stability(folder,terminal)
    package_hash=package_players(root,output,folder,terminal,stability)
    write(output/"index.json",dict(league_games_by_size=totals,rounds=summary,gates=gates,
          late_stop_check={k:v for k,v in late_stop.items() if k!="rows"},
          survivors=survivors,stability=stability,binary_package_sha256=package_hash,
          sha256=hashlib.sha256(archive.read_bytes()).hexdigest()))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    summarize(args.root.resolve(),args.output.resolve())
