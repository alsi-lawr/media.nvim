"""Inside the measured scope. Negotiate the PTY, then run one playback path."""

import json
import os
import subprocess as sp
import sys
from pathlib import Path
from time import monotonic as now
from time import sleep

folder = Path(os.environ["MEDIA_RUN"])
mode = os.environ["MEDIA_MODE"]
log = (folder / "events").open("w")


def note(kind, value):
    print(json.dumps([now(), kind, value]), file=log, flush=True)


def sent(frame):
    note("sent", frame.split(b"\x1b[2;1H")[1].split(b"\x1b[3;1H")[0].decode())


def headless():
    with sp.Popen([os.environ["MEDIA_HELPER"]], stdin=sp.PIPE, stdout=sp.PIPE) as proc:

        def control(op, **fields):
            proc.stdin.write((json.dumps(dict(v=1, op=op, **fields)) + "\n").encode())
            proc.stdin.flush()

        note("start", proc.pid)
        control(
            "open",
            path=os.environ["MEDIA_CLIP"],
            cols=120,
            rows=34,
            cells=4096,
            hwdec=mode == "hardware",
        )
        frames = []
        for line in proc.stdout:
            if line.startswith(b"F "):
                token, frame = line.split(b"\t")
                _, generation, seq = token.split()
                control("credit", generation=int(generation), seq=int(seq))
                sent(frame)
                frames.append(frame)
            else:
                event = json.loads(line)
                assert event["event"] != "error", event
                note("control", event)
                if event["event"] == "end":
                    break
        control("stop")
        assert proc.wait(timeout=2) == 0
        (folder / "drawings").write_bytes(b"".join(frames))


def terminal():
    # Some terminal frontends add chrome to the requested geometry.
    while not (folder / "calibrate").exists():
        size = folder / "new-size"
        size.write_text(json.dumps(list(os.get_terminal_size())))
        size.rename(folder / "size")
        sleep(0.05)
    cols, rows = os.get_terminal_size()
    note("grid", [cols, rows, os.getpid(), os.getenv("TERM")])
    assert (cols, rows) == (120, 36), (cols, rows)
    stripe = "".join(f"\x1b[{107 - 67 * (i % 2)}m      " for i in range(20))
    screen = "".join(f"\x1b[{i};1H{stripe}" for i in range(1, 35))
    # Separate the last stripe from a terminal's white default background.
    screen += "\x1b[35;1H\x1b[40m" + " " * 120
    screen += "\x1b[34;120H\x1b[107m "
    print("\x1b[?25l\x1b[?7l" + screen + "\x1b[0m", end="", flush=True)
    (folder / "painted").touch()
    while not (folder / "play").exists():
        sleep(0.02)
    print("\x1b[?25h\x1b[?7h\x1b[2J\x1b[H", end="", flush=True)
    if os.environ.get("MEDIA_TERMINFO"):
        os.environ["TERM"] = os.environ["MEDIA_TERMINFO"]
    # st resets HOME from passwd before spawning its child.
    os.environ["HOME"] = os.environ["TMPDIR"]
    if mode != "direct":
        os.execlp(
            "nvim", "nvim", "-u", "NONE", "-i", "NONE", "-n", "-c", "luafile tests/bench/matrix.lua"
        )
    frames = Path(os.environ["MEDIA_REPLAY"]).read_bytes().splitlines()
    start = now()
    note("start", os.getpid())
    for i, frame in enumerate(frames[:165]):
        sleep(max(0, start + i / 30 - now()))
        sys.stdout.buffer.write(frame)
        sys.stdout.flush()
        sent(frame)


if os.environ["MEDIA_TERM"] == "headless":
    headless()
else:
    terminal()
