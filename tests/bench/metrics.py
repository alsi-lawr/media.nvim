"""Reduce measurements without treating a submitted frame as a displayed one."""

from itertools import pairwise
from math import ceil
from statistics import mean, median


def decoder(requested, states):
    if not states:
        return "unknown"
    selected = {state or "unknown" for state in states}
    if len(selected) > 1:
        return "mixed " + "/".join(sorted(selected))
    active = selected.pop()
    if active == "no":
        return "fallback" if requested == "auto-copy" else "software"
    return active


def timing(samples, sent, opened, start, end):
    # A valid-looking bit pattern in a damaged display can still be spurious.
    earliest = {}
    for t, value in sent:
        if opened <= t < end and value is not None:
            earliest.setdefault(value, t)
    observed = [
        (t, v if v in earliest and earliest[v] <= t else None)
        for t, v in samples
        if opened <= t < end
    ]
    first = next((t for t, v in observed if v is not None), None)
    steady = [(t, v) for t, v in observed if t >= start]
    prior = max((v for t, v in observed if t < start and v is not None), default=None)
    latest = prior
    updates = []
    reversals = 0
    for t, value in steady:
        if value is None:
            continue
        if latest is None:
            latest = value
        elif value > latest:
            updates.append(t)
            latest = value
        elif value < latest:
            reversals += 1
    intervals = [1000 * (b - a) for a, b in pairwise(updates)]
    times = [start, *(t for t, _ in steady), end]
    gap = max(b - a for a, b in pairwise(times))
    invalid = sum(v is None for _, v in steady)
    issues = []
    if prior is None:
        issues.append("no baseline")
    if invalid:
        issues.append(f"{invalid} invalid")
    if reversals:
        issues.append(f"{reversals} reversed")
    if gap > 1 / 30:
        issues.append("sampling gap")
    reliable = prior is not None and invalid * 2 < len(steady) and len(steady) >= 30 * (end - start)
    if not reliable:
        issues.append("insufficient")
    return {
        "first_ms": None if first is None else 1000 * (first - opened),
        "updates": len(updates),
        "reads": len(steady),
        "invalid": invalid,
        "max_gap_ms": 1000 * gap,
        "issues": issues,
        "fps": len(updates) / (end - start) if reliable else None,
        "p50_ms": median(intervals) if reliable and intervals else None,
        "p95_ms": sorted(intervals)[ceil(len(intervals) * 0.95) - 1]
        if reliable and intervals
        else None,
    }


def utilization(begin, end, roles):
    scale = 100 / (end["t"] - begin["t"])
    values = {"scope": (end["scope"] - begin["scope"]) * scale}
    for role, members in roles.items():
        values[role] = sum(end["cpu"][str(pid)] - begin["cpu"][str(pid)] for pid in members) * scale
    outside = {k: (v - begin["outside"][k]) * scale for k, v in end["outside"].items()}
    values["observer"] = outside.pop("observer")
    values["display"] = sum(outside.values())
    return values


def gpu_usage(samples, start, end):
    points = [r for r in samples if start <= r["t"] < end]
    result = {"samples": len(points)}
    for key in ("gpu", "decoder"):
        readings = [p[key] for p in points if p[key] is not None]
        result[key] = mean(readings) if readings and len(readings) == len(points) else None
    return result


def summarize(data):
    begin, end = data["begin"], data["end"]
    start, stop = begin["t"], end["t"]
    result = timing(data["samples"], data["sent"], data["open"], start, stop)
    issues = result["issues"]
    if any(len(mask) != data["online"] for mask in data["affinity"].values()):
        issues.append("restricted affinity")
    for limit in data["limits"][1:]:
        if limit and limit[0] != "max":
            issues.append(f"inherited {int(limit[0]) / int(limit[1]):g} CPUs")
    states = [d for t, d in data.get("decoder", []) if start <= t < stop]
    requested = data.get("ready", {}).get("hwdec_requested")
    active = decoder(requested, states)
    if requested != ("auto-copy" if data["mode"] == "hardware" else "no"):
        issues.append("unexpected decoder request")
    if "unknown" in active or "mixed" in active or active == "fallback":
        issues.append("decoder " + active)
    names = {n for names in data["threads"].values() for n in names}
    gl = (
        "zink"
        if "zink" in data.get("gl", "")
        else "llvmpipe"
        if "llvmpipe-0" in names
        else "unconfirmed"
    )
    gpu = gpu_usage(data["telemetry"], start, stop)
    gpu["window_ms"] = sorted(
        {
            r["decoder_window_us"] / 1000
            for r in data["telemetry"]
            if r.get("decoder_window_us") and start <= r["t"] < stop
        }
    )
    malformed = sum(start <= t < stop and value is None for t, value in data["sent"])
    if malformed:
        issues.append(f"{malformed} malformed submissions")
    for key in ("gpu", "decoder"):
        if gpu[key] is None:
            issues.append(f"{key} utilization unavailable")
    if gpu["samples"] < 7:
        issues.append("sparse GPU data")
    return dict(
        result,
        seconds=stop - start,
        geometry=data.get("geometry"),
        gl=gl,
        active=active,
        cpu=utilization(begin, end, data["roles"]),
        gpu=gpu,
        sent=sum(start <= t < stop and v is not None for t, v in data["sent"]),
    )
