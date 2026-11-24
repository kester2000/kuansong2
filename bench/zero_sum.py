"""LGTBot CalZeroSumScore for the referee's raw settlement scores."""


def zero_sum_scores(scores, multiple=1):
    count = len(scores)
    total = sum(scores.values())
    deviations = {seat: count * value - total for seat, value in scores.items()}
    denominator = sum(map(abs, deviations.values()))
    if not denominator:
        return dict.fromkeys(scores, 0)
    # C++ signed division truncates toward zero before applying the room multiplier.
    return {seat: (1 if diff > 0 else -1) * (abs(diff) * count * 1000 // denominator) * multiple
            for seat, diff in deviations.items()}
