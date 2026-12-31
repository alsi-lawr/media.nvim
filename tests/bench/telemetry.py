"""Sample a private playback scope, its observers and optional device telemetry."""

import ctypes as c
import os
from pathlib import Path
from time import monotonic, process_time


class Gpu:
    """Read GPU 0 counters directly so the capture loop never shells out."""

    def __init__(self):
        self.device = None
        self.info = {}
        for name in ("libnvidia-ml.so.1", "/run/opengl-driver/lib/libnvidia-ml.so.1"):
            try:
                lib = c.CDLL(name)
                if lib.nvmlInit_v2() == 0:
                    break
            except (OSError, AttributeError):
                pass
        else:
            return
        device = c.c_void_p()
        self.lib = lib
        if lib.nvmlDeviceGetHandleByIndex_v2(0, c.byref(device)) == 0:
            self.device = device
            for key, func, args in [
                ("model", lib.nvmlDeviceGetName, [device]),
                ("driver", lib.nvmlSystemGetDriverVersion, []),
            ]:
                buf = c.create_string_buffer(128)
                if func(*args, buf, len(buf)) == 0:
                    self.info[key] = buf.value.decode(errors="replace")

    def sample(self):
        if not self.device:
            return None
        busy = (c.c_uint * 2)()
        decode, window = c.c_uint(), c.c_uint()
        ok = self.lib.nvmlDeviceGetUtilizationRates(self.device, busy) == 0
        read = getattr(self.lib, "nvmlDeviceGetDecoderUtilization", None)
        valid = read and read(self.device, c.byref(decode), c.byref(window)) == 0
        return {
            "t": monotonic(),
            "gpu": busy[0] if ok else None,
            "decoder": decode.value if valid else None,
            "decoder_window_us": window.value if valid else None,
        }

    def close(self):
        if hasattr(self, "lib"):
            self.lib.nvmlShutdown()


def cpu(pid):
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")


def group(pid):
    relative = Path(f"/proc/{pid}/cgroup").read_text().split("::")[1].strip()
    return Path("/sys/fs/cgroup" + relative)


def limits(scope):
    # The cgroup root has no cpu.max, and an undelegated level can lack it.
    result = []
    while scope != Path("/sys/fs/cgroup"):
        if Path("/sys/fs/cgroup") not in scope.parents:
            raise RuntimeError("expected unified cgroup hierarchy")
        path = scope / "cpu.max"
        result.append(path.read_text().split() if path.exists() else None)
        scope = scope.parent
    return result


class Scope:
    def __init__(self, pid, unit, quota, terminal, mode, external):
        self.path = group(pid)
        self.external = external
        if self.path.name != unit:
            raise RuntimeError("playback outside requested unit")
        self.limits = limits(self.path)
        own = self.limits[0]
        if quota == "50":
            if not own or own[0] == "max" or int(own[0]) * 2 != int(own[1]):
                raise RuntimeError("half CPU quota not applied")
        elif own and own[0] != "max":
            raise RuntimeError("unexpected CPU quota")
        self.pids = {
            int(p): Path(f"/proc/{p}/comm").read_text().strip()
            for p in (self.path / "cgroup.procs").read_text().split()
            if Path(f"/proc/{p}/comm").is_file()
        }
        self.roles = {
            "terminal": [p for p, n in self.pids.items() if terminal[:12] in n],
            "editor": [p for p, n in self.pids.items() if n == "nvim"],
            "helper": [p for p, n in self.pids.items() if n == "media-nvim"],
        }
        if terminal == "headless":
            self.roles = {"helper": self.roles["helper"]}
        elif mode in ("direct", "replay"):
            del self.roles["helper"]
            if mode == "direct":
                del self.roles["editor"]
        if not all(self.roles.values()):
            raise RuntimeError(f"missing scope member {self.roles}")
        self.threads = {
            p: sorted({f.read_text().strip() for f in Path(f"/proc/{p}/task").glob("*/comm")})
            for p in self.roles.get("terminal", [])
        }
        self.affinity = self.check()

    def check(self):
        pids = [pid for members in self.roles.values() for pid in members]
        if any(group(pid) != self.path for pid in pids):
            raise RuntimeError("scope membership changed")
        if any(group(pid) == self.path for pid in [os.getpid(), *self.external.values()]):
            raise RuntimeError("observer inside playback scope")
        return {pid: sorted(os.sched_getaffinity(pid)) for pid in pids}

    def evidence(self):
        if self.check() != self.affinity or limits(self.path) != self.limits:
            raise RuntimeError("CPU limits changed")
        return {
            "roles": self.roles,
            "threads": self.threads,
            "affinity": self.affinity,
            "pids": self.pids,
            "limits": self.limits,
            "online": os.sysconf("SC_NPROCESSORS_ONLN"),
        }

    def snapshot(self):
        fields = dict(line.split() for line in (self.path / "cpu.stat").read_text().splitlines())
        return {
            "t": monotonic(),
            "scope": int(fields["usage_usec"]) / 1e6,
            "throttled": int(fields.get("nr_throttled", 0)),
            "cpu": {p: cpu(p) for members in self.roles.values() for p in members},
            "outside": {
                **{k: cpu(p) for k, p in self.external.items()},
                "observer": process_time(),
            },
        }
