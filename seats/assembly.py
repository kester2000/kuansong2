from contextlib import contextmanager
from typing import Protocol
from runtime.process.player import player, decide


class Seat(Protocol):
    def act(self, view: dict) -> dict: ...


class ProcessSeat:
    def __init__(self, handle):
        self.handle = handle

    def act(self, view):
        return decide(self.handle, view)


@contextmanager
def algorithm(executable):
    with player(executable) as proc:
        yield ProcessSeat(proc)
