"""metric-x :: core rendering primitives.

A tiny truecolor terminal framebuffer, a braille vector canvas, signal
generators and assorted formatting helpers. No third-party dependencies.
"""

import math
import shutil

# ---------------------------------------------------------------- ansi ----

ESC = "\x1b"
HIDE_CURSOR = ESC + "[?25l"
SHOW_CURSOR = ESC + "[?25h"
ALT_SCREEN = ESC + "[?1049h"
MAIN_SCREEN = ESC + "[?1049l"
CLEAR = ESC + "[2J"
RESET = ESC + "[0m"


def fg(c):
    return "%s[38;2;%d;%d;%dm" % (ESC, c[0], c[1], c[2])


def bg(c):
    return "%s[48;2;%d;%d;%dm" % (ESC, c[0], c[1], c[2])


def term_size(default=(120, 40)):
    try:
        sz = shutil.get_terminal_size()
        return max(40, sz.columns), max(15, sz.lines)
    except Exception:
        return default


# --------------------------------------------------------------- color ----

def lerp(a, b, t):
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    return (int(a[0] + (b[0] - a[0]) * t),
            int(a[1] + (b[1] - a[1]) * t),
            int(a[2] + (b[2] - a[2]) * t))


def dim(c, t):
    """Fade a color toward near-black."""
    return lerp((6, 8, 11), c, t)


def ramp(stops, t):
    """Sample a multi-stop gradient. `stops` is a list of rgb tuples."""
    if t <= 0:
        return stops[0]
    if t >= 1:
        return stops[-1]
    span = 1.0 / (len(stops) - 1)
    i = int(t / span)
    i = min(i, len(stops) - 2)
    return lerp(stops[i], stops[i + 1], (t - i * span) / span)


# ----------------------------------------------------------- framebuffer ----

BLANK = (" ", None, None)


class Buf:
    """Character grid with per-cell foreground / background color."""

    def __init__(self, w, h, default_bg=None):
        self.w = w
        self.h = h
        self.default_bg = default_bg
        self.rows = [[BLANK] * w for _ in range(h)]

    def clear(self):
        for y in range(self.h):
            self.rows[y] = [BLANK] * self.w

    def put(self, x, y, ch, color=None, back=None):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.rows[y][x] = (ch, color, back)

    def text(self, x, y, s, color=None, back=None):
        if not (0 <= y < self.h):
            return
        row = self.rows[y]
        for i, ch in enumerate(s):
            xx = x + i
            if xx < 0:
                continue
            if xx >= self.w:
                break
            row[xx] = (ch, color, back)

    def rtext(self, x2, y, s, color=None, back=None):
        """Right-aligned text ending at column x2 (inclusive)."""
        self.text(x2 - len(s) + 1, y, s, color, back)

    def ctext(self, x, y, w, s, color=None, back=None):
        self.text(x + max(0, (w - len(s)) // 2), y, s, color, back)

    def fill(self, x, y, w, h, ch=" ", color=None, back=None):
        for yy in range(y, y + h):
            self.text(x, yy, ch * w, color, back)

    def _emit(self, out, cells, y, x0):
        dbg = self.default_bg
        out.append("%s[%d;%dH" % (ESC, y + 1, x0 + 1))
        last = object()
        for ch, color, back in cells:
            if back is None:
                back = dbg
            key = (color, back)
            if key != last:
                out.append(RESET)
                if back is not None:
                    out.append(bg(back))
                if color is not None:
                    out.append(fg(color))
                last = key
            out.append(ch)
        out.append(RESET)

    def render(self, prev=None):
        """Full frame, or only the runs that differ from `prev` rows."""
        out = []
        if prev is None:
            out.append(ESC + "[H")
            for y in range(self.h):
                self._emit(out, self.rows[y], y, 0)
            return "".join(out)
        for y in range(self.h):
            row = self.rows[y]
            old = prev[y]
            if row == old:
                continue
            x = 0
            w = self.w
            while x < w:
                if row[x] == old[x]:
                    x += 1
                    continue
                start = x
                gap = 0
                end = x
                while x < w:
                    if row[x] == old[x]:
                        gap += 1
                        if gap > 4:
                            break
                    else:
                        gap = 0
                        end = x
                    x += 1
                self._emit(out, row[start:end + 1], y, start)
            # trailing identical cells are skipped by the loop above
        return "".join(out)

    def snapshot(self):
        return [row[:] for row in self.rows]


# ------------------------------------------------------------- braille ----

BRAILLE_BASE = 0x2800
DOTS = ((0x01, 0x02, 0x04, 0x40), (0x08, 0x10, 0x20, 0x80))


class Braille:
    """2x4 sub-cell vector canvas mapped onto a region of the Buf."""

    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.px = w * 2
        self.py = h * 4
        self.cells = {}

    def dot(self, x, y, color):
        if x < 0 or y < 0 or x >= self.px or y >= self.py:
            return
        x = int(x)
        y = int(y)
        key = (x >> 1, y >> 2)
        mask = DOTS[x & 1][y & 3]
        cur = self.cells.get(key)
        if cur is None:
            self.cells[key] = [mask, color]
        else:
            cur[0] |= mask
            cur[1] = color

    def line(self, x0, y0, x1, y1, color):
        x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        n = 0
        while True:
            self.dot(x0, y0, color)
            if (x0 == x1 and y0 == y1) or n > 4000:
                break
            n += 1
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def blit(self, buf, ox, oy):
        for (cx, cy), (mask, color) in self.cells.items():
            buf.put(ox + cx, oy + cy, chr(BRAILLE_BASE + mask), color)


# --------------------------------------------------------------- glyphs ----

BOX = {
    "tl": "╭", "tr": "╮", "bl": "╰", "br": "╯",
    "h": "─", "v": "│",
}
BLOCKS_V = " ▁▂▃▄▅▆▇█"
BLOCKS_H = " ▏▎▍▌▋▊▉█"
SHADE = "░▒▓█"

BIG = {
    "0": ["###", "# #", "# #", "# #", "###"],
    "1": ["  #", "  #", "  #", "  #", "  #"],
    "2": ["###", "  #", "###", "#  ", "###"],
    "3": ["###", "  #", "###", "  #", "###"],
    "4": ["# #", "# #", "###", "  #", "  #"],
    "5": ["###", "#  ", "###", "  #", "###"],
    "6": ["###", "#  ", "###", "# #", "###"],
    "7": ["###", "  #", "  #", "  #", "  #"],
    "8": ["###", "# #", "###", "# #", "###"],
    "9": ["###", "# #", "###", "  #", "###"],
    ".": ["  ", "  ", "  ", "  ", " #"],
    ",": ["  ", "  ", "  ", " #", "# "],
    ":": ["  ", " #", "  ", " #", "  "],
    "-": ["   ", "   ", "###", "   ", "   "],
    "+": ["   ", " # ", "###", " # ", "   "],
    "%": ["# #", "  #", " # ", "#  ", "# #"],
    "k": ["   ", "# #", "## ", "# #", "# #"],
    "M": ["# #", "###", "###", "# #", "# #"],
    "G": ["###", "#  ", "# #", "# #", "###"],
    "/": ["  #", "  #", " # ", "#  ", "#  "],
    " ": ["  ", "  ", "  ", "  ", "  "],
}


def big_width(s):
    return sum(len(BIG.get(c, BIG[" "])[0]) + 1 for c in s) - 1


def draw_big(buf, x, y, s, color, ch="█"):
    for c in s:
        g = BIG.get(c, BIG[" "])
        gw = len(g[0])
        for row in range(5):
            for col in range(gw):
                if g[row][col] == "#":
                    buf.put(x + col, y + row, ch, color)
        x += gw + 1
    return x


# ------------------------------------------------------------- helpers ----

def hbar(width, frac, ch_full="█"):
    """Horizontal bar string with sub-cell precision."""
    frac = 0.0 if frac < 0 else (1.0 if frac > 1 else frac)
    total = frac * width
    full = int(total)
    rem = total - full
    s = ch_full * full
    if full < width:
        idx = int(rem * 8)
        s += BLOCKS_H[idx] if idx else " "
        s += " " * (width - full - 1)
    return s[:width]


def vblock(frac):
    frac = 0.0 if frac < 0 else (1.0 if frac > 1 else frac)
    return BLOCKS_V[int(round(frac * 8))]


def fmt_num(v, unit="", decimals=None):
    a = abs(v)
    if decimals is not None:
        return ("%%.%df%%s" % decimals) % (v, unit)
    if a >= 1_000_000_000:
        return "%.2fB%s" % (v / 1e9, unit)
    if a >= 1_000_000:
        return "%.2fM%s" % (v / 1e6, unit)
    if a >= 10_000:
        return "%.1fk%s" % (v / 1e3, unit)
    if a >= 100:
        return "%.0f%s" % (v, unit)
    if a >= 10:
        return "%.1f%s" % (v, unit)
    return "%.2f%s" % (v, unit)


def fmt_clock(seconds):
    seconds = int(seconds)
    d, rem = divmod(seconds, 86400)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    if d:
        return "%dd %02d:%02d:%02d" % (d, h, m, s)
    return "%02d:%02d:%02d" % (h, m, s)


def hexid(rng, n=6):
    return "".join(rng.choice("0123456789ABCDEF") for _ in range(n))


# -------------------------------------------------------------- signals ----

class Series:
    """A bounded, mean-reverting random walk with a slow sinusoidal drift."""

    def __init__(self, rng, name="", color=None, lo=0.0, hi=100.0,
                 unit="", vol=0.06, period=None, spike=0.0, history=256,
                 start=None):
        self.rng = rng
        self.name = name
        self.color = color
        self.lo = lo
        self.hi = hi
        self.unit = unit
        self.vol = vol
        self.spike = spike
        self.period = period or rng.uniform(14.0, 55.0)
        self.phase = rng.uniform(0, math.tau)
        self.amp = rng.uniform(0.12, 0.34)
        self.center = rng.uniform(0.35, 0.65)
        self.t = 0.0
        self.v = start if start is not None else lo + (hi - lo) * self.center
        self.prev = self.v
        self.maxlen = history
        self.hist = [self.v] * history
        self._kick = 0.0

    def step(self, dt):
        self.t += dt
        span = self.hi - self.lo
        target = self.lo + span * (
            self.center + self.amp * math.sin(math.tau * self.t / self.period + self.phase)
            + 0.5 * self.amp * math.sin(math.tau * self.t / (self.period * 0.37) + self.phase * 2)
        )
        self.prev = self.v
        pull = 1.0 - math.exp(-dt * 1.6)
        self.v += (target - self.v) * pull
        self.v += self.rng.gauss(0.0, self.vol * span) * min(1.0, dt * 6)
        if self.spike and self.rng.random() < self.spike * dt:
            self._kick = self.rng.choice((-1, 1)) * span * self.rng.uniform(0.15, 0.45)
        if self._kick:
            self.v += self._kick
            self._kick *= 0.55
            if abs(self._kick) < span * 0.01:
                self._kick = 0.0
        if self.v < self.lo:
            self.v = self.lo + (self.lo - self.v) * 0.3
        if self.v > self.hi:
            self.v = self.hi - (self.v - self.hi) * 0.3
        self.hist.append(self.v)
        if len(self.hist) > self.maxlen:
            del self.hist[0:len(self.hist) - self.maxlen]
        return self.v

    def resize(self, n):
        n = max(8, int(n))
        if n == self.maxlen:
            return
        if n > len(self.hist):
            self.hist = [self.hist[0]] * (n - len(self.hist)) + self.hist
        else:
            self.hist = self.hist[-n:]
        self.maxlen = n

    @property
    def delta(self):
        return self.v - self.prev

    def frac(self):
        span = self.hi - self.lo
        return (self.v - self.lo) / span if span else 0.0

    def window(self, n):
        return self.hist[-n:] if n < len(self.hist) else self.hist


def autoscale(vals, pad=0.12):
    lo = min(vals)
    hi = max(vals)
    if hi - lo < 1e-9:
        hi = lo + 1.0
    m = (hi - lo) * pad
    return lo - m, hi + m
