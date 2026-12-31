"""Screen observer, accounting and runner failure paths."""

import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import benchmark
from metrics import decoder, gpu_usage, timing, utilization
from observer import decode, submitted


def marker(number):
    bits = [(number >> i) & 1 for i in range(8)]
    return [1, 0, *bits, *(1 - bit for bit in bits), 0, 1]


class MarkerTest(unittest.TestCase):
    def test_rejects_truncated_ambiguous_and_damaged_ids(self):
        for n in range(240):
            bits = marker(n)
            self.assertEqual(decode(bits), n)
            self.assertIsNone(decode(bits[:17] + bits[-2:]))
            self.assertIsNone(decode(bits[:-2] + [0, 0, 1]))
            for i in range(len(bits)):
                broken = bits.copy()
                broken[i] ^= 1
                self.assertIsNone(decode(broken))
        bits = marker(23)
        bits[2], bits[10] = -1, 2
        self.assertIsNone(decode(bits))
        self.assertIsNone(decode(marker(240)))

    def test_submitted_row(self):
        def run(bit):
            rgb = ";".join([str(255 * bit)] * 3)
            return f"\x1b[38;2;{rgb};48;2;{rgb}m" + "▀" * 6

        row = "".join(map(run, marker(137)))
        self.assertEqual(submitted(row), 137)
        for bad in [row[:-1], row + "▀", row.replace("255", "x", 1), row.replace("▀", " ", 1)]:
            self.assertIsNone(submitted(bad))


class MetricsTest(unittest.TestCase):
    def test_window_excludes_first_id_repeats_reversals_and_end(self):
        samples = [(0.4, 10), (0.58, 14), (0.7, 11)]
        samples += [(1 + n / 100, 11) for n in range(30)]
        samples += [(1.30, 12), (1.31, 12), (1.32, 11), (1.33, 13), (1.34, 99)]
        samples += [(1 + n / 100, 13) for n in range(35, 100)]
        samples.append((2, 14))
        sent = [(0.6, 11), (1.25, 12), (1.3, 13), (1.9, 14)]
        result = timing(samples, sent, 0.5, 1, 2)
        self.assertAlmostEqual(result["first_ms"], 200)
        self.assertEqual(result["updates"], 2)
        self.assertEqual(result["fps"], 2)
        self.assertEqual(result["invalid"], 1)
        self.assertIn("1 reversed", result["issues"])
        self.assertAlmostEqual(result["p50_ms"], 30)

    def test_invalid_evidence_is_not_zero_fps(self):
        sent = [(0, 11), (1, 12)]
        for samples in [[], [(1.1, 11), (1.5, 12)], [(0, 11), (1.1, None), (1.2, 12)]]:
            result = timing(samples, sent, 0, 1, 2)
            self.assertIsNone(result["fps"])
            self.assertIn("insufficient", result["issues"])
            self.assertIn("sampling gap", result["issues"])

    def test_cpu_is_per_logical_cpu(self):
        start = {
            "t": 3,
            "scope": 4,
            "cpu": {"2": 1, "4": 0},
            "outside": {"observer": 0.1, "Xvfb": 0.2, "weston": 0.1},
        }
        end = {
            "t": 5,
            "scope": 9,
            "cpu": {"2": 4.5, "4": 0.5},
            "outside": {"observer": 0.2, "Xvfb": 0.3, "weston": 0.6},
        }
        result = utilization(start, end, {"terminal": [2, 4]})
        self.assertEqual(result["scope"], 250)
        self.assertEqual(result["terminal"], 200)
        self.assertAlmostEqual(result["observer"], 5)
        self.assertAlmostEqual(result["display"], 30)

    def test_empty_gpu_and_decoder_readings(self):
        self.assertIsNone(gpu_usage([], 2, 3)["gpu"])
        samples = [
            {"t": 2, "gpu": 0, "decoder": None},
            {"t": 2.5, "gpu": 20, "decoder": 2},
            {"t": 3, "gpu": 90, "decoder": 70},
        ]
        self.assertEqual(gpu_usage(samples, 2, 3), {"samples": 2, "gpu": 10, "decoder": None})
        self.assertEqual(decoder("auto-copy", ["no"]), "fallback")
        self.assertEqual(decoder("no", ["no"]), "software")
        self.assertEqual(decoder("auto-copy", ["nvdec-copy"]), "nvdec-copy")
        self.assertEqual(decoder("auto-copy", [None]), "unknown")
        self.assertIn("mixed", decoder("auto-copy", ["no", "nvdec-copy", None]))


class RunnerTest(unittest.TestCase):
    def test_failure_rows_retry_and_reuse(self):
        def fail_trial(command, **_):
            if command[0] != "tests/bench/marked.sh":
                raise subprocess.CalledProcessError(1, command)

        machine = {
            "os": "Linux",
            "cpu": "test",
            "gpu": {},
            "versions": "test",
            "cores": 2,
            "logical": 4,
        }
        with (
            TemporaryDirectory() as tmp,
            patch.object(benchmark, "system", return_value=machine),
            patch.object(benchmark.sp, "run", side_effect=fail_trial),
        ):
            out = Path(tmp)
            for _ in range(2):
                self.assertEqual(
                    benchmark.run_matrix(
                        out, ["contour", "st"], ["SW", "Half", "HW"], benchmark.WIDTHS, None, 0
                    ),
                    1,
                )
            self.assertEqual(len(list(out.glob("run-*"))), 2)
            for run in out.glob("run-*"):
                saved = json.loads((run / "summary.json").read_text())
                self.assertEqual(len(saved["trials"]), 24)
                self.assertIn("failure", saved["trials"][0]["default"])
                text = (run / "report.md").read_text()
                self.assertEqual(
                    text.count("| Terminal | Mode | FPS | CPU % | GPU % | First ms |"), 4
                )
                self.assertEqual(text.count("Failed"), 24)
                self.assertEqual(text.count("| Terminal | Uncapped FPS |"), 4)
                for label in ("Uncapped", "½ CPU", "HW"):
                    self.assertEqual(text.count(f"| st | {label} |"), 4)
                self.assertEqual(text.count("| OS |"), 1)
                self.assertNotIn("logical", text)
                self.assertTrue(text.rstrip().endswith("|"))
                self.assertEqual(list(run.glob("*.md")), [run / "report.md"])
                self.assertEqual(list(out.glob("*.md")), [out / "README.md"])
                (out / "README.md").unlink()
                benchmark.refresh(run, "stock")
                self.assertEqual((out / "README.md").read_text(), text)
                self.assertEqual((run / "report.md").read_text(), text)

    def test_refresh_preserves_unrelated_readme(self):
        with TemporaryDirectory() as tmp:
            run = Path(tmp) / "run-test"
            run.mkdir()
            readme = run.parent / "README.md"
            readme.write_text("# Project\n")
            saved = {"system": {"os": "Linux", "cpu": "test", "gpu": {}}, "trials": []}
            (run / "summary.json").write_text(json.dumps(saved))
            with self.assertRaises(FileExistsError):
                benchmark.refresh(run, None)
            self.assertEqual(readme.read_text(), "# Project\n")

    def test_late_retry_after_calibration_timeout(self):
        original = {"terminal": "st", "path": "st-Half", "profile": "Half", "failure": "timeout"}
        late = {"metrics": {"fps": 1}}
        with (
            TemporaryDirectory() as tmp,
            patch.object(benchmark, "measure", return_value=late) as measure,
        ):
            folder = Path(tmp)
            trial = folder / original["path"]
            trial.mkdir()
            self.assertIs(benchmark.retry_insufficient(folder, original), original)
            measure.assert_not_called()
            (trial / "painted").touch()
            result = benchmark.retry_insufficient(folder, original)
            self.assertIs(result["initial"], original)
            self.assertIs(benchmark.retry_insufficient(folder, result), result)
            measure.assert_called_once()

    def test_no_baseline_retains_first_visible_time(self):
        blank = {"metrics": {"fps": None, "first_ms": None}}
        delayed = {"metrics": {"fps": None, "first_ms": 5100}}
        result = benchmark.choose_attempt(blank, delayed)
        self.assertIs(result["initial"], blank)
        self.assertEqual(result["metrics"]["first_ms"], 5100)
        self.assertIsNone(result["metrics"]["fps"])

    def test_late_attempt_only_replaces_insufficient_evidence(self):
        def trial(fps):
            return {"terminal": "st", "path": "st-Half", "profile": "Half", "metrics": {"fps": fps}}

        folder = Path("3840")
        valid = trial(0)
        missing = trial(None)
        with patch.object(benchmark, "measure", return_value=valid) as measure:
            self.assertIs(benchmark.retry_insufficient(folder, valid), valid)
            measure.assert_not_called()
            selected = benchmark.retry_insufficient(folder, missing)
            self.assertIs(selected["initial"], missing)
            self.assertEqual(selected["metrics"]["fps"], 0)
            self.assertIs(benchmark.retry_insufficient(folder, selected), selected)
            measure.assert_called_once_with(folder, "st", "Half", override=False, late=True)
        with patch.object(benchmark, "measure", return_value={"failure": "timeout"}) as measure:
            selected = benchmark.retry_insufficient(folder, missing)
            self.assertIs(selected, missing)
            self.assertEqual(selected["retry"]["failure"], "timeout")
            self.assertIs(benchmark.retry_insufficient(folder, selected), selected)
            measure.assert_called_once()


if __name__ == "__main__":
    unittest.main()
