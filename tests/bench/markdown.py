"""Markdown delivery report and non-identifying host summary."""

import json
import os
import platform
import re
from pathlib import Path

from telemetry import Gpu


def system():
    cpu = Path("/proc/cpuinfo").read_text().split("\n\n")
    model = next(
        (s.split(":", 1)[1].strip() for s in cpu[0].splitlines() if s.startswith("model name")),
        "unknown CPU",
    )
    ids = [dict(line.split(":", 1) for line in block.splitlines() if ":" in line) for block in cpu]
    fields = [{k.strip(): v.strip() for k, v in row.items()} for row in ids]
    cores = {(row.get("physical id"), row["core id"]) for row in fields if "core id" in row}
    gpu = Gpu()
    gpu.close()
    return {
        "os": platform.freedesktop_os_release()["PRETTY_NAME"],
        "cpu": model,
        "cores": len(cores) or "unknown",
        "logical": os.sysconf("SC_NPROCESSORS_ONLN"),
        "gpu": gpu.info,
        "versions": os.environ.get("MEDIA_BENCH_VERSIONS", "unavailable"),
    }


def number(value, digits=1):
    return "—" if value is None else f"{value:.{digits}f}"


MODES = {"SW": "Uncapped", "Half": "½ CPU", "HW": "HW"}


def fps(trial):
    if "failure" in trial:
        return "Failed"
    m = trial["metrics"]
    if m["fps"] is None:
        return "Insufficient"
    value = number(m["fps"], 2)
    if m["active"] in ("unknown", "fallback") or m["active"].startswith("mixed"):
        return f"{value} ({m['active'].split()[0]})"
    return value + (" !" if m["issues"] else "")


def mode(trial):
    name = MODES[trial["profile"]]
    if "default" in trial.get("initial", trial):
        name += " (xterm)"
    if "initial" in trial or "retry" in trial:
        name += " (5s retry)"
    return name


def comparison(terminal, profiles):
    trials = [profiles.get(key) for key in MODES]

    def group(get, digits=0):
        return " / ".join(
            number(get(t["metrics"]), digits) if t and "metrics" in t else "—" for t in trials
        )

    warnings = []
    for key, trial in profiles.items():
        if "initial" in trial or "retry" in trial:
            warnings.append(f"{key} 5 s warm-up")
        if "failure" in trial:
            warnings.append(f"{key} failed")
        elif trial["metrics"]["fps"] is None:
            warnings.append(f"{key} insufficient")
        elif trial["metrics"]["issues"]:
            warnings.append(f"{key} flagged")
    if any("default" in t.get("initial", t) for t in profiles.values()):
        warnings.append("xterm-256color")
    return [
        terminal,
        *(number(t["metrics"]["fps"], 2) if t and "metrics" in t else "—" for t in trials),
        group(lambda m: m["cpu"]["scope"]),
        group(lambda m: m["gpu"]["gpu"], 1),
        group(lambda m: m["p95_ms"]),
        ", ".join(warnings) or "—",
    ]


def line(cells):
    return "| " + " | ".join(cell.replace("|", r"\|") for cell in cells) + " |"


def table(headers, body, fixed):
    if not fixed:
        return [line(headers), "|" + "---|" * len(headers), *map(line, body)]
    rows = [headers, *body]
    widths = [max(map(len, column)) for column in zip(*rows, strict=True)]

    def align(row):
        return "  ".join(value.ljust(width) for value, width in zip(row, widths)).rstrip()

    return [
        "```text",
        align(headers),
        align(["-" * width for width in widths]),
        *map(align, body),
        "```",
    ]


def render(host, trials, fixed=False):
    cpu = re.sub(r"\s+\d+-Core Processor$", "", host["cpu"])
    gpu = host["gpu"]
    rows = [
        "# Video playback on a 4K display",
        "",
        "| System | Configuration |",
        "|---|---|",
        line(["OS", host["os"]]),
        line(["CPU", cpu]),
        line(
            [
                "GPU",
                f"{gpu.get('model', 'unavailable')} · driver {gpu.get('driver', 'unavailable')}",
            ]
        ),
    ]
    labels = {3840: "4K", 2560: "2K (QHD)", 1920: "1080p", 1280: "720p"}
    for width, label in labels.items():
        by_terminal = {}
        for trial in trials:
            if trial["width"] == width:
                by_terminal.setdefault(trial["terminal"], {})[trial["profile"]] = trial
        if not by_terminal:
            continue
        rows.extend(["", f"## {label} · {width}×{width * 9 // 16}", ""])
        headers = [
            "Terminal",
            "Uncapped FPS",
            "½ CPU FPS",
            "HW decode FPS",
            "CPU % (SW / ½ / HW)",
            "GPU % (SW / ½ / HW)",
            "p95 ms (SW / ½ / HW)",
            "Notes",
        ]
        if fixed:
            headers = [
                "Terminal",
                "Uncap FPS",
                "½ CPU FPS",
                "HW FPS",
                "CPU% SW/½/HW",
                "GPU% SW/½/HW",
                "p95 ms SW/½/HW",
                "Notes",
            ]
        body = [comparison(name, profiles) for name, profiles in by_terminal.items()]
        rows.extend(table(headers, body, fixed))
        rows.extend(["", "### Measurements", ""])
        headers = ["Terminal", "Mode", "FPS", "CPU %", "GPU %", "First ms"]
        body = []
        for terminal, profiles in by_terminal.items():
            for key in MODES:
                if key not in profiles:
                    continue
                trial = profiles[key]
                m = trial.get("metrics")
                measurements = (
                    [number(m["cpu"]["scope"]), number(m["gpu"]["gpu"]), number(m["first_ms"], 0)]
                    if m
                    else ["—"] * 3
                )
                body.append([terminal, mode(trial), fps(trial), *measurements])
        rows.extend(table(headers, body, fixed))
    return "\n".join(rows) + "\n"


def write_report(directory, host, trials):
    summary = directory / "summary.json"
    summary.write_text(json.dumps({"system": host, "trials": trials}, indent=2))
    (directory / "report.md").write_text(render(host, trials))
    (directory / "report-fixed.md").write_text(render(host, trials, fixed=True))
