"""One isolated 4K pass. See MATRIX.md for usage and sampling limits."""

import argparse
import json
import os
import signal
import subprocess as sp
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic as now
from time import sleep

from observer import Screen, submitted
from profiles import command
from telemetry import Gpu, Scope

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("clip", type=Path)
parser.add_argument("out", type=Path)
parser.add_argument("terminal")
parser.add_argument("quota", choices=["max", "50"])
parser.add_argument(
    "--mode", choices=["software", "hardware", "direct", "replay", "palette"], default="software"
)
parser.add_argument("--drawings", type=Path)
parser.add_argument("--terminfo", default="", help="explicit TERM for a separate compatibility run")
parser.add_argument("--zink", type=Path, help="hardware Vulkan ICD for Alacritty via Mesa Zink")
parser.add_argument("--pt", type=int, default=36)
parser.add_argument("--late", action="store_true", help="allow five seconds for first paint")
a = parser.parse_args()
out = a.out.resolve()
out.mkdir(parents=True, mode=0o700)
unit = f"media-matrix-{os.getpid()}.scope"
headless = a.terminal == "headless"
replay = a.mode in ("direct", "replay")
assert not replay or (a.drawings and not headless)


def events():
    log = out / "events"
    if log.exists():
        return [json.loads(s) for s in log.read_text().split("\n")[:-1]]
    return []


def run(stack):
    err = stack.enter_context((out / "process.log").open("w"))
    result = {
        "terminal": a.terminal,
        "mode": a.mode,
        "pt": a.pt,
        "quota": a.quota,
        "terminfo": a.terminfo,
    }
    external = {}

    def launch(args, **kwargs):
        proc = sp.Popen(args, stderr=err, **kwargs)

        def stop():
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=4)
                except sp.TimeoutExpired:
                    proc.kill()
                    proc.wait()

        stack.callback(stop)
        return proc

    # Keep socket paths short even in a deeply nested results directory.
    home = Path(stack.enter_context(TemporaryDirectory(dir=out)))
    fd = os.open(home, os.O_DIRECTORY)
    stack.callback(os.close, fd)
    runtime = f"/proc/{os.getpid()}/fd/{fd}"
    env = {
        "HOME": str(home),
        "XDG_RUNTIME_DIR": runtime,
        "LANG": "C.UTF-8",
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_DATA_HOME": str(home / ".local"),
        "XDG_STATE_HOME": str(home / ".state"),
        "TMPDIR": str(home),
        "MEDIA_RUN": str(out),
        "MEDIA_TERM": a.terminal,
        "MEDIA_MODE": a.mode,
        "MEDIA_PLAY_MS": "7700" if a.late else "5200",
        "MEDIA_TERMINFO": a.terminfo,
        "MEDIA_CLIP": str(a.clip.resolve()),
        "MEDIA_NVIM_STATS": "1",
        "MEDIA_HELPER": str(Path(os.getenv("MEDIA_HELPER", "target/release/media-nvim")).resolve()),
        "WAYLAND_DISPLAY": "",
        "LIBGL_ALWAYS_SOFTWARE": "1",
        "GALLIUM_DRIVER": "llvmpipe",
        "MEDIA_NVIM_BENCH_AUTO_THREADS": "1",
        "GDK_BACKEND": "x11",
        "GSK_RENDERER": "gl",
        "QT_QPA_PLATFORM": "xcb",
        "XDG_SESSION_TYPE": "x11",
    }
    if replay:
        env["MEDIA_REPLAY"] = str(a.drawings.resolve())
    if a.zink:
        assert a.terminal == "alacritty" and a.zink.is_file()
        env.update(
            MESA_LOADER_DRIVER_OVERRIDE="zink",
            GALLIUM_DRIVER="zink",
            LIBGL_KOPPER_DRI2="true",
            VK_DRIVER_FILES=str(a.zink.resolve()),
            LIBGL_ALWAYS_SOFTWARE="0",
        )
    for key in (
        "WAYLAND_DISPLAY",
        "WAYLAND_SOCKET",
        "DISPLAY",
        "XAUTHORITY",
        "NVIM",
        "LP_NUM_THREADS",
        "WEZTERM_UNIX_SOCKET",
        "KITTY_LISTEN_ON",
    ):
        os.environ.pop(key, None)
    child = ["python3", "tests/bench/client.py"]
    if not headless:
        x = launch(
            [
                "Xvfb",
                "-noreset",
                "-displayfd",
                "1",
                "-screen",
                "0",
                "3840x2160x24",
                "-dpi",
                "96",
                "-nolisten",
                "tcp",
            ],
            stdout=sp.PIPE,
        )
        external["Xvfb"] = x.pid
        display = x.stdout.readline().decode().strip()
        assert display.isdigit()
        os.environ["DISPLAY"] = ":" + display
        screen = Screen()
        stack.callback(screen.close)
        if a.terminal == "foot":
            env["WAYLAND_DISPLAY"] = "wl"
            weston = launch(
                [
                    "weston",
                    "--backend=x11",
                    "--renderer=pixman",
                    "--no-config",
                    "--shell=kiosk",
                    "--socket=wl",
                    "--width=3480",
                    "--height=2088",
                ],
                env={**os.environ, **env},
                stdout=err,
            )
            external["weston"] = weston.pid
            for _ in range(100):
                if (home / "wl").exists():
                    break
                sleep(0.02)
            assert (home / "wl").exists()
        gl = sp.check_output(["glxinfo", "-B"], env={**os.environ, **env}, text=True, stderr=err)
        result["gl"] = next(l for l in gl.splitlines() if "OpenGL renderer string" in l)
        if a.zink:
            assert "zink" in result["gl"] and "Accelerated: yes" in gl
        else:
            assert "llvmpipe" in result["gl"]
        child = ["dbus-run-session", "--", *command(a.terminal, a.pt, out), *child]
    gpu = Gpu()
    stack.callback(gpu.close)
    result["gpu"] = gpu.info
    scope = [
        "systemd-run",
        "--user",
        "--scope",
        "--quiet",
        "--unit=" + unit,
        "-p",
        "MemoryAccounting=yes",
    ]
    if a.quota == "50":
        scope.extend(["-p", "CPUQuota=50%"])
    player = launch([*scope, "env", *[f"{k}={v}" for k, v in env.items()], *child], stdout=err)
    stack.callback(sp.run, ["systemctl", "--user", "stop", unit], stderr=sp.DEVNULL)

    def wait(get):
        deadline = now() + 9
        while now() < deadline and player.poll() is None:
            value = get()
            if value:
                return value
            sleep(0.025)
        raise RuntimeError("client did not reach expected stage")

    if not headless:
        wait(lambda: (out / "size").exists())
        sleep(0.3)
        for attempt in range(5):
            cols, rows = json.loads((out / "size").read_text())
            if (cols, rows) == (120, 36):
                break
            win = sp.check_output(
                ["xdotool", "search", "--onlyvisible", "--name", "."]
            ).splitlines()[-1]
            geo = sp.check_output(["xdotool", "getwindowgeometry", "--shell", win], text=True)
            values = dict(line.split("=") for line in geo.splitlines())
            w = round(int(values["WIDTH"]) * 120 / cols)
            h = round(int(values["HEIGHT"]) * 36 / rows)
            sp.run(["xdotool", "windowsize", win, str(w), str(h)], check=True)
            sleep(0.5)
        (out / "calibrate").touch()
        wait(lambda: (out / "painted").exists())
        attempts = 24 if a.late else 10
        for attempt in range(attempts):
            sleep(0.25)
            try:
                result["geometry"] = screen.calibrate()
                break
            except (AssertionError, ValueError):
                if attempt == attempts - 1:
                    raise
        (out / "play").touch()
    samples = []

    def observe():
        if not headless:
            samples.append([now(), screen.sample()])

    deadline = now() + 12
    while True:
        observe()
        launched = next((e for e in events() if e[1] == "start"), None)
        if launched:
            start, _, pid = launched
            break
        if player.poll() is not None or now() > deadline:
            raise RuntimeError("no playback start")
        sleep(0.006)
    if a.mode == "palette":
        sleep(0.7)
        result["rgb"] = screen.palette(result["geometry"])
        print(a.terminal, result["rgb"])
        (out / "palette.json").write_text(json.dumps(result))
        assert player.wait(timeout=5) == 0
        return result
    scope = Scope(pid, unit, a.quota, a.terminal, a.mode, external)
    warmup = 1.5 if replay or headless else (5.0 if a.late else 2.5)
    result["warmup"] = warmup
    while now() < start + warmup:
        observe()
        sleep(0.006)
    begin = scope.snapshot()
    telemetry = []
    next_read = begin["t"]
    while now() < begin["t"] + 2:
        observe()
        if now() >= next_read:
            reading = gpu.sample()
            if reading:
                telemetry.append(reading)
            next_read += 0.25
        sleep(0.006)
    end = scope.snapshot()
    result.update(begin=begin, end=end, samples=samples, telemetry=telemetry, **scope.evidence())
    player.wait(timeout=16)
    assert player.returncode == 0
    if a.terminal == "alacritty":
        assert "Running on " + result["gl"].split(": ", 1)[1] in (out / "process.log").read_text()
    lines = events()
    assert not [v for _, k, v in lines if k == "error"]
    assert all(v == [120, 36] for _, k, v in lines if k == "editor")
    controls = [v for _, k, v in lines if k == "control"]
    result["open"] = next((t for t, k, _ in lines if k == "open"), start)
    if not replay:
        ready = next(e for e in controls if e["event"] == "ready")
        assert (ready["cols"], ready["rows"], ready["renderer"]) == (120, 34, "sw")
        result["ready"] = ready
        result["decoder"] = [
            [t, e.get("hwdec")] for t, k, e in lines if k == "control" and e["event"] == "state"
        ]
        if not headless:
            stats = json.loads("".join(v for _, k, v in lines if k == "stats"))
            if stats["video_workers"] != "0" or ready["workers"] != 0:
                raise RuntimeError("decoder thread setting is not automatic")
            result["stats"] = stats
    sent = [[t, submitted(v)] for t, k, v in lines if k == "sent"]
    result["sent"] = sent
    (out / "result.json").write_text(json.dumps(result))
    return result


def timeout(*_):
    raise TimeoutError("terminal trial exceeded 50 seconds")


if __name__ == "__main__":
    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(50)
    with ExitStack() as stack:
        r = run(stack)
        if a.mode != "palette":
            print(out.name, r.get("geometry"), r["pids"], len(r["sent"]), len(r["samples"]))
