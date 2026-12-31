"""One isolated terminal playback pass. See BENCHMARK.md for dependencies."""

import ctypes as c
import json
import os
import subprocess as sp
import sys
from array import array
from contextlib import ExitStack
from pathlib import Path
from threading import Thread
from time import monotonic as now
from time import sleep

term, quota, rate, folder = sys.argv[1:]
out = Path(folder).resolve()
out.mkdir(mode=0o700, parents=True, exist_ok=False)
assert term in ("alacritty", "kitty") and quota in ("baseline", "100", "50")
unit = f"media-bench-{os.getpid()}.scope"
log = out / "viewer.log"
err = (out / "process.log").open("w")
stack = ExitStack()


def launch(cmd, **kwargs):
    proc = sp.Popen(cmd, stderr=err, **kwargs)

    def stop():
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=3)

    stack.callback(stop)
    return proc


def sample_audio(pipe, pulses):
    # Timestamp the first above-threshold sample in each burst. Subtract the
    # remainder of its block; scheduling and sink latency are still measured.
    while block := pipe.read(480):
        t = now()
        samples = array("h", block)
        if max(samples) > 1000 and (not pulses or t - pulses[-1] > 0.3):
            i = next(i for i, v in enumerate(samples) if v > 1000)
            pulses.append(t - (len(samples) - i) / 48000)


def screen():
    x = c.CDLL(os.getenv("MEDIA_X11", "libX11.so.6"))
    ptr, word, num = c.c_void_p, c.c_ulong, c.c_int
    x.XOpenDisplay.restype = ptr
    display = ptr(x.XOpenDisplay(None))
    assert display
    stack.callback(x.XCloseDisplay, display)
    x.XDefaultRootWindow.restype = word
    root = word(x.XDefaultRootWindow(display))
    x.XGetImage.restype = ptr
    x.XGetPixel.restype = word

    def row(y, points):
        image = ptr(x.XGetImage(display, root, 0, num(y), 1000, 1, word(-1), 2))
        assert image
        pixels = [x.XGetPixel(image, num(p), 0) for p in points]
        x.XDestroyImage(image)
        return pixels

    return row


def events():
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text().split("\n")[:-1]]


def stat(group):
    return {
        k: int(v)
        for k, v in (
            line.split() for line in (group / "cpu.stat").read_text().splitlines()
        )
    }


def benchmark():
    x = launch(
        ["Xvfb", "-displayfd", "1", "-screen", "0", "1200x800x24", "-nolisten", "tcp"],
        stdout=sp.PIPE,
    )
    os.environ["DISPLAY"] = ":" + x.stdout.readline().decode().strip()
    row = screen()
    # Isolate the playback monitor from the desktop sound server.
    pulse = {
        "XDG_RUNTIME_DIR": str(out),
        "HOME": str(out),
        "PIPEWIRE_REMOTE": "absent",
        "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent",
        "ALSA_CONFIG_PATH": "/dev/null",
    }
    socket = str(out / "p")
    assert len(socket) < 104
    launch(
        [
            "pulseaudio",
            "-n",
            "--use-pid-file=no",
            "--exit-idle-time=-1",
            "--load=module-null-sink sink_name=bench rate=48000",
            "--load=module-native-protocol-unix socket=" + socket,
        ],
        env=dict(os.environ, **pulse),
    )
    for _ in range(200):
        if Path(socket).exists():
            break
        sleep(0.01)
    assert Path(socket).exists(), "private audio server failed"
    pulse.update(PULSE_SERVER="unix:" + socket, PULSE_SINK="bench")
    recorder = launch(
        [
            "parec",
            "-d",
            "bench.monitor",
            "--raw",
            "--rate=48000",
            "--channels=1",
            "--format=s16le",
            "--latency-msec=10",
            "--process-time-msec=5",
        ],
        stdout=sp.PIPE,
        env=dict(os.environ, **pulse),
    )
    pulses = []
    Thread(target=sample_audio, args=(recorder.stdout, pulses), daemon=True).start()

    sleep(2)  # let the private sink and recorder start before measuring
    cmd = [
        "systemd-run",
        "--user",
        "--scope",
        "--quiet",
        "--unit=" + unit,
        "-p",
        "MemoryAccounting=yes",
    ]
    if quota != "baseline":
        cmd.extend(["-p", "CPUQuota=" + quota + "%"])
        pulse.update(LIBGL_ALWAYS_SOFTWARE="1", GALLIUM_DRIVER="llvmpipe")
    pulse.update(
        LP_NUM_THREADS="2",
        MEDIA_NVIM_STATS="1",
        MEDIA_LOG=str(log),
        MEDIA_RATE=rate,
        TMPDIR=str(out),
        WAYLAND_DISPLAY="",
    )
    cmd += ["env"] + [k + "=" + v for k, v in pulse.items()]
    if term == "alacritty":
        cmd += [
            "alacritty",
            "--config-file",
            "/dev/null",
            "-vv",
            "-o",
            "general.ipc_socket=false",
            "-o",
            "window.dimensions.columns=80",
            "-o",
            "window.dimensions.lines=26",
            "-e",
        ]
    else:
        cmd += [
            "kitty",
            "--config",
            "NONE",
            "--debug-rendering",
            "-o",
            "linux_display_server=x11",
            "-o",
            "remember_window_size=no",
            "-o",
            "initial_window_width=80c",
            "-o",
            "initial_window_height=26c",
        ]
    cmd += [
        "nvim",
        "-u",
        "NONE",
        "-i",
        "NONE",
        "-n",
        "-c",
        "luafile tests/bench/viewer.lua",
    ]
    player = launch(cmd, stdout=err)
    stack.callback(sp.run, ["systemctl", "--user", "stop", unit], stderr=sp.DEVNULL)

    def wait(kind):
        deadline = now() + 5
        while now() < deadline and player.poll() is None:
            for t, k, data in events():
                if k == kind:
                    return t, data
            sleep(0.015)
        raise RuntimeError(events())

    _, editor = wait("editor")
    assert editor[:2] == [80, 26], editor
    win = (
        sp.check_output(["xdotool", "search", "--onlyvisible", "--name", "."])
        .splitlines()[-1]
        .decode()
    )

    def xdo(*args):
        return sp.check_output(["xdotool", *args]).decode()

    xdo("windowfocus", "--sync", win)
    geometry = dict(
        line.split("=")
        for line in xdo("getwindowgeometry", "--shell", win).splitlines()
    )
    w, h = int(geometry["WIDTH"]) // 80, int(geometry["HEIGHT"]) // 26
    sleep(0.45)
    still = [row(y * h, [40 * w])[0] for y in (6, 18)]
    start, _ = wait("video")
    points = [int(x * w / 8) for x in [40, 120, *range(184, 569, 48), 620]]
    frames, keys, stats = [], {}, []

    def observe(until):
        while now() < until:
            pixels = row(3 * h, points)
            if pixels[-1] > 0xEEEEEE:
                n = sum((value > 0x808080) << i for i, value in enumerate(pixels[2:-1]))
                if not frames or n != frames[-1][1]:
                    frames.append(
                        [now(), n, pixels[0] > 0x808080, pixels[1] > 0x808080]
                    )
            sleep(0.006)

    observe(start + 1)
    nvim, helper = [d for _, k, d in events() if k == "job"][-1]

    def group_for(pid):
        return Path(
            "/sys/fs/cgroup"
            + Path(f"/proc/{pid}/cgroup").read_text().strip().split("::")[1]
        )

    group = group_for(helper)
    assert group.name == unit and group_for(nvim) == group
    pids = {
        int(p): Path(f"/proc/{p}/comm").read_text().strip()
        for p in (group / "cgroup.procs").read_text().split()
    }
    terminal = next(p for p, name in pids.items() if term in name)
    assert group_for(terminal) == group
    threads = {
        p: sorted(
            {
                f.read_text().strip()
                for f in Path(f"/proc/{p}/task").glob("*/comm")
                if f.exists()
            }
        )
        for p in (terminal, nvim, helper)
    }
    if quota != "baseline":
        assert "llvmpipe-0" in threads[terminal], threads
    limit = (
        (group / "cpu.max").read_text().strip()
        if (group / "cpu.max").exists()
        else "max"
    )
    if quota == "baseline":
        assert limit.startswith("max")
    else:
        amount, period = map(int, limit.split())
        assert amount / period == int(quota) / 100

    def checkpoint():
        stats.append([now(), stat(group), int((group / "memory.current").read_text())])

    checkpoint()
    observe(start + 5.6)
    checkpoint()

    def key(name, keycode, delay):
        keys[name] = now()
        xdo("key", keycode)
        observe(now() + delay)

    key("pause", "space", 0.4)
    key("back", "Left", 0.4)
    key("forward", "Right", 0.4)
    xdo("windowsize", win, str(w * 64), str(h * 22))
    sleep(0.35)
    small = row(3 * h, [62 * w])[0]
    xdo("windowsize", win, geometry["WIDTH"], geometry["HEIGHT"])
    sleep(0.4)
    restored = row(3 * h, [77 * w])[0]
    key("resume", "space", 2.85)

    peak = int((group / "memory.peak").read_text())
    key("close", "q", 0.08)
    player.wait(timeout=5)
    result = {
        "resized": [small, restored],
        "term": term,
        "quota": quota,
        "rate": rate,
        "cell": [w, h],
        "editor": editor,
        "still": still,
        "pids": pids,
        "threads": threads,
        "limit": limit,
        "stats": stats,
        "peak": peak,
        "frames": frames,
        "keys": keys,
        "pulses": pulses,
        "events": events(),
    }
    (out / "result.json").write_text(json.dumps(result))
    return result


with stack:
    data = benchmark()
    print(data["threads"], data["cell"], data["still"], data["limit"])
    print(len(data["frames"]), data["frames"][:3], data["pulses"])
