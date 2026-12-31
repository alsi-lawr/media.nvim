"""One isolated 4K pass. See MATRIX.md for usage and sampling limits."""

import argparse
import json
import os
import subprocess as sp
from contextlib import ExitStack
from pathlib import Path
from time import monotonic as now
from time import process_time, sleep

from observer import Screen, submitted
from profiles import command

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
parser.add_argument("--pt", type=int, default=38)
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


def cpu(pid):
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")


def group(pid):
    return Path("/sys/fs/cgroup" + Path(f"/proc/{pid}/cgroup").read_text().split("::")[1].strip())


def run(stack):
    err = stack.enter_context((out / "process.log").open("w"))
    result = {"terminal": a.terminal, "mode": a.mode, "pt": a.pt}
    external = {}

    def launch(args, **kwargs):
        proc = sp.Popen(args, stderr=err, **kwargs)

        def stop():
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=4)

        stack.callback(stop)
        return proc

    # Keep socket paths short even in a deeply nested results directory.
    fd = os.open(out, os.O_DIRECTORY)
    stack.callback(os.close, fd)
    runtime = f"/proc/{os.getpid()}/fd/{fd}"
    env = {
        "HOME": str(out),
        "XDG_RUNTIME_DIR": runtime,
        "LANG": "C.UTF-8",
        "XDG_CONFIG_HOME": str(out / ".config"),
        "XDG_CACHE_HOME": str(out / ".cache"),
        "XDG_DATA_HOME": str(out / ".local"),
        "XDG_STATE_HOME": str(out / ".state"),
        "TMPDIR": str(out),
        "MEDIA_RUN": str(out),
        "MEDIA_TERM": a.terminal,
        "MEDIA_MODE": a.mode,
        "MEDIA_TERMINFO": a.terminfo,
        "MEDIA_CLIP": str(a.clip.resolve()),
        "MEDIA_NVIM_STATS": "1",
        "MEDIA_HELPER": str(Path(os.getenv("MEDIA_HELPER", "target/release/media-nvim")).resolve()),
        "WAYLAND_DISPLAY": "",
        "LIBGL_ALWAYS_SOFTWARE": "1",
        "GALLIUM_DRIVER": "llvmpipe",
        "LP_NUM_THREADS": "2",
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
    for key in ("WAYLAND_DISPLAY", "WAYLAND_SOCKET", "DISPLAY", "XAUTHORITY", "NVIM"):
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
                "4352x2560x24",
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
                    "--width=3720",
                    "--height=2232",
                ],
                env={**os.environ, **env},
                stdout=err,
            )
            external["weston"] = weston.pid
            for _ in range(100):
                if (out / "wl").exists():
                    break
                sleep(0.02)
            assert (out / "wl").exists()
        gl = sp.check_output(["glxinfo", "-B"], env={**os.environ, **env}, text=True, stderr=err)
        result["gl"] = next(l for l in gl.splitlines() if "OpenGL renderer string" in l)
        if a.zink:
            assert "zink" in result["gl"] and "Accelerated: yes" in gl
        else:
            assert "llvmpipe" in result["gl"]
        child = ["dbus-run-session", "--", *command(a.terminal, a.pt, out), *child]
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
        raise RuntimeError([e for e in events() if e[1] != "sent"][-6:])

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
        for attempt in range(10):
            sleep(0.25)
            try:
                result["geometry"] = screen.calibrate()
                break
            except (AssertionError, ValueError):
                if attempt == 9:
                    raise
        (out / "play").touch()
    start, _, pid = wait(lambda: next((e for e in events() if e[1] == "start"), None))
    if a.mode == "palette":
        sleep(0.7)
        result["rgb"] = screen.palette(result["geometry"])
        print(a.terminal, result["rgb"])
        (out / "palette.json").write_text(json.dumps(result))
        assert player.wait(timeout=5) == 0
        return result
    scope = group(pid)
    assert scope.name == unit
    limit = (scope / "cpu.max").read_text().split() if (scope / "cpu.max").exists() else ["max"]
    result["limit"] = limit
    if a.quota == "50":
        assert int(limit[0]) * 2 == int(limit[1])
    else:
        assert limit[0] == "max"
    sleep(max(0, start + 1 - now()))
    pids = {
        int(p): Path(f"/proc/{p}/comm").read_text().strip()
        for p in (scope / "cgroup.procs").read_text().split()
    }
    result["pids"] = pids
    if not headless:
        name = a.terminal[:12]
        terminals = [p for p, n in pids.items() if name in n]
        assert terminals, pids
        assert replay or "media-nvim" in pids.values()
        assert a.mode == "direct" or "nvim" in pids.values()
        result["threads"] = {
            p: sorted(
                {
                    f.read_text().strip()
                    for f in Path(f"/proc/{p}/task").glob("*/comm")
                    if f.exists()
                }
            )
            for p in terminals
        }
    assert all(group(p) == scope for p in pids)
    assert all(group(p) != scope for p in [os.getpid(), *external.values()])

    def snapshot():
        fields = dict(line.split() for line in (scope / "cpu.stat").read_text().splitlines())
        return {
            "t": now(),
            "scope": int(fields["usage_usec"]) / 1e6,
            "throttled": int(fields.get("nr_throttled", 0)),
            "cpu": {p: cpu(p) for p in pids if Path(f"/proc/{p}").exists()},
            "outside": {**{k: cpu(p) for k, p in external.items()}, "observer": process_time()},
        }

    samples = []
    assert now() < start + 1.5
    sleep(start + 1.5 - now())
    begin = snapshot()
    while now() < begin["t"] + 3:
        if not headless:
            samples.append([now(), screen.sample()])
        sleep(0.006)
    end = snapshot()
    result.update(begin=begin, end=end, samples=samples)
    player.wait(timeout=16)
    assert player.returncode == 0
    if a.terminal == "alacritty":
        assert "Running on " + result["gl"].split(": ", 1)[1] in (out / "process.log").read_text()
    lines = events()
    assert not [v for _, k, v in lines if k == "error"]
    assert all(v == [120, 36] for _, k, v in lines if k == "editor")
    controls = [v for _, k, v in lines if k == "control"]
    if not replay:
        ready = next(e for e in controls if e["event"] == "ready")
        assert (ready["cols"], ready["rows"], ready["renderer"]) == (120, 34, "sw")
        states = [e["hwdec"] for e in controls if e["event"] == "state"]
        assert states
        result["decoder"] = states
    sent = [[t, submitted(v)] for t, k, v in lines if k == "sent"]
    result["sent"] = sent
    (out / "result.json").write_text(json.dumps(result))
    return result


if __name__ == "__main__":
    with ExitStack() as stack:
        r = run(stack)
        if a.mode != "palette":
            print(out.name, r.get("geometry"), r["pids"], len(r["sent"]), len(r["samples"]))
