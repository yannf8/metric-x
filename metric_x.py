#!/usr/bin/env python3
"""metric-x — a fake mission-control dashboard for your terminal.

Every launch picks a random preset (or the one you name), builds a random
panel layout, and animates entirely fictional telemetry until you quit.

    metric-x                 # random preset, random seed
    metric-x --theme quant   # pick a preset
    metric-x --seed 41337    # reproduce an exact run
    metric-x --list          # show presets

Keys:  q quit · r reshuffle · t next preset · l relayout · p pause
"""

import argparse
import os
import random
import select
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from mx_core import (ALT_SCREEN, BOX, CLEAR, HIDE_CURSOR, MAIN_SCREEN,  # noqa: E402
                     RESET, SHOW_CURSOR, Buf, fmt_clock, fmt_num, dim, lerp,
                     term_size)
from mx_themes import THEMES, THEMES_BY_ID  # noqa: E402
from mx_widgets import ALL_WIDGETS, Ctx, LineChart, LogStream, Radar, StatTiles, WorldMap  # noqa: E402

MIN_PANEL_W = 28
MIN_PANEL_H = 9
HEADER_H = 3
FOOTER_H = 1

FEATURED = {WorldMap: 2.6, Radar: 2.2, LogStream: 2.4, LineChart: 1.9,
            StatTiles: 1.4}


# -------------------------------------------------------------- layout ----

def split_layout(x, y, w, h, rng, target):
    """Tile a rectangle into `target`-ish panels by recursive random splits."""
    rects = [(x, y, w, h)]
    guard = 0
    while len(rects) < target and guard < 400:
        guard += 1
        cand = [i for i, r in enumerate(rects)
                if r[2] >= 2 * MIN_PANEL_W or r[3] >= 2 * MIN_PANEL_H]
        if not cand:
            break
        i = max(cand, key=lambda k: rects[k][2] * rects[k][3]
                * (0.85 + 0.3 * rng.random()))
        rx, ry, rw, rh = rects.pop(i)
        can_v = rw >= 2 * MIN_PANEL_W
        can_h = rh >= 2 * MIN_PANEL_H
        prefer_v = (rw / 2.3) > rh
        vertical = can_v if (prefer_v or not can_h) else False
        if not vertical and not can_h:
            vertical = can_v
        if vertical:
            lo = MIN_PANEL_W
            hi = rw - MIN_PANEL_W
            cut = int(rw * rng.uniform(0.36, 0.64))
            cut = max(lo, min(hi, cut))
            rects.append((rx, ry, cut, rh))
            rects.append((rx + cut, ry, rw - cut, rh))
        else:
            lo = MIN_PANEL_H
            hi = rh - MIN_PANEL_H
            cut = int(rh * rng.uniform(0.36, 0.64))
            cut = max(lo, min(hi, cut))
            rects.append((rx, ry, rw, cut))
            rects.append((rx, ry + cut, rw, rh - cut))
    rng.shuffle(rects)
    return rects


def build_widgets(ctx, rects):
    rng = ctx.rng
    used = set()
    panels = []
    for rect in sorted(rects, key=lambda r: -(r[2] * r[3])):
        rx, ry, rw, rh = rect
        iw, ih = rw - 2, rh - 2
        ratio = iw / max(1.0, ih * 2.1)
        slot = "wide" if ratio > 1.5 else ("tall" if ratio < 0.62 else "square")
        fits = [c for c in ALL_WIDGETS if c.min_w <= iw and c.min_h <= ih]
        if not fits:
            panels.append((rect, None))
            continue
        pools = [
            [c for c in fits if c not in used and c.aspect in (slot, "any")],
            [c for c in fits if c not in used],
            fits,
        ]
        pool = next(p for p in pools if p)
        weights = [c.weight * FEATURED.get(c, 1.0)
                   * (1.4 if c.aspect == slot else 1.0) for c in pool]
        cls = rng.choices(pool, weights=weights, k=1)[0]
        used.add(cls)
        panels.append((rect, cls(ctx, rx + 1, ry + 1, iw, ih)))
    return panels


# --------------------------------------------------------------- chrome ----

def draw_panel_frame(buf, pal, rect, title, status):
    x, y, w, h = rect
    fr = pal["frame"]
    top = BOX["tl"] + BOX["h"] * (w - 2) + BOX["tr"]
    bot = BOX["bl"] + BOX["h"] * (w - 2) + BOX["br"]
    buf.text(x, y, top, fr)
    buf.text(x, y + h - 1, bot, fr)
    for i in range(1, h - 1):
        buf.put(x, y + i, BOX["v"], fr)
        buf.put(x + w - 1, y + i, BOX["v"], fr)
    if title:
        t = " %s " % title[:max(0, w - 8)]
        buf.text(x + 2, y, t, pal["accent"])
    if status:
        s = " %s " % status
        if len(s) < w - len(title or "") - 8:
            buf.rtext(x + w - 3, y, s, pal["dim"])


class Dashboard:
    def __init__(self, seed=None, theme_id=None, fps=18, panels=None):
        self.fps = fps
        self.forced_panels = panels
        self.theme_id = theme_id
        self.reseed(seed)

    def reseed(self, seed=None, keep_theme=False):
        if seed is None:
            seed = int.from_bytes(os.urandom(4), "big")
        self.seed = seed
        rng = random.Random(seed)
        if keep_theme and getattr(self, "ctx", None):
            theme = self.ctx.theme
        elif self.theme_id:
            theme = THEMES_BY_ID[self.theme_id]
            self.theme_id = None
        else:
            theme = rng.choice(THEMES)
        self.ctx = Ctx(theme, rng, seed)
        self.mission = "%s-%04d" % (theme.code, rng.randrange(10000))
        self.build()

    def build(self):
        self.w, self.h = term_size()
        self.buf = Buf(self.w, self.h, default_bg=self.ctx.pal["bg"])
        self.prev = None
        ch = self.h - HEADER_H - FOOTER_H
        if self.forced_panels:
            target = self.forced_panels
        else:
            target = max(4, min(9, round(self.w * ch / (36 * 11))))
        rects = split_layout(0, HEADER_H, self.w, ch, self.ctx.rng, target)
        self.panels = build_widgets(self.ctx, rects)
        self.refresh_ticker()

    def refresh_ticker(self):
        t = self.ctx.theme
        parts = [self.ctx.expand(s) for s in t.ticker]
        self.ctx.rng.shuffle(parts)
        base = "     ◆     ".join(parts) + "     ◆     "
        while len(base) < self.w * 2:
            base += base
        self.ticker = base

    # -- frame -------------------------------------------------------
    def update(self, dt):
        self.ctx.t += dt
        for _, wdg in self.panels:
            if wdg is not None:
                wdg.update(dt, self.ctx.t)
        if int(self.ctx.t) % 23 == 0 and self.ctx.rng.random() < dt:
            self.refresh_ticker()

    def draw(self, paused=False, diff=False):
        buf = self.buf
        pal = self.ctx.pal
        buf.clear()
        self.draw_header(paused)
        for rect, wdg in self.panels:
            draw_panel_frame(buf, pal, rect, wdg.title if wdg else "",
                             wdg.status() if wdg else None)
            if wdg is not None:
                wdg.draw(buf)
        self.draw_ticker()
        frame = buf.render(self.prev if diff else None)
        self.prev = buf.snapshot()
        return frame

    def draw_header(self, paused):
        buf = self.buf
        pal = self.ctx.pal
        th = self.ctx.theme
        w = self.w
        buf.text(0, 0, "▐█▌ ", pal["accent"])
        buf.text(4, 0, th.name, pal["title"])
        buf.text(4 + len(th.name) + 2, 0, "· " + th.subtitle, pal["dim"])
        clock = fmt_clock(self.ctx.boot + self.ctx.t)
        right = "MISSION %s   T+%s" % (self.mission, clock)
        buf.rtext(w - 1, 0, right, pal["text"])

        state = ("◼ PAUSED", pal["warn"]) if paused else ("◉ LIVE", pal["good"])
        segs = [state,
                ("SEED %08X" % self.seed, pal["dim"]),
                ("PRESET %s" % th.id.upper(), pal["accent2"]),
                ("PANELS %d" % len(self.panels), pal["dim"])]
        if w >= 118:
            hint = "q quit · r reshuffle · t preset · l layout · p pause"
        elif w >= 96:
            hint = "q quit · r reshuffle · p pause"
        else:
            hint = "q quit"
        x = 4
        for i, (text, col) in enumerate(segs):
            if x + len(text) + 3 > w - len(hint) - 3:
                break
            buf.text(x, 1, text, col)
            x += len(text) + 2
            if i < len(segs) - 1:
                buf.put(x - 1, 1, "│", pal["faint"])
        buf.rtext(w - 1, 1, hint, pal["faint"])
        for i in range(w):
            c = lerp(pal["accent"], pal["accent2"], i / max(1, w - 1))
            buf.put(i, 2, "─", dim(c, 0.55))

    def draw_ticker(self):
        buf = self.buf
        pal = self.ctx.pal
        y = self.h - 1
        n = len(self.ticker)
        off = int(self.ctx.t * 9) % n
        line = (self.ticker + self.ticker)[off:off + self.w]
        buf.text(0, y, line[:self.w], pal["accent2"])


# ------------------------------------------------------------- terminal ----

WINDOWS = os.name == "nt"


class RawInput:
    """Keys as they're pressed, without echo or waiting for Enter.

    Linux and macOS: cbreak mode on stdin, polled with select.
    Windows: the console's own key queue, through msvcrt.
    """

    def __init__(self, enabled=True):
        self.enabled = enabled and sys.stdin.isatty()
        self.fd = None
        self.old = None

    def __enter__(self):
        if self.enabled and not WINDOWS:
            import termios
            import tty
            self.fd = sys.stdin.fileno()
            self.old = termios.tcgetattr(self.fd)
            tty.setcbreak(self.fd)
        return self

    def __exit__(self, *a):
        if self.old is not None:
            import termios
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.old)

    def keys(self):
        if not self.enabled:
            return ""
        if WINDOWS:
            import msvcrt
            return console_keys(msvcrt.kbhit, msvcrt.getwch)
        out = ""
        while select.select([sys.stdin], [], [], 0)[0]:
            ch = sys.stdin.read(1)
            if not ch:
                break
            out += ch
        return out


def console_keys(kbhit, getwch):
    """Drain the Windows console's key queue. Arrows and function keys come
    as two characters, a 0x00 or 0xE0 prefix and a scan code: skip both."""
    out = ""
    while kbhit():
        ch = getwch()
        if ch in ("\x00", "\xe0"):
            getwch()
            continue
        out += ch
    return out


class ConsoleMode:
    """Windows: switch on VT processing so the console renders the ANSI
    escapes, and put the old mode back afterwards. A no-op on Linux and
    macOS, and when stdout isn't a console. `ok` is False only on consoles
    that predate VT support (before Windows 10)."""

    ENABLE_PROCESSED_OUTPUT = 0x0001
    ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004

    def __init__(self):
        self.ok = True
        self.restore = None

    def __enter__(self):
        if not WINDOWS:
            return self
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetStdHandle.restype = wintypes.HANDLE
        k32.GetConsoleMode.argtypes = (wintypes.HANDLE, wintypes.LPDWORD)
        k32.SetConsoleMode.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        handle = k32.GetStdHandle(-11)                 # STD_OUTPUT_HANDLE
        mode = wintypes.DWORD()
        if not k32.GetConsoleMode(handle, ctypes.byref(mode)):
            return self                                # redirected
        old = mode.value
        new = (old | self.ENABLE_PROCESSED_OUTPUT
               | self.ENABLE_VIRTUAL_TERMINAL_PROCESSING)
        if k32.SetConsoleMode(handle, new):
            self.restore = lambda: k32.SetConsoleMode(handle, old)
        else:
            self.ok = False
        return self

    def __exit__(self, *a):
        if self.restore is not None:
            self.restore()


def utf8_stdout():
    """Box drawing and braille need UTF-8. A Windows console gets it already
    (PEP 528), but stdout redirected on Windows defaults to the ANSI code
    page, which can't encode them."""
    enc = (getattr(sys.stdout, "encoding", None) or "").lower()
    if enc.replace("-", "").replace("_", "") == "utf8":
        return
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")


# ----------------------------------------------------------------- main ----

def run(args):
    dash = Dashboard(seed=args.seed, theme_id=args.theme, fps=args.fps,
                     panels=args.panels)

    if args.frames:
        dt = 1.0 / args.fps
        for _ in range(args.frames):
            dash.update(dt)
        sys.stdout.write(dash.draw() + RESET + "\n")
        return 0

    if dash.w < 60 or dash.h < 20:
        sys.stderr.write("metric-x: terminal too small (need at least 60x20)\n")
        return 1

    with ConsoleMode() as console:
        if not console.ok:
            sys.stderr.write("metric-x: this console can't show ANSI colors "
                             "(needs Windows 10 or later; Windows Terminal "
                             "works best)\n")
            return 1
        return animate(dash, args)


def animate(dash, args):
    resized = [False]

    def on_winch(*_):
        resized[0] = True

    try:
        signal.signal(signal.SIGWINCH, on_winch)
        poll_size = False
    except (AttributeError, ValueError):
        # No SIGWINCH (Windows): check the size every frame instead.
        poll_size = True

    out = sys.stdout
    out.write(ALT_SCREEN + HIDE_CURSOR + CLEAR)
    out.flush()
    paused = False
    frame_time = 1.0 / args.fps
    last = time.monotonic()
    try:
        with RawInput() as keys_in:
            while True:
                now = time.monotonic()
                dt = min(0.25, now - last)
                last = now

                for ch in keys_in.keys():
                    if ch in ("q", "Q", "\x03", "\x1b"):
                        return 0
                    if ch in ("r", "R"):
                        dash.reseed()
                        out.write(CLEAR)
                    elif ch in ("l", "L"):
                        dash.reseed(keep_theme=True)
                        out.write(CLEAR)
                    elif ch in ("t", "T"):
                        cur = THEMES.index(dash.ctx.theme)
                        dash.theme_id = THEMES[(cur + 1) % len(THEMES)].id
                        dash.reseed()
                    elif ch in ("p", "P", " "):
                        paused = not paused
                    elif ch in ("+", "="):
                        frame_time = max(1 / 60.0, frame_time * 0.8)
                    elif ch == "-":
                        frame_time = min(0.5, frame_time * 1.25)

                if poll_size and term_size() != (dash.w, dash.h):
                    resized[0] = True
                if resized[0]:
                    resized[0] = False
                    out.write(CLEAR)
                    dash.build()

                if not paused:
                    dash.update(dt)
                out.write(dash.draw(paused, diff=True))
                out.flush()

                slack = frame_time - (time.monotonic() - now)
                if slack > 0:
                    time.sleep(slack)
    except KeyboardInterrupt:
        return 0
    finally:
        out.write(RESET + SHOW_CURSOR + MAIN_SCREEN)
        out.flush()
        sys.stderr.write("metric-x · preset %s · seed %d  (replay: metric-x "
                         "--theme %s --seed %d)\n"
                         % (dash.ctx.theme.id, dash.seed, dash.ctx.theme.id,
                            dash.seed))


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="metric-x", description="Fake mission-control dashboard.",
        epilog="keys: q quit · r reshuffle · t preset · l layout · p pause")
    ap.add_argument("--seed", type=int, help="reproduce an exact run")
    ap.add_argument("--theme", "--preset", dest="theme",
                    choices=[t.id for t in THEMES], help="force a preset")
    ap.add_argument("--fps", type=float, default=18.0, help="frame rate")
    ap.add_argument("--panels", type=int, help="force panel count")
    ap.add_argument("--frames", type=int,
                    help="render N frames, print the last one, exit")
    ap.add_argument("--list", action="store_true", help="list presets")
    args = ap.parse_args(argv)
    utf8_stdout()

    if args.list:
        for t in THEMES:
            print("  %-10s %-22s %s" % (t.id, t.name, t.subtitle))
        return 0
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
