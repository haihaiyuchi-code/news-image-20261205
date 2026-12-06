#!/usr/bin/env python3
"""World news of Saturday 5 December 2026, drawn as one 1024x1024 PNG.

Pure Python standard library. A small raster class paints the page
(newspaper masthead, six dated stories, source line) and a hand-rolled
PNG writer (zlib + struct) serialises it. No network, no clock, no
randomness, so two runs write byte-identical files.

Stories were checked against at least two independent news sources
each before being written into the STORIES table below.
"""

import math
import os
import struct
import zlib

PAGE_W = 1024
PAGE_H = 1024

# ------------------------------------------------------------------
# 5x7 bitmap font. Each glyph is seven strings of five bits; "1" is ink.
# Uppercase, digits and the punctuation this page needs.
# ------------------------------------------------------------------
GLYPHS = {
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "D": ("11110", "10001", "10001", "10001", "10001", "10001", "11110"),
    "E": ("11111", "10000", "10000", "11110", "10000", "10000", "11111"),
    "F": ("11111", "10000", "10000", "11110", "10000", "10000", "10000"),
    "G": ("01110", "10001", "10000", "10111", "10001", "10001", "01111"),
    "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    "I": ("01110", "00100", "00100", "00100", "00100", "00100", "01110"),
    "J": ("00111", "00010", "00010", "00010", "00010", "10010", "01100"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "N": ("10001", "11001", "10101", "10011", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "Q": ("01110", "10001", "10001", "10001", "10101", "10010", "01101"),
    "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
    "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
    "U": ("10001", "10001", "10001", "10001", "10001", "10001", "01110"),
    "V": ("10001", "10001", "10001", "10001", "10001", "01010", "00100"),
    "W": ("10001", "10001", "10001", "10101", "10101", "10101", "01010"),
    "X": ("10001", "10001", "01010", "00100", "01010", "10001", "10001"),
    "Y": ("10001", "10001", "01010", "00100", "00100", "00100", "00100"),
    "Z": ("11111", "00001", "00010", "00100", "01000", "10000", "11111"),
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00110", "01000", "10000", "11111"),
    "3": ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("00110", "01000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00010", "01100"),
    " ": ("00000", "00000", "00000", "00000", "00000", "00000", "00000"),
    ".": ("00000", "00000", "00000", "00000", "00000", "01100", "01100"),
    ",": ("00000", "00000", "00000", "00000", "01100", "01100", "01000"),
    "'": ("00100", "00100", "01000", "00000", "00000", "00000", "00000"),
    ":": ("00000", "01100", "01100", "00000", "01100", "01100", "00000"),
    ";": ("00000", "01100", "01100", "00000", "01100", "01100", "01000"),
    "-": ("00000", "00000", "00000", "01110", "00000", "00000", "00000"),
    "/": ("00001", "00010", "00010", "00100", "01000", "01000", "10000"),
    "$": ("00100", "01111", "10100", "01110", "00101", "11110", "00100"),
    "%": ("11001", "11010", "00010", "00100", "01000", "01011", "10011"),
    "(": ("00010", "00100", "01000", "01000", "01000", "00100", "00010"),
    ")": ("01000", "00100", "00010", "00010", "00010", "00100", "01000"),
    "!": ("00100", "00100", "00100", "00100", "00100", "00000", "00100"),
    "?": ("01110", "10001", "00001", "00010", "00100", "00000", "00100"),
}

BLANK_GLYPH = ("00000",) * 7
CELL_W = 6          # glyph advance in bitmap pixels (5 + 1 spacing)
GLYPH_H = 7


def glyph_rows(ch):
    return GLYPHS.get(ch, BLANK_GLYPH)


def measure(text, scale):
    """Pixel width of text drawn at the given scale."""
    if not text:
        return 0
    return len(text) * CELL_W * scale - scale


# ------------------------------------------------------------------
# Raster canvas: an RGB bytearray with simple shape primitives.
# ------------------------------------------------------------------
class Screen:
    def __init__(self, width, height, background):
        self.w = width
        self.h = height
        self.buf = bytearray(width * height * 3)
        self.fill(0, 0, width, height, background)

    def _clip(self, x, y, w, h):
        x0 = max(0, x)
        y0 = max(0, y)
        x1 = min(self.w, x + w)
        y1 = min(self.h, y + h)
        return x0, y0, x1, y1

    def set(self, x, y, rgb):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.buf[i:i + 3] = bytes(rgb)

    def fill(self, x, y, w, h, rgb):
        x0, y0, x1, y1 = self._clip(x, y, w, h)
        if x1 <= x0 or y1 <= y0:
            return
        row = bytes(rgb) * (x1 - x0)
        for yy in range(y0, y1):
            base = (yy * self.w + x0) * 3
            self.buf[base:base + len(row)] = row

    def hline(self, x, y, length, rgb):
        self.fill(x, y, length, 1, rgb)

    def vline(self, x, y, length, rgb):
        self.fill(x, y, 1, length, rgb)

    def disc(self, cx, cy, r, rgb):
        """Filled circle, scanline by scanline."""
        for dy in range(-r, r + 1):
            span = int(math.sqrt(max(0, r * r - dy * dy)))
            self.hline(cx - span, cy + dy, 2 * span + 1, rgb)

    def ring(self, cx, cy, r, rgb, thick=3):
        for dy in range(-r, r + 1):
            span = int(math.sqrt(max(0, r * r - dy * dy)))
            inner = int(math.sqrt(max(0, (r - thick) * (r - thick) - dy * dy))) \
                if abs(dy) < r - thick else 0
            self.hline(cx - span, cy + dy, span - inner, rgb)
            self.hline(cx + inner + 1, cy + dy, span - inner, rgb)

    def poly(self, points, rgb):
        """Scanline fill of a simple polygon."""
        ys = [p[1] for p in points]
        n = len(points)
        for y in range(min(ys), max(ys) + 1):
            hits = []
            for i in range(n):
                x0, y0 = points[i]
                x1, y1 = points[(i + 1) % n]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    hits.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
            hits.sort()
            for k in range(0, len(hits) - 1, 2):
                xa = int(hits[k] + 0.5)
                xb = int(hits[k + 1] + 0.5)
                if xb >= xa:
                    self.hline(xa, y, xb - xa + 1, rgb)

    def burst(self, cx, cy, outer, inner, rgb, spikes=8):
        """A starburst (alternating long/short points)."""
        pts = []
        for i in range(spikes * 2):
            r = outer if i % 2 == 0 else inner
            ang = math.pi * i / spikes - math.pi / 2
            pts.append((int(cx + r * math.cos(ang)),
                        int(cy + r * math.sin(ang))))
        self.poly(pts, rgb)

    def segment(self, x0, y0, x1, y1, rgb, thick=3):
        """A thick straight segment, stamped square by square."""
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        half = thick // 2
        while True:
            self.fill(x0 - half, y0 - half, thick, thick, rgb)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    # -- text ------------------------------------------------------
    def text(self, x, y, s, scale, rgb):
        cx = x
        for ch in s:
            rows = glyph_rows(ch)
            for r in range(GLYPH_H):
                bits = rows[r]
                for c in range(5):
                    if bits[c] == "1":
                        self.fill(cx + c * scale, y + r * scale,
                                  scale, scale, rgb)
            cx += CELL_W * scale
        return cx

    def text_centred(self, centre_x, y, s, scale, rgb):
        self.text(centre_x - measure(s, scale) // 2, y, s, scale, rgb)

    def wrap(self, s, scale, max_w):
        lines = []
        current = ""
        for word in s.split(" "):
            trial = word if not current else current + " " + word
            if measure(trial, scale) <= max_w:
                current = trial
            else:
                if current:
                    lines.append(current)
                current = word
        if current:
            lines.append(current)
        return lines


# ------------------------------------------------------------------
# Palette
# ------------------------------------------------------------------
INK_BLUE = (11, 31, 58)
INK_BLUE_SOFT = (16, 45, 82)
GOLD = (255, 196, 66)
PAPER = (255, 255, 255)
PAPER_ALT = (240, 244, 248)
HEADLINE = (13, 20, 36)
BODY = (52, 68, 92)
RULE = (203, 213, 225)
MIST = (203, 213, 225)
ORANGE = (249, 115, 22)
SKY = (125, 211, 252)
STEEL = (100, 116, 139)
LIGHT = (226, 232, 240)


# ------------------------------------------------------------------
# Icons. Each draws inside a 112x104 box whose top-left is (bx, by);
# the caller has already painted the box in the story's accent colour.
# ------------------------------------------------------------------
def icon_jet(s, bx, by):
    # Fighter jet over the sea, with a small rescue drone boat below.
    s.poly([(bx + 8, by + 46), (bx + 88, by + 36), (bx + 102, by + 43),
            (bx + 88, by + 52), (bx + 8, by + 56)], PAPER)
    s.poly([(bx + 40, by + 40), (bx + 54, by + 16), (bx + 64, by + 38)],
           LIGHT)
    s.poly([(bx + 48, by + 52), (bx + 58, by + 70), (bx + 66, by + 52)],
           LIGHT)
    s.poly([(bx + 10, by + 46), (bx + 4, by + 30), (bx + 16, by + 44)],
           LIGHT)
    for wx in (26, 40, 54, 68):
        s.fill(bx + wx, by + 42, 6, 5, INK_BLUE)
    s.disc(bx + 96, by + 18, 9, GOLD)
    # Sea: two broken wave lines.
    for wx in range(0, 100, 16):
        s.hline(bx + 6 + wx, by + 82, 10, SKY)
        s.hline(bx + 12 + wx, by + 90, 10, SKY)
    # Drone boat: dark hull, white mast.
    s.poly([(bx + 74, by + 74), (bx + 104, by + 74), (bx + 98, by + 82),
            (bx + 80, by + 82)], (15, 23, 42))
    s.vline(bx + 89, by + 64, 10, PAPER)
    s.disc(bx + 89, by + 62, 2, ORANGE)


def icon_flag(s, bx, by):
    # Flag at half-mast: pole, striped flag, gold star below.
    s.vline(bx + 14, by + 10, 84, LIGHT)
    s.disc(bx + 14, by + 8, 4, GOLD)
    # Stripes of the flag, flown halfway down the pole.
    for k in range(6):
        colour = (185, 28, 28) if k % 2 == 0 else PAPER
        s.fill(bx + 18, by + 26 + k * 6, 62, 6, colour)
    s.fill(bx + 18, by + 26, 26, 18, (30, 58, 138))
    s.burst(bx + 31, by + 35, 7, 3, PAPER, spikes=5)
    s.burst(bx + 84, by + 82, 12, 5, GOLD, spikes=5)


def icon_dam(s, bx, by):
    # A dam wall, water below it, a blast star and a missile trail above.
    s.poly([(bx + 14, by + 44), (bx + 98, by + 44), (bx + 90, by + 84),
            (bx + 22, by + 84)], STEEL)
    s.fill(bx + 14, by + 44, 84, 6, LIGHT)
    for wx in (24, 44, 64, 82):
        s.fill(bx + wx, by + 56, 5, 12, (51, 65, 85))
    s.fill(bx + 8, by + 88, 96, 10, (56, 165, 248))
    s.hline(bx + 8, by + 88, 96, SKY)
    s.burst(bx + 56, by + 22, 17, 7, ORANGE)
    s.burst(bx + 56, by + 22, 9, 4, GOLD)
    s.segment(bx + 88, by + 8, bx + 70, by + 20, PAPER, 3)
    s.disc(bx + 90, by + 6, 3, PAPER)


def icon_podium(s, bx, by):
    # A press podium with two microphones and a starred seal.
    s.segment(bx + 40, by + 34, bx + 48, by + 48, (15, 23, 42), 3)
    s.segment(bx + 72, by + 34, bx + 64, by + 48, (15, 23, 42), 3)
    s.disc(bx + 39, by + 32, 5, (15, 23, 42))
    s.disc(bx + 73, by + 32, 5, (15, 23, 42))
    s.poly([(bx + 30, by + 48), (bx + 82, by + 48), (bx + 76, by + 92),
            (bx + 36, by + 92)], LIGHT)
    s.fill(bx + 26, by + 46, 60, 6, PAPER)
    s.fill(bx + 26, by + 90, 60, 6, PAPER)
    s.disc(bx + 56, by + 70, 13, INK_BLUE)
    s.ring(bx + 56, by + 70, 13, GOLD, 2)
    s.burst(bx + 56, by + 70, 8, 3, GOLD, spikes=5)


def icon_drum(s, bx, by):
    # A ballot drum with a marble dropping in and a check mark.
    s.disc(bx + 56, by + 22, 7, PAPER)
    s.disc(bx + 56, by + 22, 3, ORANGE)
    s.disc(bx + 56, by + 36, 3, PAPER)
    s.disc(bx + 56, by + 46, 2, PAPER)
    # Drum body with steel bands.
    s.fill(bx + 26, by + 56, 60, 36, (226, 232, 240))
    s.fill(bx + 22, by + 52, 68, 8, PAPER)
    s.fill(bx + 22, by + 88, 68, 6, (51, 65, 85))
    s.fill(bx + 26, by + 56, 60, 4, (148, 163, 184))
    s.fill(bx + 26, by + 70, 60, 4, (148, 163, 184))
    # Gold star on the drum.
    s.burst(bx + 56, by + 82, 9, 4, GOLD, spikes=5)
    # Check mark beside the drum.
    s.segment(bx + 88, by + 66, bx + 94, by + 74, (34, 197, 94), 4)
    s.segment(bx + 94, by + 74, bx + 106, by + 56, (34, 197, 94), 4)


def icon_rock(s, bx, by):
    # A grey asteroid, a small probe with solar wings, sampling arm.
    s.poly([(bx + 14, by + 62), (bx + 26, by + 44), (bx + 46, by + 40),
            (bx + 60, by + 52), (bx + 56, by + 70), (bx + 38, by + 78),
            (bx + 20, by + 74)], (71, 85, 105))
    s.disc(bx + 30, by + 58, 4, (51, 65, 85))
    s.disc(bx + 46, by + 64, 3, (51, 65, 85))
    s.disc(bx + 38, by + 50, 2, (51, 65, 85))
    # Probe above the rock.
    s.fill(bx + 72, by + 30, 22, 14, PAPER)
    s.fill(bx + 60, by + 33, 12, 8, GOLD)
    s.fill(bx + 94, by + 33, 12, 8, GOLD)
    s.segment(bx + 80, by + 44, bx + 52, by + 52, PAPER, 2)
    s.disc(bx + 52, by + 52, 3, GOLD)
    # Stars.
    for sx, sy in ((14, 14), (100, 12), (88, 66)):
        s.disc(bx + sx, by + sy, 2, PAPER)
    s.disc(bx + 104, by + 88, 10, GOLD)


ICON_DRAW = {
    "jet": icon_jet,
    "flag": icon_flag,
    "dam": icon_dam,
    "podium": icon_podium,
    "drum": icon_drum,
    "rock": icon_rock,
}


# ------------------------------------------------------------------
# The day's stories. Every fact below was checked against at least
# two independent sources on 6 December 2026 (see the build log).
# ------------------------------------------------------------------
STORIES = [
    {
        "num": "01", "icon": "jet", "accent": (15, 76, 129),
        "head": "F-16 DOWN NEAR HORMUZ; PILOT RESCUED",
        "body": [
            "DRONE BOAT PULLED THE PILOT FROM THE SEA",
            "OFF OMAN; CAUSE STILL UNDER INVESTIGATION",
        ],
    },
    {
        "num": "02", "icon": "flag", "accent": (153, 27, 27),
        "head": "FORT HOOD KILLER EXECUTED BY FIRING SQUAD",
        "body": [
            "NIDAL HASAN, 56, KILLED 13 PEOPLE IN 2009",
            "FIRST U.S. MILITARY EXECUTION SINCE 1961",
        ],
    },
    {
        "num": "03", "icon": "dam", "accent": (51, 65, 85),
        "head": "RUSSIAN STRIKES KILL AT LEAST 12 IN UKRAINE",
        "body": [
            "MISSILES HIT KYIV AND THE KANIV DAM",
            "ZELENSKYY: 25 CRUISE MISSILES SHOT DOWN",
        ],
    },
    {
        "num": "04", "icon": "podium", "accent": (146, 64, 14),
        "head": "TRUMP NAMES MIKE WALTZ PRESS SECRETARY",
        "body": [
            "U.N. AMBASSADOR STARTS AT WHITE HOUSE JAN. 1",
            "THIRD PRESS SECRETARY OF HIS SECOND TERM",
        ],
    },
    {
        "num": "05", "icon": "drum", "accent": (4, 120, 87),
        "head": "GAMBIA VOTES AS BARROW SEEKS THIRD TERM",
        "body": [
            "1.1 MILLION VOTERS CAST MARBLES INTO DRUMS",
            "RESULTS EXPECTED ON SUNDAY, SAY OFFICIALS",
        ],
    },
    {
        "num": "06", "icon": "rock", "accent": (76, 29, 149),
        "head": "CHINA'S TIANWEN-2 SAMPLES TINY ASTEROID",
        "body": [
            "FIRST SAMPLES FROM KAMO'OALEWA, EARTH'S",
            "QUASI-MOON; SAMPLES BACK IN LATE 2027",
        ],
    },
]

FOOTER = ("SOURCES: WSJ | REUTERS | AP | AL JAZEERA | CNN | CNSA "
          "| SPACENEWS - 5 DEC 2026")


# ------------------------------------------------------------------
# Page layout
# ------------------------------------------------------------------
HEADER_H = 160
ROW_H = 132
ROWS_TOP = 164
TEXT_X = 204
TEXT_W = PAGE_W - TEXT_X - 28
BADGE_W = 46
ICON_W = 112
ICON_H = 104


def render_page():
    s = Screen(PAGE_W, PAGE_H, PAPER)

    # Masthead.
    s.fill(0, 0, PAGE_W, HEADER_H, INK_BLUE)
    s.text_centred(PAGE_W // 2, 18, "WORLD NEWS", 7, PAPER)
    s.text_centred(PAGE_W // 2, 86, "SATURDAY 5 DECEMBER 2026", 3, GOLD)
    s.text_centred(PAGE_W // 2, 122, "SIX STORIES FROM AROUND THE GLOBE",
                   2, MIST)
    s.fill(0, HEADER_H, PAGE_W, 4, GOLD)

    # Six stories.
    for i, story in enumerate(STORIES):
        top = ROWS_TOP + i * ROW_H
        s.fill(0, top, PAGE_W, ROW_H,
               PAPER if i % 2 == 0 else PAPER_ALT)
        if i > 0:
            s.hline(0, top, PAGE_W, RULE)

        accent = story["accent"]
        # Number badge.
        s.fill(16, top + 16, BADGE_W, BADGE_W, accent)
        s.text(16 + (BADGE_W - measure(story["num"], 2)) // 2,
               top + 16 + (BADGE_W - GLYPH_H * 2) // 2,
               story["num"], 2, PAPER)
        # Icon box.
        s.fill(74, top + 14, ICON_W, ICON_H, accent)
        ICON_DRAW[story["icon"]](s, 74, top + 14)

        # Headline (one or two lines) then two fact lines.
        y = top + 18
        for line in s.wrap(story["head"], 3, TEXT_W)[:2]:
            s.text(TEXT_X, y, line, 3, HEADLINE)
            y += 27
        y += 4
        for line in story["body"]:
            s.text(TEXT_X, y, line, 2, BODY)
            y += 19

    # Footer.
    foot_top = ROWS_TOP + len(STORIES) * ROW_H
    s.fill(0, foot_top, PAGE_W, PAGE_H - foot_top, INK_BLUE)
    s.text_centred(PAGE_W // 2, foot_top + 24, FOOTER, 2, MIST)
    return s


# ------------------------------------------------------------------
# PNG writer: filter 0 scanlines, zlib level 9, deterministic.
# ------------------------------------------------------------------
def chunk(kind, data):
    body = kind + data
    return (struct.pack(">I", len(data)) + body
            + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))


def encode_png(screen):
    raw = bytearray()
    stride = screen.w * 3
    for y in range(screen.h):
        raw.append(0)
        raw += screen.buf[y * stride:(y + 1) * stride]
    header = struct.pack(">IIBBBBB", screen.w, screen.h, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def main():
    data = encode_png(render_page())
    outdir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, "entry.png")
    with open(path, "wb") as f:
        f.write(data)
    print("wrote %s (%d bytes)" % (path, len(data)))


if __name__ == "__main__":
    main()
