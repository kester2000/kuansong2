from contracts.gen.protocol import View


def for_seat(seat, decision_id, step, walls, public, observations) -> View:
    return {"version":1,"game":"long_night","seat":seat,"event_id":decision_id,
            "can_act":True,"step":step,"walls":walls,"round":public.round,
            "block_pool":list(public.pool),"exits":public.exits,
            "pool_confidence":public.confidence,"target_position":public.target(seat),
            "observations":list(observations)}
