import argparse
import json
import sqlite3
from pathlib import Path


def export(database, output):
    with sqlite3.connect(database.resolve().as_uri()+"?mode=ro",uri=True) as db:
        summary = {"events":db.execute("SELECT COUNT(*) FROM events").fetchone()[0],
                   "decisions":db.execute("SELECT COUNT(*) FROM actions").fetchone()[0],
                   "acknowledged":db.execute("SELECT COUNT(receipt) FROM actions").fetchone()[0]}
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(summary,indent=2),encoding="utf-8")
    return summary


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("database",type=Path)
    p.add_argument("output",type=Path)
    args=p.parse_args()
    export(args.database,args.output)
