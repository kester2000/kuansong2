def ranks(scores, seats, faults):
    if set(scores) != set(seats) or any(type(score) is not int for score in scores.values()):
        raise ValueError("incomplete referee settlement")
    healthy = [seat for seat in seats if seat not in faults]
    return {seat:1+sum(scores[other]>scores[seat] for other in healthy)
            if seat in healthy else len(healthy)+1 for seat in seats}
