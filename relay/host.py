import json
import os
import queue
import signal
import subprocess
import threading
from contextlib import contextmanager


@contextmanager
def referee(binary, images, seed, diagnostics, renderer=None):
    images.mkdir()
    original_renderer = str(binary.parent / "markdown2image")
    with diagnostics.open("w", encoding="utf-8") as errors:
        proc = subprocess.Popen([binary, binary.parent / "plugins", images], cwd=images,
                                env={**os.environ, "KUANSONG_SEED": str(seed),
                                     "KUANSONG_RENDERER": str(renderer) if renderer else original_renderer,
                                     "KUANSONG_ORIGINAL_RENDERER": original_renderer},
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors,
                                text=True, encoding="utf-8", start_new_session=True)
        frames = queue.Queue()

        def read():
            try:
                for line in proc.stdout:
                    frames.put(json.loads(line))
            except Exception as error:
                frames.put(error)
            finally:
                frames.put(None)

        thread = threading.Thread(target=read, daemon=True)
        thread.start()

        def receive(timeout):
            frame = frames.get(timeout=timeout)
            if frame is None:
                raise EOFError("referee closed its protocol stream")
            if isinstance(frame, Exception):
                raise frame
            if frame.get("version") != 1:
                raise ValueError("unsupported referee protocol")
            return frame

        def send(request, seat, command):
            proc.stdin.write(json.dumps(dict(version=1, request=request, seat=seat, command=command),
                                        ensure_ascii=False) + "\n")
            proc.stdin.flush()

        try:
            yield receive, send
        finally:
            try:
                proc.stdin.close()
                proc.wait(timeout=3)
            except (BrokenPipeError, subprocess.TimeoutExpired):
                pass
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
            proc.stdout.close()
            thread.join(timeout=2)
