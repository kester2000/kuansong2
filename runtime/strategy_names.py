"""Names assigned to the retained 2026-11-29 programs, keyed by their archived identities."""
import json
from pathlib import Path


ACTIVE = json.loads(Path(__file__).with_name("active_strategies.json").read_text(encoding="utf-8"))
BY_NAME = {}
for legacy, entry in ACTIVE.items():
    aliases = [legacy, *entry["names"]]
    if legacy.startswith("kuansong_"):
        aliases.append(legacy.rsplit("_", 1)[-1])
    for alias in aliases:
        if alias in BY_NAME:
            raise ValueError(f"duplicate strategy name: {alias}")
        BY_NAME[alias] = entry


def strategy_name(label, size=None):
    entry = BY_NAME.get(label)
    if entry is None:
        return label
    if size is not None:
        lane = str(size) if size < 4 else "4+"
        for name in entry["names"]:
            if name.startswith(lane + "-"):
                return name
    return label if label in entry["names"] else entry["names"][0]


def executable_name(path):
    name = Path(path).name
    return name[:-4] if name.lower().endswith(".exe") else name
