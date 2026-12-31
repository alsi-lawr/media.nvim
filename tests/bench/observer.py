"""One scanline per observation on a private 24-bit X11 display."""

import ctypes as c
import itertools
import os
import re


def decode(bits):
    if len(bits) != 20 or any(bit not in (0, 1) for bit in bits):
        return None
    if bits[:2] != [1, 0] or bits[-2:] != [0, 1]:
        return None
    if any(a + b != 1 for a, b in zip(bits[2:10], bits[10:18])):
        return None
    n = sum(v << i for i, v in enumerate(bits[2:10]))
    return n if n < 240 else None


def submitted(row):
    # The first block continues the white run at the end of the previous row.
    color = 1
    cells = []
    if not isinstance(row, str):
        return None
    for part in row.split("\x1b["):
        if "m" in part:
            sgr, part = part.split("m", 1)
            if not re.fullmatch(r"38;2;\d+;\d+;\d+;48;2;\d+;\d+;\d+", sgr):
                return None
            color = int(int(sgr.split(";")[-1]) > 128)
        if part.strip("▀"):
            return None
        cells.extend([color] * len(part))
    return decode(cells[3::6]) if len(cells) == 120 else None


class Image(c.Structure):
    _fields_ = [(key, c.c_int) for key in ("w", "h", "offset", "fmt")] + [("data", c.c_void_p)]


class Screen:
    def __init__(self):
        self.x = c.CDLL(os.getenv("MEDIA_X11", "libX11.so.6"))
        self.x.XOpenDisplay.restype = c.c_void_p
        self.display = c.c_void_p(self.x.XOpenDisplay(None))
        assert self.display
        self.x.XDefaultRootWindow.restype = c.c_ulong
        self.root = c.c_ulong(self.x.XDefaultRootWindow(self.display))
        self.desktop = (
            self.x.XDisplayWidth(self.display, 0),
            self.x.XDisplayHeight(self.display, 0),
        )
        if self.desktop != (3840, 2160):
            raise ValueError("expected a 3840x2160 X11 root")
        self.x.XGetImage.restype = c.POINTER(Image)

    def close(self):
        self.x.XCloseDisplay(self.display)

    def pixels(self, x, y, width, height, rgb=False):
        image = self.x.XGetImage(self.display, self.root, x, y, width, height, c.c_ulong(-1), 2)
        assert image
        data = c.string_at(image.contents.data, width * height * 4)
        self.x.XDestroyImage(image)
        if rgb:
            return [(data[i + 2], data[i + 1], data[i]) for i in range(0, len(data), 4)]
        return data[1::4]  # green channel, 32-bit storage on x86_64 Xvfb

    def calibrate(self):
        # Ten white runs of six cells against alternating black runs.
        def spans(buf, minimum):
            return [
                (m.start(), m.end())
                for m in re.finditer(b"[\x98-\xff]+", buf)
                if m.end() - m.start() >= minimum
            ]

        for y in (360, 240, 140):
            runs = spans(self.pixels(0, y, self.desktop[0], 1), 32)
            if len(runs) == 10:
                break
        assert len(runs) == 10, runs
        start = runs[0][0]
        w = (runs[-1][1] - start) / 114
        assert all(
            abs(a - start - i * w * 12) < 4 and abs(b - a - 6 * w) < 4
            for i, (a, b) in enumerate(runs)
        ), runs
        top, bottom = max(
            spans(self.pixels(start + int(3 * w), 0, 1, self.desktop[1]), 120),
            key=lambda r: r[1] - r[0],
        )
        h = (bottom - top) / 34
        # The last cell has a white sentinel, separate from the ten stripes.
        width, height = round(w) * 120, round(h) * 34
        if start + width > self.desktop[0] or top + height > self.desktop[1]:
            raise ValueError("viewport exceeds display")
        if (
            abs(h - round(h)) > 0.2
            or self.pixels(start + width - round(w / 2), top + height - round(h / 2), 1, 1)[0] < 150
        ):
            raise ValueError("missing lower right calibration cell")
        self.y = round(top + h * 1.65)
        self.xs = [round(start + (i * 6 + 3) * w) for i in range(20)]
        assert self.bits() == [1, 0] * 10
        return {
            "desktop": self.desktop,
            "pixels": [width, height],
            "x": start,
            "y": top,
            "cell": [round(w, 2), round(h, 2)],
            "row": self.y,
        }

    def palette(self, geometry):
        # Capture vertical runs too, as chrome can move after the TUI starts.
        h = geometry["cell"][1]
        top = round(geometry["y"] + 3 * h)
        colors = self.pixels(self.xs[5], top, 1, round(4 * h), True)
        return [(rgb, len(list(run))) for rgb, run in itertools.groupby(colors)]

    def bits(self):
        line = self.pixels(0, self.y, self.xs[-1] + 1, 1)
        return [1 if line[x] > 160 else 0 if line[x] < 90 else -1 for x in self.xs]

    def sample(self):
        return decode(self.bits())
