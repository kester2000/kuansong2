def recipients(event, seat_ids):
    if event["scope"] == "public" and event.get("target") is None:
        return tuple(seat_ids)
    if event["scope"] == "private" and event.get("target") in seat_ids:
        return (event["target"],)
    raise ValueError("invalid visibility or recipient")
