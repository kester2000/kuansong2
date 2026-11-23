import json
import subprocess
import re
import sys
import os
import socket
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from contextlib import contextmanager, suppress
from contracts.validate import validate


@contextmanager
def player(executable):
    binary = Path(executable).resolve(strict=True)
    endpoint = os.environ.get("KUANSONG_PLAYER_SOCKET")
    if endpoint:
        if binary != Path(os.environ["KUANSONG_SOCKET_PLAYER"]).resolve(strict=True):
            raise ValueError("strategy does not match the isolated socket service")
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(5)
            sock.connect(endpoint)
            with sock.makefile("rw",encoding="utf-8") as stream:
                yield stream, None
        return
    command = [str(binary)]
    if sys.platform.startswith("linux"):
        command = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session",
                   "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib",
                   "--symlink", "usr/lib64", "/lib64", "--ro-bind", str(binary), "/strategy",
                   "--clearenv", "--", "/strategy"]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               encoding="utf-8", bufsize=1)
    with ThreadPoolExecutor(max_workers=1) as reader:
        try:
            yield process, reader
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()
            with suppress(BrokenPipeError):
                process.stdin.close()
            process.stdout.close()


def decide(handle, view):
    process, reader = handle

    def exchange():
        process.stdin.write(json.dumps(view, ensure_ascii=False) + "\n")
        process.stdin.flush()
        return json.loads(process.stdout.readline())

    if reader is None:
        process.write(json.dumps(view,ensure_ascii=False)+"\n")
        process.flush()
        response = json.loads(process.readline())
    else:
        future = reader.submit(exchange)
        try:
            response = future.result(timeout=5)
        except TimeoutError:
            process.kill()
            raise
    validate(response,"action.schema.json")
    if not isinstance(response,dict):
        raise ValueError("expected a decision object")
    if response["version"] != 1 or response["event_id"] != view["event_id"]:
        raise ValueError("response does not match decision")
    if not isinstance(response.get("action"), str) or not re.fullmatch(r"停止|[上下左右]{1,32}", response["action"]):
        raise ValueError("illegal action")
    trace = response["trace"]
    if (not isinstance(trace,dict) or not isinstance(trace.get("expected"),str)
            or not trace["expected"] or not isinstance(trace.get("candidates"),list)
            or not isinstance(trace.get("rejected"),list) or not isinstance(trace.get("evidence"),list)):
        raise ValueError("invalid decision trace")
    return response
