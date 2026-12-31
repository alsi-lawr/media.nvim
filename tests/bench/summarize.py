"""TSV summary for the 4K matrix, one row per completed run."""

import itertools
import json
import sys
from pathlib import Path


def metrics(folder):
    data = json.loads((folder / "result.json").read_text())
    begin, end = data["begin"], data["end"]
    seconds = end["t"] - begin["t"]
    pids = data["pids"]
    cpu = {pid: end["cpu"][pid] - val for pid, val in begin["cpu"].items() if pid in end["cpu"]}

    def cost(names):
        return sum(v for p, v in cpu.items() if pids[p] in names)

    samples = data["samples"]
    sent = [v for t, v in data["sent"] if begin["t"] <= t < end["t"]]
    assert sent and None not in sent
    threads = {v for names in data.get("threads", {}).values() for v in names}
    gl = "zink" if "zink" in data.get("gl", "") else "llvmpipe" if "llvmpipe-0" in threads else "-"
    row = {
        "run": folder.name,
        "limit": "max" if data["limit"][0] == "max" else "50",
        "cell": "×".join(f"{v:g}" for v in data.get("geometry", {}).get("cell", [])),
        "GL": gl,
        "decode": ",".join(sorted(set(data.get("decoder", [])))),
        "seconds": seconds,
        "cpu": end["scope"] - begin["scope"],
        "helper": cost(["media-nvim"]),
        "nvim": cost(["nvim"]),
        "terminal": sum(v for p, v in cpu.items() if p in data.get("threads", {})),
        "python": cost(["python3"]),
        "throttles": end["throttled"] - begin["throttled"],
        "sent": len(sent) / seconds,
        "distinct": len(set(sent)),
        "submit_gap": max(sent) - min(sent) + 1 - len(set(sent)),
    }
    for key, value in end["outside"].items():
        row[key] = value - begin["outside"][key]
    if samples:
        visible = [v for t, v in samples if v is not None]
        ids = set(visible)
        row.update(
            reads=len(samples),
            bad=len(samples) - len(visible),
            gap_ms=1000 * max(b[0] - a[0] for a, b in itertools.pairwise(samples)),
            count=len(ids),
        )
        # Keep the raw readings, but don't infer cadence from mostly unreadable screens.
        if len(visible) > len(samples) / 2:
            sent_span = {v for t, v in data["sent"] if v is not None and min(ids) <= v <= max(ids)}
            row.update(
                visible=len(ids) / seconds,
                gap=max(ids) - min(ids) + 1 - len(ids),
                unseen=len(sent_span - ids),
                unexpected=len(ids - sent_span),
                backwards=sum(y < x for x, y in itertools.pairwise(visible)),
            )
    return row


rows = [metrics(p) for p in map(Path, sys.argv[1:]) if not (p / "palette.json").exists()]
fields = dict.fromkeys(key for row in rows for key in row)
print(*fields, sep="\t")
for row in rows:
    print(
        *(round(v, 3) if isinstance(v, float) else v for v in (row.get(k, "-") for k in fields)),
        sep="\t",
    )
