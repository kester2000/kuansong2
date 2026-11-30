"""Challenge each island's two survivors alongside the three incumbent/tuned pairs."""
import argparse
import fcntl
from pathlib import Path
import time

from bench.adaptive_round import read, write
from bench.theme_league import BASE, LIVE, PLAYERS, THEMES, league, name


PAIRS = {
    2: (LIVE, BASE),
    3: ("kuansong_2026_11_25_v60", "kuansong_v60.1"),
    4: ("kuansong_2026_11_24_v44", "kuansong_v44.1"),
}


def main(root, jobs, maps):
    stage = root/"mixed-finals"
    stage.mkdir(parents=True, exist_ok=True)
    lock = (stage/"worker.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    number = 0
    while True:
        if not (root/"latest.json").is_file():
            time.sleep(20)
            continue
        entry = read(root/"latest.json")
        if entry["generation"] == number:
            if (root/"final.json").is_file():
                write(stage/"final.json", report)
                return
            time.sleep(20)
            continue
        number = entry["generation"]
        folder = stage/f"g{number:03}"
        if (folder/"report.json").is_file():
            report = read(folder/"report.json")
            continue
        elite = {t:[name(t,g) for g in entry["two_per_theme"][t]] for t in THEMES}
        paths = {n:PLAYERS/n for pair in PAIRS.values() for n in pair}
        paths.update({n:root/"players"/n for family in elite.values() for n in family})
        means, weighted = league(folder,paths,196000000+number*1000,maps,jobs)
        report = dict(generation=number, source_survivors=elite, original_tuned_pairs=PAIRS,
                      lane_means=means,weighted_means=weighted,
                      ranking=sorted(weighted,key=lambda n:-weighted[n]))
        write(folder/"report.json",report)
        write(stage/"latest.json",report)
        print(number,report["ranking"][:3],flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--maps", type=int, default=4)
    args=parser.parse_args()
    main(args.root.resolve(),args.jobs,args.maps)
