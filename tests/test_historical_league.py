import itertools
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

if sys.platform.startswith("linux"):
    from bench.historical_league import aggregate, seat_batches


@unittest.skipUnless(sys.platform.startswith("linux"), "local referee runs on Linux")
class HistoricalLeagueTests(unittest.TestCase):
    def test_each_order_including_reverse_exactly_once(self):
        for n in (2,3,4):
            count = 6
            orders = [tuple((shift+i)%count for i in (0,*base))
                      for base in seat_batches(count,n) for shift in range(count)]
            self.assertCountEqual(orders,itertools.permutations(range(count),n))

    def test_final_waits_for_all_shards_and_weights_games(self):
        names = ["a","b","c","d"]
        manifest = dict(players=[dict(name=p) for p in names],seeds=list(range(50)))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dirs = [root/"first",root/"second"]
            for index,seed_count in enumerate([13,37]):
                games = {n: math.perm(4,n)*seed_count for n in (2,3,4)}
                rows = [dict(name=p,by_size={n:100*index for n in games},
                             appearances={n:g*n//4 for n,g in games.items()}) for p in names]
                dirs[index].mkdir()
                (dirs[index]/"progress.json").write_text(json.dumps(dict(games=games,rows=rows,pending=0)))
                complete = aggregate(manifest,root,dirs)
                self.assertEqual(complete,index==1)
                self.assertEqual((root/"final.json").exists(),index==1)
            final = json.loads((root/"final.json").read_text())
            self.assertEqual(final["rows"][0]["by_size"],{"2":74.0,"3":74.0,"4":74.0})
