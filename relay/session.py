import hashlib
import json
import time
from contextlib import ExitStack
from pathlib import Path

from relay.host import referee
from relay.outcome import ranks
from runtime.alert import alert
from seats.assembly import algorithm
from state.table import Table
from state.ingest.media import local_images

ROOT = Path(__file__).resolve().parents[1]


def fingerprint(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def append(stream, data):
    print(json.dumps(data, ensure_ascii=False, allow_nan=False), file=stream, flush=True)


def run(binary, strategies, seed, folder, timeout, renderer=None, *, record_trace=True):
    folder.mkdir(parents=True, exist_ok=False)
    start = time.monotonic()
    cpu_start = time.thread_time()
    result = {"seed": seed, "status": "abnormal", "faults": {}, "decisions": 0,
              "strategies": {}, "scores": {}, "rank": {}, "profile": {"state": 0, "strategy": 0}}
    seats = [str(i + 1) for i in range(len(strategies))]
    table = Table(seats)
    try:
        with ExitStack() as stack:
            handles, logs = {}, {}
            for seat, path in zip(seats, strategies):
                result["strategies"][seat] = {"name": path.name, "sha256": fingerprint(path)}
                handles[seat] = stack.enter_context(algorithm(path))
                if record_trace:
                    logs[seat] = stack.enter_context((folder / f"trace-{seat}.jsonl").open("x", encoding="utf-8"))
            events = stack.enter_context((folder / "events.jsonl").open("x", encoding="utf-8")) if record_trace else None
            receive, send = stack.enter_context(referee(binary, folder / "images", seed, folder / "referee.log", renderer))
            ready = receive(timeout)
            commit = (ROOT / "lgtbot.commit").read_text().strip()
            if ready.get("type") != "ready" or ready["commit"] != commit:
                raise ValueError("referee version mismatch")
            result.update(commit=commit, referee_sha256=fingerprint(binary),
                          plugin_sha256=fingerprint(binary.parent / "plugins/long_night/libgame.so"),
                          public_sheet_renderer_sha256=fingerprint(renderer) if renderer else None,
                          core_sha256=fingerprint(binary.parent/"libbot_core.so"),
                          game_runner_sha256=fingerprint(binary.parent/"match_game_runner"),
                          options={"mode":"幻变","size":9,"capture":"上家","point_capture":True})
            result["profile"]["startup"] = time.monotonic() - start
            setup = iter([(seats[0], "#新游戏 漫漫长夜"), *((s, "#加入") for s in seats[1:]),
                          (seats[0], "#开始")])
            request = 1
            send(request, *next(setup))
            waiting = True
            while True:
                remaining = timeout - (time.monotonic() - start)
                if remaining <= 0:
                    raise TimeoutError("match deadline")
                frame = receive(remaining)
                if frame["type"] == "message":
                    local_images(frame, folder / "images", binary.parent / "pool_reader", renderer is not None)
                if events:
                    append(events, frame)
                kind = frame["type"]
                if kind == "message":
                    t = time.monotonic()
                    table.ingest(frame)
                    result["profile"]["state"] += time.monotonic() - t
                elif kind == "settlement":
                    result["seat_positions"] = table.public.positions
                    scores = frame["scores"]
                    result["rank"] = ranks(scores,seats,result["faults"])
                    result["scores"] = scores
                    result["status"] = "settled"
                    break
                elif kind == "ack":
                    if not waiting or frame["request"] != request or frame["code"] not in (0,10000,10001,10003):
                        raise ValueError(f"unexpected referee acknowledgement {frame}")
                    waiting = False
                    command = next(setup, None)
                    if command:
                        request += 1
                        send(request, *command)
                        waiting = True
                if waiting:
                    continue
                view = table.decision()
                if view is None or view["seat"] in result["faults"]:
                    continue
                seat = view["seat"]
                if "opening_pool_size" not in result:
                    result["opening_pool_size"] = len(view["block_pool"])
                if record_trace:
                    append(logs[seat], {"phase":"start","view":view})
                t = time.monotonic()
                try:
                    response = handles[seat].act(view)
                except (ValueError, KeyError, TimeoutError, OSError) as error:
                    result["faults"][seat] = str(error)
                    alert(f"实验座位 {seat} 故障 {type(error).__name__}")
                    if record_trace:
                        append(logs[seat], {"phase":"fault","error":str(error)})
                    continue
                finally:
                    result["profile"]["strategy"] += time.monotonic() - t
                if record_trace:
                    append(logs[seat], {"phase":"finish","response":response})
                result["decisions"] += 1
                request += 1
                send(request, seat, response["action"])
                waiting = True
    except Exception as error:
        alert(f"实验局异常 {type(error).__name__}")
        result["error"] = f"{type(error).__name__}: {error}"
    result["profile"]["python_cpu"] = time.thread_time() - cpu_start
    result["profile"]["wall"] = time.monotonic() - start
    temporary = folder / "result.tmp"
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(folder / "result.json")
    return result
