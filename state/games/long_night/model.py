from dataclasses import dataclass, field


@dataclass
class PublicState:
    round: int = 0
    exits: int | None = None
    player_count: int | None = None
    target_direction: int = -1
    positions: dict = field(default_factory=dict)
    eliminated: set = field(default_factory=set)
    pool: list = field(default_factory=list)
    confidence: str | None = None

    def target(self, seat):
        if not self.player_count or seat not in self.positions or seat in self.eliminated:
            return None
        by_index = {index: peer for peer,index in self.positions.items()}
        for offset in range(1,self.player_count):
            index = (self.positions[seat] + offset * self.target_direction) % self.player_count
            peer = by_index.get(index)
            if peer not in self.eliminated:
                return index
        return None
