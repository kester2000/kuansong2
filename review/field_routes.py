"""Trace completed 9×9 games using postgame board annotations and public receipts."""
import argparse
import json
import math
from pathlib import Path


MOVES = {"上":(-1,0), "下":(1,0), "左":(0,-1), "右":(0,1)}


def advance(position, delta):
    return tuple((v+d-1)%9+1 for v,d in zip(position,delta))


def displacement(start, end):
    return tuple((b-a+4)%9-4 for a,b in zip(start,end))


def signs(vector):
    return tuple((v>0)-(v<0) for v in vector)


def review(game, board, checkpoints=False):
    if any(turn["capture"] for turn in game["turns"][:-1]):
        return {"verified":False, "reason":"intermediate capture may relocate a player"}
    positions = list(map(tuple,board["start"]))
    seats = len(positions)
    partner = {}
    active = set()
    for a,b,first,second in board["portals"]:
        a,b = tuple(a),tuple(b)
        partner[a],partner[b] = b,a
        if first:active.add(a)
        if second:active.add(b)
    phase = [0]*seats
    speaker = game["own"]
    inferred = None
    bearings, captures = [], []
    own_positions = {}
    for turn in game["turns"]:
        seat = turn["s"]
        choices = turn["m"]+turn["hit"]
        def checkpoint(step,last):
            if checkpoints and seat==speaker and seats==2:
                own_positions[f"{turn['r']}.{step}"]=dict(
                    position=positions[seat],opponent=positions[1-seat],
                    phase=phase[seat],last=last,round=turn["r"],
                    observed=turn["m"][step:step+1] or turn["hit"] or ("停" if turn["stop"] else ""),
                    actual_hit=bool(step==len(turn["m"]) and turn["hit"]))
        checkpoint(0,None)
        if seat!=speaker and inferred is not None and choices and seats==2:
            direction = signs(displacement(positions[seat],inferred))
            odds = {}
            for action,step in MOVES.items():
                dot = sum(x*y for x,y in zip(direction,step))
                odds[action] = 1.9 if dot>0 else .72 if dot<0 else 1.
            action = choices[0]
            chance = .45/4+.55*odds[action]/sum(odds.values())
            bearings.append(dict(round=turn["r"],toward=odds[action]==1.9,
                                 log_gain_vs_uniform=math.log(4*chance)))
        if turn["capture"] and seat!=speaker and seats==2:
            distance=sum(map(abs,displacement(positions[seat],positions[speaker])))
            captures.append(dict(round=turn["r"],successful_steps=len(turn["m"]),
                                 starting_toroidal_distance=distance))
        for index,action in enumerate(turn["m"],1):
            moving_through_portal = phase[seat]>0
            if phase[seat]==1:
                positions[seat]=partner[positions[seat]]
                phase[seat]=0
            elif phase[seat]==2:
                phase[seat]=1
            else:
                positions[seat]=advance(positions[seat],MOVES[action])
                entry=positions[seat]
                if entry in active:
                    phase[seat]=2
                    if partner[entry] not in active:
                        active.remove(entry)
                        active.add(partner[entry])
            if seat==speaker and seats==2:
                if moving_through_portal:inferred=None
                elif inferred is not None:inferred=advance(inferred,MOVES[action])
                if index in turn["sound"]:
                    listener=positions[1-seat]
                    bearing=signs(displacement(listener,positions[seat]))
                    inferred=advance(listener,tuple(2*x for x in bearing))
            checkpoint(index,action)
        if seat!=speaker:inferred=None
    if positions != list(map(tuple,board["end"])):
        return {"verified":False,"reason":"final squares disagree with the closed board"}
    result={"verified":True,"rival_captures":captures,"bearing_predictions":bearings}
    if checkpoints:result["own_positions"]=own_positions
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("turns",type=Path)
    parser.add_argument("boards",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    games=json.loads(args.turns.read_text(encoding="utf-8-sig"))
    boards=json.loads(args.boards.read_text(encoding="utf-8"))
    cases={str(g["origin"]):review(g,boards[str(g["origin"])]) for g in games if str(g["origin"]) in boards}
    args.output.write_text(json.dumps(cases,indent=2)+"\n",encoding="utf-8")
    print(sum(row["verified"] for row in cases.values()),"resolved boards of",len(cases))
