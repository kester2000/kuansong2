"""Check compiled rival transition weights against the exact fitted probabilities."""
import argparse
import json
from math import isclose
from pathlib import Path
import subprocess
import tempfile

from review.turn_policy import relative


def verify(path, longitudinal):
    report=json.loads(path.read_text(encoding="utf-8"))
    probabilities=report["pooled_probabilities" if longitudinal else "probabilities"]
    source='''
#include <iomanip>
#include <iostream>
#include "field-turn-prior.hpp"
int main() {
    std::cout << std::setprecision(17);
    for (int step = 0; step < 3; ++step) {
        for (int last = 0; last < (step ? 4 : 1); ++last) {
            auto weights = field_turns::direction_weights(step ? last : 4, step);
            double sum = 0;
            for (double value : weights) sum += value;
            for (double value : weights) std::cout << value / sum << ' ';
            std::cout << '\\n';
        }
    }
}
'''
    with tempfile.TemporaryDirectory() as folder:
        executable=Path(folder)/"verify"
        flags=["-DKUANSONG_LONGITUDINAL_PRIOR"] if longitudinal else []
        subprocess.run(["c++","-std=c++20",*flags,"-Iplayers/long_night","-x","c++","-","-o",executable],
                       input=source,text=True,check=True)
        weights=iter(subprocess.check_output([executable],text=True).splitlines())
        checked=0
        for step,stage in enumerate(("opening","after_one","later")):
            for last in ("上下左右" if step else [None]):
                fields=list(map(float,next(weights).split()))
                if len(fields)!=5:raise ValueError("invalid action weights")
                for action,value in zip("上下左右停",fields):
                    if not isclose(value,probabilities[stage][relative(last,action)],abs_tol=1e-14,rel_tol=0):
                        raise ValueError(f"compiled odds differ at {stage}/{last}/{action}")
                    checked+=1
        if next(weights,None) is not None:raise ValueError("unexpected additional rows")
    print(f"{checked} compiled transition probabilities agree with {path.name}")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("report",type=Path)
    p.add_argument("--longitudinal",action="store_true")
    args=p.parse_args()
    verify(args.report,args.longitudinal)
