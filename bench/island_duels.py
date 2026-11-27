"""Evolve three duel populations on separate maps, then freeze one independent challenger."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from itertools import combinations, product
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time

from bench.adaptive_round import read, write
from bench.selection import binary_hash
from bench.zero_sum import zero_sum_scores
from relay.session import run


PLAYERS = Path("build/linux-players/long_night")
LIVE = PLAYERS / "kuansong_2026_11_27_v72"
FIELD = Path("build/field-stop-referee/kuansong_cli")
OFFICIAL = Path("build/linux/kuansong_cli")
RIVALS = [
    ["kuansong_field_earlier_sparring", "kuansong_2026_11_25_v53"],
    ["kuansong_2026_11_27_v74", "greedy_walk"],
    ["kuansong_2026_11_27_v76", "kuansong_11_23"],
]
GENOMES = list(product(range(3), repeat=3))


def executable(genome):
    return PLAYERS / f"kuansong_2026_11_28_v{85 + GENOMES.index(tuple(genome))}"


def compare(folder, trial, base, rivals, seed, maps, jobs, referee):
    if not (folder / "report.json").exists():
        subprocess.run([sys.executable, "-m", "bench.field_challenge", trial, base, folder,
                        "--rivals", *rivals, "--referee", referee, "--size", "2", "--seed", str(seed),
                        "--count", str(maps), "--jobs", str(jobs)], check=True)
    report = read(folder / "report.json")
    inputs = report["inputs"]
    if (inputs["first_seed"], inputs["seeds"], inputs["candidate"], inputs["incumbent"],
        inputs["rivals"]) != (seed, maps, str(trial.resolve()), str(base.resolve()), [str(r.resolve()) for r in rivals]):
        raise ValueError("saved challenge does not match the scheduled comparison")
    return report


def generation(root, number, parents, visited):
    rng = random.Random(280000 + number)
    offspring = []
    for island, parent in enumerate(parents):
        pool = [g for g in GENOMES if g[island] and g not in parents and g not in offspring]
        donor = parents[(island + 1) % 3]
        rng.shuffle(pool)
        # Keep one native trait and periodically inherit a neighbouring island's trait.
        def priority(g):
            migrant = number % 3 == 0 and g[(island+1)%3] != donor[(island+1)%3]
            distance = sum(a != b for a,b in zip(g,parent))
            return (g in visited[island], migrant, abs(distance-1))
        offspring.append(min(pool, key=priority))
    def duel(island):
        parent, child = parents[island], offspring[island]
        rivals = [PLAYERS / n for n in RIVALS[island]] + [LIVE]
        if number % 3 == 0:
            migrant = executable(parents[(island+1)%3])
            if migrant not in (executable(parent), executable(child)):
                rivals.append(migrant)
        return compare(root/f"g{number:03}-{island}", executable(child), executable(parent), rivals,
                       128000000+number*10000+island*1000, 64, 3, FIELD if number%2 else OFFICIAL)
    with ThreadPoolExecutor(3) as pool:
        reports = list(pool.map(duel, range(3)))
    winners = [child if r["mean_gain"]>0 else parent for parent,child,r in zip(parents,offspring,reports)]
    record = dict(generation=number, parents=parents, offspring=offspring, winners=winners,
                  gains=[r["mean_gain"] for r in reports], maps_per_island=64)
    write(root/f"generation-{number:03}.json", record)
    return winners, offspring


def tournament(root, candidates, jobs):
    folder = root/"finalists"
    folder.mkdir(exist_ok=True)
    referee = OFFICIAL
    lineups = list(combinations(candidates, 2))
    manifest = dict(players={p.name:binary_hash(p) for p in candidates}, maps=96, first_seed=131800000,
                    referee=binary_hash(referee))
    if (folder/"manifest.json").exists() and read(folder/"manifest.json")!=manifest:
        raise ValueError("finalist lineup changed")
    write(folder/"manifest.json",manifest)
    def pair(task):
        seed,(left,right) = task
        record = folder/f"{seed}-{left.name}-{right.name}.json"
        if record.exists():
            return read(record)
        results = []
        for seats in ((left,right),(right,left)):
            with tempfile.TemporaryDirectory() as tmp:
                game=run(referee.resolve(),[p.resolve() for p in seats],seed,Path(tmp)/"game",360,
                         Path("bench/public_sheet_renderer.py").resolve(),record_trace=False)
            if game["status"]!="settled" or game["faults"] or any(
                game["strategies"][str(i)]["sha256"]!=manifest["players"][p.name] for i,p in enumerate(seats,1)):
                raise RuntimeError(f"invalid finalist game on {seed}")
            results.append(dict(order=[p.name for p in seats],raw=game["scores"]))
        write(record,results)
        return results
    totals = {p.name:0 for p in candidates}
    tasks = [(seed,match) for seed in range(131800000,131800096) for match in lineups]
    with ThreadPoolExecutor(jobs) as pool:
        for matches in pool.map(pair,tasks):
            for game in matches:
                points=zero_sum_scores(game["raw"])
                for i,p in enumerate(game["order"],1):
                    totals[p]+=points[str(i)]
    ranked=sorted(candidates,key=lambda p:(-totals[p.name], p!=LIVE, p.name))
    write(folder/"report.json",dict(totals=totals,games=len(tasks)*2,ranking=[p.name for p in ranked]))
    return ranked


def specialist_generation(root, family, number, parent, migrant, seen):
    acoustic=family=="acoustic"
    output=root/f"{family}-generation-{number:03}.json"
    if output.exists():
        data=read(output)
        return data["winner"],data["trial"]
    alleles=(8,9,11,24,25,27) if acoustic else (1,2,3,5,6,7)
    if acoustic and number>=4:
        alleles+=(32,33,35,39)
    modes=[m for m in alleles if m!=parent]
    rng=random.Random(281000+number)
    rng.shuffle(modes)
    trial=min(modes,key=lambda m:(seen.count(m), (parent^m).bit_count()))
    if acoustic and number==4:
        trial=32
    def binary(mode):
        return PLAYERS/f"kuansong_2026_11_28_v{111+mode}"
    rivals=[LIVE,PLAYERS/"kuansong_field_earlier_sparring",PLAYERS/"kuansong_2026_11_27_v74"]
    if number%3==0:
        rivals.append(executable(migrant))
    seed_base=135000000 if acoustic else 134000000
    r=compare(root/f"g{number:03}-{family}",binary(trial),binary(parent),rivals,
              seed_base+number*1000,64,2,FIELD if number%2 else OFFICIAL)
    winner=trial if r["mean_gain"]>0 else parent
    write(output,dict(parent=parent,trial=trial,winner=winner,gain=r["mean_gain"]))
    return winner,trial


def main(root, until):
    root.mkdir(parents=True,exist_ok=True)
    lock=root/"plan.json"
    plan=dict(until=until, maps_per_generation=64, maps_per_finalist_pair=96, official_maps=384, field_maps=480,
              holdout_rivals=["kuansong_11_23","kuansong_field_earlier_sparring","kuansong_2026_11_25_v54","greedy_walk"],
              initial=[[1,0,0],[0,1,0],[0,0,1]])
    if lock.exists() and read(lock)!=plan:
        raise ValueError("experiment plan changed")
    write(lock,plan)
    parents=list(map(tuple,plan["initial"]))
    visited=[{p} for p in parents]
    specialist={"portal":1,"acoustic":8}
    specialist_seen={name:[mode] for name,mode in specialist.items()}
    write(root/"portal-plan.json",dict(modes=[1,2,3,5,6,7],first_seed=134001000,until=until,
         acoustic_modes=[8,9,11,24,25,27],acoustic_first_seed=135001000,
         acoustic_extension=dict(first_generation=4,first_trial=32,modes=[32,33,35,39]),
         maps_per_generation=64,finalist_slots_per_family=1,admission="same round robin against every other finalist and live"))
    number=1
    while True:
        record=root/f"generation-{number:03}.json"
        if (time.time()>=until and number>1 and not record.exists()
            and not any(root.glob(f"g{number:03}-*"))):
            break
        with ThreadPoolExecutor(2) as pool:
            extras={name:pool.submit(specialist_generation,root,name,number,mode,parents[number%3],specialist_seen[name])
                    for name,mode in specialist.items()}
            if record.exists():
                saved=read(record)
                parents=list(map(tuple,saved["winners"]))
                children=list(map(tuple,saved["offspring"]))
            else:
                parents,children=generation(root,number,parents,visited)
            for name,extra in extras.items():
                specialist[name],tested=extra.result()
                specialist_seen[name].append(tested)
        for group,child in zip(visited,children):
            group.add(child)
        number+=1
    finalists=[LIVE,*map(executable,parents)]
    finalists.extend(PLAYERS/f"kuansong_2026_11_28_v{111+mode}" for mode in specialist.values())
    ranked=tournament(root,list(dict.fromkeys(finalists)),9)
    candidate=ranked[0]
    confirmed=False
    if candidate!=LIVE:
        rivals=[PLAYERS/name for name in plan["holdout_rivals"]]
        with ThreadPoolExecutor(2) as pool:
            futures=[pool.submit(compare,root/name,candidate,LIVE,rivals,seed,count,5,referee)
                     for name,seed,count,referee in (("official",132100000,384,OFFICIAL),("field",132200000,480,FIELD))]
            results=[f.result() for f in futures]
        confirmed=all(r["pass_gate"] for r in results)
    write(root/"result.json",dict(generations=number-1,candidate=candidate.name,confirmed=confirmed))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--until",required=True,help="ISO 8601 deadline with explicit timezone")
    args=parser.parse_args()
    deadline=datetime.fromisoformat(args.until)
    if deadline.tzinfo is None:
        parser.error("--until requires a timezone")
    main(args.output,int(deadline.timestamp()))
