"""Print comparable measurements from one or more run.py output directories."""

import json
import sys
from pathlib import Path
from statistics import mean, median


def report(folder):
    r = json.loads((Path(folder) / "result.json").read_text())
    events = r["events"]
    frames = r["frames"]
    keys = r["keys"]
    start = next(t for t, k, _ in events if k == "video")
    control = [(t, d) for t, k, d in events if k == "control" and t > start]
    pause = next(t for t, d in control if d.get("paused"))
    ready = next(d for t, d in control if d["event"] == "ready")
    assert (
        ready["cols"],
        ready["rows"],
        ready["hwdec"],
        ready["renderer"],
        ready["audio"],
    ) == (80, 24, "no", "sw", "pulse")
    assert ready["fps"] == int(r["rate"])
    assert [d for _, k, d in events if k == "exit"] == [0, 0]
    assert not [d for _, k, d in events if k == "error"]
    assert r["still"] == [0xFF0000, 0x0000FF] and r["resized"] == [0xFFFFFF, 0xFFFFFF]
    stats = json.loads([d for _, k, d in events if k == "stderr" and d][-1])
    assert all(stats[f"{name}_workers"] == "1" for name in ["audio", "video", "scaler"])
    (a, before, mem1), (b, after, mem2) = r["stats"]
    elapsed = b - a
    cpu = (after["usage_usec"] - before["usage_usec"]) / 1e6
    submissions = next(d for _, k, d in events if k == "closed")
    steady = [n for t, n, _, _ in frames if a <= t < b]
    assert steady == sorted(set(steady))
    skipped = steady[-1] - steady[0] + 1 - len(steady)
    sent = [us for t, us in submissions if a <= t < b]
    pulses = r["pulses"]
    assert len(pulses) == 9, pulses
    offsets, missed = [], 0
    for i, p in enumerate(pulses):
        flashes = [
            (t, short)
            for t, n, long, short in frames
            if long and 30 * i <= n < 30 * i + 4 and abs(t - p) < 0.3
        ]
        if not any(short for _, short in flashes):
            missed += 1
        offsets.append(round(1000 * (flashes[0][0] - p)) if flashes else None)
    seek = [
        next((n for t, n, _, _ in frames if keys[k] < t < keys[k] + 0.3), None)
        for k in ["back", "forward"]
    ]
    held = [n for t, n, _, _ in frames if keys["pause"] + 0.2 < t < keys["back"]]
    # The source runs at 30 fps even when the presentation rate is lower.
    expected = ready["duration"] * 30 / 100
    previous = max((t, n) for t, n, _, _ in frames if t < keys["back"])[1]
    assert not held and all(n is not None for n in seek), (held, seek)
    assert seek[0] < previous and seek[0] < seek[1], (previous, seek)
    assert abs(seek[1] - seek[0] - expected) <= 1, (expected, seek)
    assert abs(seek[1] - previous) <= 2, (previous, seek)
    settled = max(
        (t for t, n, _, _ in frames if keys["pause"] < t < keys["back"]),
        default=keys["pause"],
    )
    seek_ms = [
        round((next(t for t, _, _, _ in frames if t > keys[k]) - keys[k]) * 1000)
        for k in ["back", "forward"]
    ]
    print(
        "pause settled, seek delays ms",
        round((settled - keys["pause"]) * 1000),
        seek_ms,
    )
    stopped = max(t for t, k, d in events if k == "exit")
    print(r["term"], r["quota"], r["rate"], r["limit"], r["cell"])
    print(
        "elapsed s, cpu s, cpu %, memory MiB start/end/peak",
        round(elapsed, 3),
        round(cpu, 3),
        round(cpu / elapsed * 100, 1),
        [round(m / 2**20, 1) for m in (mem1, mem2, r["peak"])],
    )
    print(
        "submit/s, visible/s, visible, skipped, mean channel us",
        round(len(sent) / elapsed, 2),
        round(len(steady) / elapsed, 2),
        len(steady),
        skipped,
        round(mean(sent)),
    )
    print(
        "first, pause, shutdown ms, seek IDs",
        round((frames[0][0] - start) * 1000),
        round((pause - keys["pause"]) * 1000),
        round((stopped - keys["close"]) * 1000),
        seek,
    )
    print(
        "offset ms, median, missed short, missed long",
        offsets,
        median(t for t in offsets if t is not None),
        missed,
        offsets.count(None),
    )
    print(
        "updates, replacements, drawings, conversion ms, render ms",
        stats["updates"],
        stats["replaced"],
        stats["frames"],
        round(stats["conversion_us"] / 1000, 1),
        round(stats["render_us"] / 1000),
    )


for folder in sys.argv[1:]:
    report(folder)
