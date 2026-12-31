"""Build and measure the live playback matrix, retaining each attempt."""

import argparse
import json
import os
import subprocess as sp
import sys
from pathlib import Path
from tempfile import mkdtemp

from markdown import system, write_report
from metrics import summarize

PROFILES = {"SW": ("max", "software"), "Half": ("50", "software"), "HW": ("max", "hardware")}
WIDTHS = (3840, 2560, 1920, 1280)


def inventory():
    text = sp.check_output(["tests/bin/media-term", "--list"], text=True)
    return [line.split()[0] for line in text.splitlines()]


def measure(folder, terminal, profile, override=False, late=False):
    quota, mode = PROFILES[profile]
    name = f"{terminal}-{profile}" + ("-compatible" if override else "")
    if late:
        name += "-late"
    trial = {"terminal": terminal, "profile": profile, "width": int(folder.name), "path": name}
    command = [
        sys.executable,
        "-B",
        "tests/bench/matrix.py",
        folder / "marked.mp4",
        folder / name,
        terminal,
        quota,
        "--mode",
        mode,
    ]
    if late:
        command += ["--late"]
    if override:
        command += ["--terminfo", "xterm-256color"]
    with (folder / f"{name}.log").open("w") as log:
        try:
            sp.run(command, stdout=log, stderr=sp.STDOUT, check=True)
            trial["metrics"] = summarize(json.loads((folder / name / "result.json").read_text()))
        except (sp.CalledProcessError, OSError, ValueError, KeyError) as exc:
            print(exc, file=log)
            trial["failure"] = f"see {name}.log"
    return trial


def playback(folder, terminal, profile):
    standard = measure(folder, terminal, profile)
    if terminal != "contour" or standard.get("metrics", {}).get("fps") is not None:
        return standard
    # Some Contour installations start Neovim with TERM=vt100.
    retry = measure(folder, terminal, profile, override=True)
    retry["default"] = standard
    return retry


def retry_insufficient(folder, trial):
    if "retry" in trial or "initial" in trial:
        return trial
    if "failure" in trial:
        original = folder / trial["path"]
        if not (original / "painted").exists() or (original / "play").exists():
            return trial
    elif trial["metrics"]["fps"] is not None:
        return trial
    print(folder.name, trial["path"], "retry with 5 s warm-up", flush=True)
    late = measure(
        folder, trial["terminal"], trial["profile"], override="default" in trial, late=True
    )
    return choose_attempt(trial, late)


def choose_attempt(trial, late):
    # When both lack FPS, keep the first trial with a visible frame.
    before = trial.get("metrics", {})
    after = late.get("metrics", {})
    if "failure" in late or (after.get("fps") is None and before.get("first_ms") is not None):
        trial["retry"] = late
        return trial
    late["initial"] = trial
    return late


def publish(run, host, trials):
    write_report(run, host, trials)
    for name in ["report.md", "report-fixed.md"]:
        temp = run / ("." + name)
        temp.write_text((run / name).read_text())
        temp.replace(run.parent / name)


def refresh(run, credit, retry=False):
    saved = json.loads((run / "summary.json").read_text())
    if credit:
        saved["system"]["credit"] = credit

    def update(folder, attempt):
        if "failure" not in attempt:
            path = folder / attempt["path"] / "result.json"
            attempt["metrics"] = summarize(json.loads(path.read_text()))
        for key in ("default", "initial", "retry"):
            if key in attempt:
                update(folder, attempt[key])

    for index, trial in enumerate(saved["trials"]):
        folder = run / str(trial["width"])
        update(folder, trial)
        if "retry" in trial:
            saved["trials"][index] = choose_attempt(trial, trial.pop("retry"))
        elif retry and "initial" not in trial:
            saved["trials"][index] = retry_insufficient(folder, trial)
            if "initial" in saved["trials"][index] or "retry" in trial:
                publish(run, saved["system"], saved["trials"])
    publish(run, saved["system"], saved["trials"])
    print("Report:", run.parent / "report.md")


def run_matrix(out, terminals, profiles, widths, source, start, credit=None):
    out.mkdir(parents=True, exist_ok=True)
    run = Path(mkdtemp(prefix="run-", dir=out))
    host = system()
    host["source"] = "Synthetic pattern" if source is None else f"Local UHD video from {start:g} s"
    if credit:
        host["credit"] = credit
    print("Raw data:", run, flush=True)
    trials = []
    for width in widths:
        folder = run / str(width)
        folder.mkdir()
        sp.run(
            [
                "tests/bench/marked.sh",
                folder / "marked.mp4",
                source or "--synthetic",
                str(width),
                str(start),
            ],
            check=True,
        )
        for terminal in terminals:
            for profile in profiles:
                trial = retry_insufficient(folder, playback(folder, terminal, profile))
                trials.append(trial)
                print(width, terminal, profile, trial.get("failure", "complete"), flush=True)
                publish(run, host, trials)
    print("Report:", out / "report.md")
    return int(any("failure" in t for t in trials))


def main():
    terminals = inventory()
    parser = argparse.ArgumentParser(description=__doc__)
    clip = parser.add_mutually_exclusive_group(required=True)
    clip.add_argument(
        "--input", type=Path, help="native SDR 3840×2160 video, eight seconds or longer"
    )
    clip.add_argument("--synthetic", action="store_true", help="use an offline pattern")
    clip.add_argument("--report", type=Path, help="regenerate a saved run without playback")
    parser.add_argument("--credit", help="optional source credit in run metadata")
    parser.add_argument(
        "--retry-insufficient",
        action="store_true",
        help="retry missing observations from an older run",
    )
    parser.add_argument("--start", type=float, default=0, help="first source second")
    parser.add_argument("--output", type=Path, default=Path("target/benchmark-4k"))
    parser.add_argument("--terminal", choices=terminals, action="append")
    parser.add_argument("--profile", choices=PROFILES, action="append")
    parser.add_argument("--width", type=int, choices=WIDTHS, action="append")
    args = parser.parse_args()
    if args.report and not args.retry_insufficient:
        return refresh(args.report.resolve(), args.credit)
    if args.retry_insufficient and not args.report:
        parser.error("--retry-insufficient requires --report")
    if args.start < 0 or (args.synthetic and args.start):
        parser.error("--start needs a video and a nonnegative time")
    sp.run(["cargo", "build", "--locked", "--release", "--bin", "media-nvim"], check=True)
    target = Path(os.getenv("CARGO_TARGET_DIR", "target"))
    os.environ["MEDIA_HELPER"] = str((target / "release/media-nvim").resolve())
    if args.report:
        return refresh(args.report.resolve(), args.credit, retry=True)
    return run_matrix(
        args.output.resolve(),
        dict.fromkeys(args.terminal or terminals),
        dict.fromkeys(args.profile or PROFILES),
        dict.fromkeys(args.width or WIDTHS),
        args.input.resolve() if args.input else None,
        args.start,
        args.credit,
    )


if __name__ == "__main__":
    sys.exit(main())
