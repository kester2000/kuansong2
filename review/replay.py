import argparse
from pathlib import Path
from review.report import read_rows
from runtime.process.player import player, decide


def verify(trace, executable):
    count = 0
    actual = None
    with player(executable.resolve()) as proc:
        for row in read_rows(trace):
            if row["phase"] == "start":
                if actual is not None:
                    raise ValueError("missing decision completion")
                actual = decide(proc,row["view"])
            elif row["phase"] == "finish":
                if actual != row["response"]:
                    raise ValueError(f"decision diverged at {row['response']['event_id']}")
                count += 1
                actual = None
            else:
                raise ValueError("incomplete or faulted decision")
        if actual is not None:
            raise ValueError("unfinished decision")
    return count


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("trace",type=Path)
    p.add_argument("player",type=Path)
    a = p.parse_args()
    print(verify(a.trace,a.player),"decisions reproduced")
