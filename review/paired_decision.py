"""Reproduce score changes against the same opponent and locate the first diverging action."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile

from bench.zero_sum import zero_sum_scores
from relay.session import run


COUNTDOWN = re.compile(r"剩余时间 \d+ 秒")


def trace(folder, host):
    frames = [json.loads(line) for line in (folder / f"trace-{host}.jsonl").read_text().splitlines()]
    starts, finishes = frames[::2], frames[1::2]
    if len(starts) != len(finishes) or any(a['phase'] != 'start' or b['phase'] != 'finish'
                                           for a, b in zip(starts, finishes)):
        raise ValueError('incomplete decision trace')
    return [(a['view'], b['response']) for a, b in zip(starts, finishes)]


def normalized_view(view):
    # Match all seat-visible fields, including image fingerprints, private wall
    # clues and public messages. The real elapsed clock differs between runs.
    observations = []
    for event in view['observations']:
        parts = [{**part, 'text': COUNTDOWN.sub('剩余时间 # 秒', part['text'])}
                 if 'text' in part else part for part in event['parts']]
        observations.append({**event, 'parts': parts})
    return {**view, 'observations': observations}


def reproduce(referee, cfg, paths, entry, seed, seat):
    with tempfile.TemporaryDirectory() as scratch:
        target = Path(scratch) / 'match'
        players = [paths[name] for name in entry['order']]
        match = run(referee.absolute(), players, seed, target, 360,
                    Path('bench/public_sheet_renderer.py').resolve())
        if match['scores'] != entry['raw'] or match['faults'] or match['status'] != 'settled':
            raise ValueError(f'historical raw scores do not reproduce for {seed}')
        if any(match[key] != value for key, value in cfg['environment'].items()):
            raise ValueError('different referee')
        for slot, path in enumerate(players, 1):
            if match['strategies'][str(slot)]['sha256'] != cfg['players'][str(path)]:
                raise ValueError('different strategy binary')
        return trace(target, seat)


def first_difference(trial, base):
    for (first_view, trial_pick), (other_view, base_pick) in zip(trial, base):
        if trial_pick['action'] == base_pick['action']:
            continue
        first = normalized_view(first_view)
        if first != normalized_view(other_view):
            raise ValueError('visible history differs before first change of action')
        raw = json.dumps(first, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
        return dict(round=first['round'], step=first['step'], normalized_view_sha256=hashlib.sha256(raw).hexdigest(),
                    candidate_action=trial_pick['action'], incumbent_action=base_pick['action'],
                    candidate_reason=trial_pick['trace']['expected'], incumbent_reason=base_pick['trace']['expected'])
    raise ValueError('no diverging action in pairs with different outcome')


def replay(gate, output, referee, all_changed_seats):
    cfg = json.loads((gate / 'report.json').read_text())['inputs']
    paths = {Path(path).name: Path(path) for path in cfg['players']}
    candidate = Path(cfg['candidate']).name
    result = {}
    for seed in range(cfg['first_seed']+1, cfg['first_seed']+cfg['seeds'], 2):
        row = json.loads((gate / f'{seed}.json').read_text())
        if not all_changed_seats and row['gain'] == 0:
            continue
        for trial, base in zip(row['games'][::2], row['games'][1::2]):
            seat = trial['order'].index(candidate) + 1
            delta = zero_sum_scores(trial['raw'])[str(seat)] - zero_sum_scores(base['raw'])[str(seat)]
            if not delta or (not all_changed_seats and delta * row['gain'] <= 0):
                continue
            key = f'{seed}-{seat}' if all_changed_seats else ('gain' if delta > 0 else 'loss')
            if key in result:
                continue
            histories = [reproduce(referee, cfg, paths, entry, seed, seat) for entry in (trial, base)]
            result[key] = dict(seed=seed, seat=seat, opponents=[n for n in trial['order'] if n != candidate],
                               candidate_raw=trial['raw'], incumbent_raw=base['raw'], zero_sum_seat_gain=delta,
                               **first_difference(*histories))
            if not all_changed_seats:
                break
        if not all_changed_seats and len(result) == 2:
            break
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(f'{len(result)} verified decision pairs', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('gate', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--referee', type=Path, default=Path('build/linux/kuansong_cli'))
    parser.add_argument('--all-changed-seats', action='store_true')
    args = parser.parse_args()
    replay(args.gate, args.output, args.referee, args.all_changed_seats)
