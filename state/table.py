from state.games.long_night.model import PublicState
from state.games.long_night.parser import TURN, WALLS, text_of, update_public
from relay.veil.routing import recipients


from contracts.gen.protocol import View
from state.view import for_seat


class Table:
    def __init__(self, seats, local_seats=None):
        self.seats = tuple(seats)
        self.local = set(self.seats if local_seats is None else local_seats)
        self.history = {s: [] for s in self.local}
        self.walls = {}
        self.public = PublicState()
        self.active = None
        self.step = 0
        self.pending = None

    def ingest(self, event):
        text = text_of(event["parts"])
        for seat in recipients(event, self.seats):
            if seat in self.local:
                self.history[seat].append({"event_id":event["id"],"scope":event["scope"],"parts":event["parts"]})
                if event["scope"] == "private" and "墙壁" in text:
                    matches = WALLS.findall(text)
                    if matches:
                        self.walls[seat] = matches[-1]
        if event["scope"] != "public":
            return
        update_public(self.public,text,event["parts"])
        turn = TURN.search(text)
        if turn:
            self.active = turn.group(1)
            self.step = 0
        elif "请继续行动（剩余时间" in text:
            self.step += 1
            self.walls.pop(self.active, None)
        else:
            return
        self.pending = event["id"] if self.active in self.local else None

    def decision(self) -> View | None:
        if self.pending is None:
            return None
        seat, decision_id = self.active, self.pending
        self.pending = None
        return for_seat(seat,decision_id,self.step,self.walls.get(seat),
                        self.public,self.history[seat])
