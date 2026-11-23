from collections import defaultdict


def breakdown(reports):
    seats = defaultdict(lambda: {"played":0,"first":0,"faults":0})
    stages = defaultdict(lambda: {"decisions":0,"observable":0,"missed":0})
    for report in reports.values():
        for seat,strategy in report["strategies"].items():
            row=seats[(strategy,seat)]
            if report["status"]=="settled":
                row["played"]+=1
                row["first"]+=report["rank"].get(seat)==1 and seat not in report["faults"]
            row["faults"]+=seat in report["faults"]
        for step in report["steps"]:
            phase="开局" if step["round"]==1 else "后续回合"
            row=stages[(report["strategies"][step["seat"]],phase)]
            row["decisions"]+=1
            row["observable"]+=step["matched"] is not None
            row["missed"]+=step["matched"] is False
    return {"seat":[{"strategy":k[0],"seat":k[1],**v} for k,v in seats.items()],
            "stage":[{"strategy":k[0],"stage":k[1],**v} for k,v in stages.items()]}
