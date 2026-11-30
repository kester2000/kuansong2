"""Add an island for stopping versus wall information to the shared tournament."""
import argparse
import fcntl
from pathlib import Path
import random
import subprocess
import time

from bench.adaptive_round import read, write
from bench.selection import binary_hash
from bench.theme_finals import PAIRS
from bench.theme_league import PLAYERS, PROFILE, THEMES, league, name


SOURCE = PROFILE.with_name("handover_profile.cpp")
LIBRARY = PLAYERS.parent/"libhandover_seat.a"


def build(folder, genome):
    path = folder/("handover-"+"-".join(map(str,genome)))
    if path.exists():
        return path
    threshold, *traits = genome
    flags = [f"-DISLAND_{key.upper()}={v}" for key,v in zip(THEMES, traits)]
    pending = path.with_suffix(".building")
    subprocess.run(["c++", "-DKUANSONG_HANDOVER_207", f"-DISLAND_WALL_INFORMATION={threshold}",
                    *flags, PROFILE, SOURCE, LIBRARY, "-o", pending],check=True)
    pending.replace(path)
    return path


def run(root, jobs, maps):
    stage = root/"handover-island"
    stage.mkdir(parents=True,exist_ok=True)
    lock = (stage/"worker.lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
    configuration=dict(library=binary_hash(LIBRARY),profile=binary_hash(SOURCE),maps=maps)
    if (stage/"plan.json").is_file() and read(stage/"plan.json")!=configuration:
        raise ValueError("handover inputs changed")
    write(stage/"plan.json",configuration)
    parents=[]
    seen=set()
    number=1
    while True:
        folder=stage/f"g{number:03}"
        schedule=folder/"entrants.json"
        if schedule.exists():
            plan=read(schedule)
        else:
            source=read(root/"latest.json")
            native=source["two_per_theme"]
            if not parents:
                members=[(5,0,0,0),(2,0,0,0),(1,0,0,0)]
            else:
                rng=random.Random(292000+number)
                # Try a neighbouring wall-information threshold or inherit the
                # settings of one of the latest frontier, sound and finish elites.
                donors=[tuple(g) for family in native.values() for g in family]
                stems=set(donors+[tuple(g[1:]) for g in parents]+[(0,0,0)])
                pool=sorted((k,*stem) for k in (1,2,3,5) for stem in stems)
                rng.shuffle(pool)
                candidates=[g for g in pool if g not in parents]
                def priority(g):
                    same=any(g[1:]==p[1:] for p in parents)
                    return g in seen, same if number%2==0 else not same
                members=[*parents,min(candidates,key=priority)]
            plan=dict(source_generation=source["generation"],native=native,members=members)
            write(schedule,plan)
        paths={n:PLAYERS/n for pair in PAIRS.values() for n in pair}
        for theme,gs in plan["native"].items():
            for g in gs:
                n=name(theme,g)
                paths[n]=root/"players"/n
        members=[tuple(g) for g in plan["members"]]
        identifiers={g:build(root/"players",g) for g in members}
        paths.update({p.name:p for p in identifiers.values()})
        saved=folder/"report.json"
        if saved.exists():
            report=read(saved)
        else:
            means,weighted=league(folder,paths,204000000+1000*number,maps,jobs)
            winners=sorted(members,key=lambda g:-weighted[identifiers[g].name])[:2]
            report=dict(generation=number, source_generation=plan["source_generation"],
                        source_survivors=plan["native"],two_handover=winners,lane_means=means,
                        weighted_means=weighted,ranking=sorted(weighted,key=lambda n:-weighted[n]))
            write(saved,report)
        write(stage/"latest.json",report)
        parents=list(map(tuple,report["two_handover"]))
        seen.update(members)
        print(number, report["source_generation"], parents, flush=True)
        if (root/"final.json").exists() and read(root/"final.json")["generation"]==report["source_generation"]:
            write(stage/"final.json",report)
            return
        number+=1


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--jobs",type=int,default=4)
    parser.add_argument("--maps",type=int,default=4)
    args=parser.parse_args()
    while not (args.root/"latest.json").exists():
        time.sleep(15)
    run(args.root.resolve(),args.jobs,args.maps)
