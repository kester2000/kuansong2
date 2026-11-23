"""Replay synthetic referee messages through one persistent player per seat."""
import argparse
import json
from contextlib import ExitStack
from pathlib import Path

from runtime.process.player import decide, player
from state.table import Table


def replay(fixture, executable, output):
    sample = json.loads(fixture.read_text(encoding="utf-8"))
    table = Table(sample["seats"])
    with ExitStack() as stack:
        players = {s: stack.enter_context(player(executable)) for s in table.seats}
        with output.open("x", encoding="utf-8") as log:
            for event in sample["events"]:
                table.ingest(event)
                view = table.decision()
                if view is not None:
                    seat = view['seat']
                    identity = {"seat": seat, "event_id": event["id"]}
                    print(json.dumps({**identity, "phase": "start", "view": view},
                                     ensure_ascii=False), file=log, flush=True)
                    response = decide(players[seat], view)
                    print(json.dumps({**identity, "phase": "finish", "response": response},
                                     ensure_ascii=False), file=log, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("fixture", "executable", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    replay(args.fixture, args.executable.resolve(), args.output)
