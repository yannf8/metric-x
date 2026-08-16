"""metric-x :: widgets.

Every panel type the dashboard can draw. Each widget owns its own fake
state, advances it in update(), and paints into the shared framebuffer.
"""

import math
import re

from mx_core import (BLOCKS_V, Braille, Series, autoscale, big_width, dim,
                     draw_big, fmt_num, hbar, hexid, lerp, ramp, vblock)
from mx_themes import CITIES, LAND, MAP_H, MAP_W, MODULATIONS, STATES

TOKEN_RE = re.compile(r"\{(\w+)\}")


class Ctx:
    """Shared world state: theme, rng, and the fake-string generator."""

    def __init__(self, theme, rng, seed):
        self.theme = theme
        self.pal = theme.palette
        self.rng = rng
        self.seed = seed
        self.t = 0.0
        self.boot = rng.uniform(3600 * 4, 3600 * 900)

    def token(self, key):
        r = self.rng
        if key in ("id", "id2"):
            return hexid(r, 6)
        if key == "hex":
            return "0x" + hexid(r, 8).lower()
        if key == "ip":
            return "%d.%d.%d.%d" % (r.randint(11, 223), r.randint(0, 255),
                                    r.randint(0, 255), r.randint(1, 254))
        if key in ("n", "n2"):
            return str(r.choice([r.randint(2, 99), r.randint(100, 9999)]))
        if key in ("ms", "ms2"):
            return "%.1f" % r.uniform(0.2, 480.0)
        if key == "price":
            return "%.2f" % r.uniform(1.0, 999.0)
        if key in ("deg", "deg2"):
            return str(r.randint(0, 359))
        if key in ("loc", "loc2"):
            return r.choice(CITIES)[1]
        if key == "sym":
            return r.choice(self.theme.symbols)
        if key in ("node", "node2"):
            return r.choice(self.theme.nodes)
        if key == "mod":
            return r.choice(MODULATIONS)
        return "?"

    def expand(self, template):
        return TOKEN_RE.sub(lambda m: self.token(m.group(1)), template)

    def metric(self, idx=None):
        m = self.theme.metrics
        return m[self.rng.randrange(len(m))] if idx is None else m[idx % len(m)]

    def make_series(self, spec=None, color=None, **kw):
        name, lo, hi, unit = spec if spec else self.metric()
        return Series(self.rng, name=name, color=color, lo=lo, hi=hi,
                      unit=unit, **kw)

    def pick(self, seq, n):
        """n distinct-looking picks; suffixes repeats once the pool runs dry."""
        seq = list(seq)
        self.rng.shuffle(seq)
        if n <= len(seq):
            return seq[:n]
        out = list(seq)
        gen = 2
        while len(out) < n:
            for s in seq:
                if len(out) >= n:
                    break
                out.append("%s-%d" % (s, gen))
            gen += 1
        return out[:n]


# ---------------------------------------------------------------- base ----

class Widget:
    min_w = 20
    min_h = 6
    aspect = "any"      # wide | tall | square | any
    weight = 1.0

    def __init__(self, ctx, x, y, w, h):
        self.ctx = ctx
        self.pal = ctx.pal
        self.rng = ctx.rng
        self.x, self.y, self.w, self.h = x, y, w, h
        self.title = "PANEL"
        self.setup()

    # -- lifecycle ---------------------------------------------------
    def setup(self):
        pass

    def update(self, dt, t):
        pass

    def draw(self, buf):
        pass

    def status(self):
        return None

    # -- helpers -----------------------------------------------------
    def sparkline(self, buf, x, y, width, series, color):
        vals = series.window(width)
        if len(vals) < 2:
            return
        lo, hi = autoscale(vals, 0.05)
        span = hi - lo or 1.0
        pad = width - len(vals)
        for i, v in enumerate(vals):
            buf.put(x + pad + i, y, vblock((v - lo) / span), color)


# -------------------------------------------------------------- radar ----

class Radar(Widget):
    min_w, min_h, aspect = 22, 10, "square"

    def setup(self):
        self.title = "SURVEILLANCE RADAR"
        self.sweep = self.rng.uniform(0, math.tau)
        self.speed = self.rng.uniform(0.85, 1.5)
        self.contacts = [self._spawn() for _ in range(self.rng.randint(5, 9))]
        self.range_km = self.rng.choice([120, 250, 400, 800, 1200])

    def _spawn(self):
        r = self.rng
        return dict(ang=r.uniform(0, math.tau), dist=r.uniform(0.15, 0.95),
                    dang=r.gauss(0, 0.09), ddist=r.gauss(0, 0.012),
                    code=hexid(r, 4), hostile=r.random() < 0.22,
                    life=r.uniform(18, 70))

    def update(self, dt, t):
        self.sweep = (self.sweep + self.speed * dt) % math.tau
        for c in self.contacts:
            c["ang"] = (c["ang"] + c["dang"] * dt) % math.tau
            c["dist"] += c["ddist"] * dt
            c["life"] -= dt
            if c["dist"] < 0.1 or c["dist"] > 0.99:
                c["ddist"] *= -1
                c["dist"] = min(0.98, max(0.11, c["dist"]))
        self.contacts = [c for c in self.contacts if c["life"] > 0]
        while len(self.contacts) < 5:
            self.contacts.append(self._spawn())
        if self.rng.random() < 0.12 * dt and len(self.contacts) < 11:
            self.contacts.append(self._spawn())

    def draw(self, buf):
        p = self.pal
        x, y, w, h = self.x, self.y, self.w, self.h
        listing = h >= 14 and w >= 26
        gh = h - (4 if listing else 0)
        cx = x + (w - 1) / 2.0
        cy = y + (gh - 1) / 2.0
        rx = max(2.0, (w - 1) / 2.0)
        ry = max(1.5, (gh - 1) / 2.0)
        acc = p["accent"]
        for py in range(y, y + gh):
            for px in range(x, x + w):
                nx = (px - cx) / rx
                ny = (py - cy) / ry
                r = math.hypot(nx, ny)
                if r > 1.0:
                    continue
                ang = math.atan2(ny, nx) % math.tau
                d = (self.sweep - ang) % math.tau
                glow = max(0.0, 1.0 - d / 1.05) ** 2
                ch = " "
                base = 0.0
                for ring in (0.34, 0.67, 1.0):
                    if abs(r - ring) < 0.045:
                        ch, base = "·", 0.50
                        break
                if ch == " ":
                    if abs(nx) < 0.025 or abs(ny) < 0.03:
                        ch, base = "·", 0.38
                    elif abs(abs(nx) - abs(ny)) < 0.025:
                        ch, base = "·", 0.20
                inten = base + glow * 0.95
                if ch == " ":
                    if glow > 0.62:
                        ch = "▒"
                    elif glow > 0.28:
                        ch = "░"
                    elif glow > 0.06:
                        ch = "·"
                if ch == " " or inten <= 0.03:
                    continue
                buf.put(px, py, ch, dim(acc, min(1.0, inten)))
        # sweep leading edge
        ca = math.cos(self.sweep)
        sa = math.sin(self.sweep)
        edge = "│" if abs(ca) < 0.35 else ("─" if abs(sa) < 0.35
                                           else ("╲" if ca * sa > 0 else "╱"))
        for k in range(1, int(max(rx, ry) * 2) + 1):
            f = k / (max(rx, ry) * 2.0)
            if f > 1.0:
                break
            px = int(round(cx + ca * rx * f))
            py = int(round(cy + sa * ry * f))
            buf.put(px, py, edge, lerp(acc, (255, 255, 255), 0.45))
        # contacts
        near = []
        for c in self.contacts:
            age = (self.sweep - c["ang"]) % math.tau
            bright = max(0.12, 1.0 - age / math.tau)
            px = int(round(cx + math.cos(c["ang"]) * rx * c["dist"]))
            py = int(round(cy + math.sin(c["ang"]) * ry * c["dist"]))
            col = p["bad"] if c["hostile"] else p["accent2"]
            buf.put(px, py, "◆" if c["hostile"] else "●", dim(col, bright))
            near.append((c["dist"], c, bright))
        if listing:
            near.sort(key=lambda z: z[0])
            ly = y + gh + 1
            buf.text(x, ly - 1, "CONTACT BRG    RANGE TYPE"[:w], p["dim"])
            for i, (d, c, bright) in enumerate(near[:3]):
                brg = int(math.degrees(c["ang"]) + 90) % 360
                rng_km = int(d * self.range_km)
                col = p["bad"] if c["hostile"] else p["text"]
                line = "%-7s %03d° %4dkm %s" % (
                    c["code"], brg, rng_km,
                    "HOSTILE" if c["hostile"] else "FRIEND")
                buf.text(x, ly + i, line[:w], col)

    def status(self):
        return "%d TRK · %dkm" % (len(self.contacts), self.range_km)


# ---------------------------------------------------------- line chart ----

class LineChart(Widget):
    min_w, min_h, aspect = 26, 7, "wide"
    weight = 1.6

    def setup(self):
        n = 2 if self.w < 40 else self.rng.randint(2, 3)
        specs = self.ctx.pick(self.ctx.theme.metrics, n)
        cols = self.pal["series"]
        self.series = []
        for i, spec in enumerate(specs):
            s = self.ctx.make_series(spec, cols[i % len(cols)],
                                     vol=0.035, spike=0.05)
            s.resize(self.w * 2)
            self.series.append(s)
        self.title = " / ".join(s.name for s in self.series)[:self.w - 2]
        self.lo = None
        self.hi = None

    def update(self, dt, t):
        for s in self.series:
            s.step(dt)

    def draw(self, buf):
        p = self.pal
        x, y, w, h = self.x, self.y, self.w, self.h
        gw = w - 7
        legend_h = 1 if h >= 8 else 0
        gh = h - legend_h
        if gw < 6 or gh < 3:
            return
        vals = []
        for s in self.series:
            vals.extend(s.window(gw * 2))
        lo, hi = autoscale(vals)
        self.lo = lo if self.lo is None else self.lo + (lo - self.lo) * 0.2
        self.hi = hi if self.hi is None else self.hi + (hi - self.hi) * 0.2
        lo, hi = self.lo, self.hi
        span = (hi - lo) or 1.0
        # gridlines + axis
        for i in range(gh):
            v = hi - span * i / max(1, gh - 1)
            if i % 2 == 0 or gh <= 4:
                buf.text(x, y + i, "%6s" % fmt_num(v)[:6], p["faint"])
                buf.text(x + 7, y + i, "┄" * gw, p["faint"])
        can = Braille(gw, gh)
        for s in self.series:
            pts = s.window(gw * 2)
            n = len(pts)
            for i in range(n - 1):
                x0 = int((i) * (can.px - 1) / max(1, n - 1))
                x1 = int((i + 1) * (can.px - 1) / max(1, n - 1))
                y0 = int((1 - (pts[i] - lo) / span) * (can.py - 1))
                y1 = int((1 - (pts[i + 1] - lo) / span) * (can.py - 1))
                can.line(x0, y0, x1, y1, s.color)
        can.blit(buf, x + 7, y)
        if legend_h:
            cx = x + 7
            for s in self.series:
                lab = "● %s %s" % (s.name[:10], fmt_num(s.v, s.unit))
                buf.text(cx, y + gh, lab[:max(0, x + w - cx)], s.color)
                cx += len(lab) + 2

    def status(self):
        s = self.series[0]
        arrow = "▲" if s.delta >= 0 else "▼"
        return "%s%s" % (arrow, fmt_num(abs(s.delta)))


# ---------------------------------------------------------- area chart ----

class AreaChart(Widget):
    min_w, min_h, aspect = 20, 6, "wide"

    def setup(self):
        spec = self.ctx.metric()
        self.s = self.ctx.make_series(spec, self.pal["accent"], vol=0.05,
                                      spike=0.08)
        self.s.resize(self.w + 4)
        self.title = spec[0]

    def update(self, dt, t):
        self.s.step(dt)
        self.s.resize(self.w + 4)

    def draw(self, buf):
        p = self.pal
        x, y, w, h = self.x, self.y, self.w, self.h
        vals = self.s.window(w)
        lo, hi = self.s.lo, self.s.hi
        span = (hi - lo) or 1.0
        stops = p["heat"]
        pad = w - len(vals)
        for i, v in enumerate(vals):
            col = x + pad + i
            frac = (v - lo) / span
            total = frac * h
            full = int(total)
            for k in range(full):
                yy = y + h - 1 - k
                buf.put(col, yy, "█", ramp(stops, 0.25 + 0.75 * (k + 1) / h))
            rem = total - full
            if full < h and rem > 0.05:
                buf.put(col, y + h - 1 - full, vblock(rem),
                        ramp(stops, 0.25 + 0.75 * (full + 1) / h))
        buf.rtext(x + w - 1, y, fmt_num(self.s.v, self.s.unit), p["title"])

    def status(self):
        return fmt_num(self.s.v, self.s.unit)


# ------------------------------------------------------------ spectrum ----

class Spectrum(Widget):
    min_w, min_h, aspect = 18, 6, "wide"

    def setup(self):
        self.title = self.rng.choice(
            ["SPECTRUM ANALYZER", "BAND ACTIVITY", "FREQUENCY BINS",
             "CHANNEL POWER"])
        self.n = max(6, min(40, self.w // 3))
        self.vals = [self.rng.random() for _ in range(self.n)]
        self.peaks = list(self.vals)
        self.phase = [self.rng.uniform(0, math.tau) for _ in range(self.n)]
        self.f0 = self.rng.uniform(88.0, 2400.0)

    def update(self, dt, t):
        for i in range(self.n):
            env = 0.35 + 0.5 * math.sin(t * 0.4 + i * 0.35) ** 2
            target = env * (0.4 + 0.6 * abs(math.sin(t * 1.7 + self.phase[i])))
            target += self.rng.gauss(0, 0.12)
            self.vals[i] += (target - self.vals[i]) * min(1.0, dt * 9)
            self.vals[i] = max(0.02, min(1.0, self.vals[i]))
            self.peaks[i] = max(self.vals[i], self.peaks[i] - dt * 0.22)

    def draw(self, buf):
        p = self.pal
        x, y, w, h = self.x, self.y, self.w, self.h
        bw = max(1, w // self.n)
        gap = 1 if bw > 1 else 0
        stops = p["heat"]
        for i, v in enumerate(self.vals):
            bx = x + i * bw
            if bx >= x + w:
                break
            total = v * h
            full = int(total)
            for k in range(full):
                yy = y + h - 1 - k
                c = ramp(stops, 0.3 + 0.7 * (k + 1) / h)
                buf.text(bx, yy, "█" * (bw - gap), c)
            rem = total - full
            if full < h and rem > 0.1:
                buf.text(bx, y + h - 1 - full, vblock(rem) * (bw - gap),
                         ramp(stops, 0.3 + 0.7 * (full + 1) / h))
            pk = int(self.peaks[i] * h)
            if 0 < pk <= h:
                buf.text(bx, y + h - pk, "▔" * (bw - gap), p["title"])

    def status(self):
        return "%.1f MHz" % self.f0


# ------------------------------------------------------------ bars (h) ----

class BarsH(Widget):
    min_w, min_h, aspect = 24, 6, "any"

    def setup(self):
        self.title = self.rng.choice(
            ["DISTRIBUTION", "BY REGION", "BY CHANNEL", "TOP SEGMENTS",
             "ALLOCATION"])
        pool = ([c[1] for c in CITIES] if self.rng.random() < 0.5
                else list(self.ctx.theme.nodes) + list(self.ctx.theme.services))
        labels = self.ctx.pick(pool, min(len(pool), max(3, self.h)))
        cols = self.pal["series"]
        self.rows = []
        for i, lab in enumerate(labels):
            s = Series(self.rng, name=lab, color=cols[i % len(cols)],
                       lo=0, hi=100, vol=0.02)
            self.rows.append(s)

    def update(self, dt, t):
        for s in self.rows:
            s.step(dt)

    def draw(self, buf):
        p = self.pal
        x, y, w, h = self.x, self.y, self.w, self.h
        rows = self.rows[:h]
        lw = min(14, max(6, max(len(s.name) for s in rows)))
        vw = 8
        bw = w - lw - vw - 2
        if bw < 4:
            return
        mx = max(s.v for s in rows) or 1.0
        for i, s in enumerate(rows):
            yy = y + i
            buf.text(x, yy, s.name[:lw].ljust(lw), p["text"])
            frac = s.v / mx
            buf.text(x + lw + 1, yy, hbar(bw, frac), s.color)
            buf.rtext(x + w - 1, yy, fmt_num(s.v), p["title"])

    def status(self):
        return "%d SERIES" % len(self.rows)


# ----------------------------------------------------------- world map ----

class WorldMap(Widget):
    min_w, min_h, aspect = 34, 10, "wide"
    weight = 1.4

    def setup(self):
        self.title = self.rng.choice(
            ["GLOBAL ACTIVITY", "NODE MAP", "LIVE EVENTS", "COVERAGE",
             "FIELD OPERATIONS"])
        self.sites = self.ctx.pick(CITIES, self.rng.randint(9, 14))
        self.pings = []
        self.events = []
        self.count = self.rng.randint(2000, 90000)

    def _grid(self):
        listing = self.w >= 52 and self.h >= 12
        gw = self.w - (0 if not listing else 0)
        gh = self.h - (3 if listing else 0)
        return gw, gh, listing

    def update(self, dt, t):
        for pg in self.pings:
            pg["r"] += dt * pg["speed"]
        self.pings = [pg for pg in self.pings if pg["r"] < pg["max"]]
        rate = 1.9
        if self.rng.random() < rate * dt:
            site = self.rng.choice(self.sites)
            self.pings.append(dict(site=site, r=0.0,
                                   speed=self.rng.uniform(3.5, 6.5),
                                   max=self.rng.uniform(5, 9),
                                   hot=self.rng.random() < 0.25))
            self.count += self.rng.randint(1, 40)
            self.events.insert(0, (site, self.ctx.rng.randint(1, 999),
                                   self.rng.random() < 0.25))
            del self.events[6:]

    def draw(self, buf):
        p = self.pal
        x, y, w, h = self.x, self.y, self.w, self.h
        gw, gh, listing = self._grid()
        sx = gw / MAP_W
        sy = gh / MAP_H
        land = lerp(p["faint"], p["dim"], 0.45)
        for dy in range(gh):
            spans = LAND[min(MAP_H - 1, int(dy / sy))]
            row = []
            for dx in range(gw):
                sc = dx / sx
                row.append("▒" if any(a - 0.5 <= sc <= b + 0.5 for a, b in spans)
                           else " ")
            buf.text(x, y + dy, "".join(row), land)
        for site in self.sites:
            cx = x + int(site[2] * sx)
            cy = y + int(site[3] * sy)
            buf.put(cx, cy, "◦", dim(p["accent"], 0.55))
        for pg in self.pings:
            site = pg["site"]
            cx = x + int(site[2] * sx)
            cy = y + int(site[3] * sy)
            col = p["bad"] if pg["hot"] else p["accent"]
            fade = max(0.0, 1.0 - pg["r"] / pg["max"])
            rr = pg["r"]
            steps = max(8, int(rr * 8))
            for k in range(steps):
                a = math.tau * k / steps
                px = int(round(cx + math.cos(a) * rr * 1.9))
                py = int(round(cy + math.sin(a) * rr * 0.85))
                if x <= px < x + gw and y <= py < y + gh:
                    buf.put(px, py, "·", dim(col, fade * 0.8))
            buf.put(cx, cy, "◉", lerp(col, (255, 255, 255), fade * 0.5))
        if listing:
            ly = y + gh
            buf.text(x, ly, "─" * w, p["faint"])
            for i, (site, val, hot) in enumerate(self.events[:2]):
                col = p["bad"] if hot else p["text"]
                buf.text(x, ly + 1 + i, "%-3s %-14s %-13s +%-4d %s" % (
                    site[0], site[1][:14], site[4], val,
                    "ALERT" if hot else "OK"), col)

    def status(self):
        return "%s EVENTS" % fmt_num(self.count)


# ---------------------------------------------------------- log stream ----

class LogStream(Widget):
    min_w, min_h, aspect = 30, 6, "any"
    weight = 1.5

    def setup(self):
        self.title = self.rng.choice(
            ["EVENT STREAM", "SYSTEM LOG", "CONSOLE", "AUDIT TRAIL"])
        self.lines = []
        self.acc = 0.0
        self.next_at = 0.35
        self.typing = None
        self.type_pos = 0
        self.total = self.rng.randint(10000, 999999)
        for _ in range(self.h):
            self._emit(instant=True)

    def _make(self):
        lvl, tmpl = self.rng.choice(self.ctx.theme.logs)
        src = self.rng.choice(self.ctx.theme.log_sources)
        msg = self.ctx.expand(tmpl)
        secs = self.ctx.boot + self.ctx.t
        stamp = "%02d:%02d:%02d.%03d" % (
            int(secs // 3600) % 24, int(secs // 60) % 60, int(secs) % 60,
            int((secs * 1000) % 1000))
        return dict(lvl=lvl, src=src, msg=msg, stamp=stamp)

    def _emit(self, instant=False):
        rec = self._make()
        self.total += 1
        self.lines.append(rec)
        del self.lines[0:max(0, len(self.lines) - self.h - 2)]
        if not instant:
            self.typing = rec
            self.type_pos = 0

    def update(self, dt, t):
        self.acc += dt
        if self.typing is not None:
            self.type_pos += dt * 190
            if self.type_pos >= len(self.typing["msg"]):
                self.typing = None
        if self.acc >= self.next_at:
            self.acc = 0.0
            self.next_at = self.rng.uniform(0.18, 1.4)
            self._emit()

    def draw(self, buf):
        p = self.pal
        x, y, w, h = self.x, self.y, self.w, self.h
        colors = (p["dim"], p["warn"], p["bad"])
        marks = ("·", "!", "✖")
        show = self.lines[-h:]
        n = len(show)
        wide = w >= 64
        tw = 12 if wide else 8
        mw = 7 if wide else 5
        for i, rec in enumerate(show):
            yy = y + h - n + i
            fade = 0.45 + 0.55 * ((i + 1) / n)
            msg = rec["msg"]
            if rec is self.typing:
                msg = msg[:int(self.type_pos)] + "▌"
            base = p["text"] if rec["lvl"] == 0 else colors[rec["lvl"]]
            buf.text(x, yy, marks[rec["lvl"]], colors[rec["lvl"]])
            buf.text(x + 2, yy, rec["stamp"][:tw], dim(p["dim"], fade))
            buf.text(x + 3 + tw, yy, rec["src"][:mw].ljust(mw),
                     dim(p["accent"], fade))
            mx = x + 4 + tw + mw
            buf.text(mx, yy, msg[:max(0, x + w - mx)], dim(base, fade))

    def status(self):
        return "%s LINES" % fmt_num(self.total)


# -------------------------------------------------------------- uptime ----

class Uptime(Widget):
    min_w, min_h, aspect = 30, 6, "wide"

    def setup(self):
        self.title = "SERVICE HEALTH"
        pool = list(self.ctx.theme.services)
        n = max(2, min(len(pool), self.h - 1))
        self.spacing = 2 if self.h >= 2 * n + 1 else 1
        self.svcs = []
        for name in self.ctx.pick(pool, n):
            buckets = []
            for _ in range(120):
                r = self.rng.random()
                buckets.append(0 if r < 0.93 else (1 if r < 0.985 else 2))
            self.svcs.append(dict(name=name, buckets=buckets,
                                  acc=0.0, period=self.rng.uniform(0.7, 2.0)))
        self.overall = self.rng.uniform(99.1, 99.999)

    def update(self, dt, t):
        for s in self.svcs:
            s["acc"] += dt
            if s["acc"] >= s["period"]:
                s["acc"] = 0.0
                r = self.rng.random()
                s["buckets"].append(0 if r < 0.93 else (1 if r < 0.985 else 2))
                del s["buckets"][0]
        self.overall += self.rng.gauss(0, 0.002)
        self.overall = min(99.999, max(98.5, self.overall))

    def draw(self, buf):
        p = self.pal
        x, y, w, h = self.x, self.y, self.w, self.h
        lw = min(15, max(8, max(len(s["name"]) for s in self.svcs)))
        vw = 8
        bw = max(4, w - lw - vw - 2)
        cols = (p["good"], p["warn"], p["bad"])
        head = h > len(self.svcs)
        top = y + (1 if head else 0)
        if head:
            buf.text(x, y, "SERVICE".ljust(lw), p["dim"])
            buf.text(x + lw + 1, y, "%dd HISTORY" % bw, p["dim"])
            buf.rtext(x + w - 1, y, "UPTIME", p["dim"])
        for i, s in enumerate(self.svcs):
            yy = top + i * self.spacing
            if yy >= y + h:
                break
            bks = s["buckets"][-bw:]
            bad = sum(1 for b in bks if b)
            buf.text(x, yy, s["name"][:lw].ljust(lw), p["text"])
            for j, b in enumerate(bks):
                buf.put(x + lw + 1 + j, yy, "▍", cols[b])
            up = 100.0 - bad * 0.37
            buf.rtext(x + w - 1, yy, "%.3f%%" % up,
                      p["good"] if up > 99.5 else p["warn"])

    def status(self):
        return "%.3f%%" % self.overall


# ------------------------------------------------------------- heatmap ----

class Heatmap(Widget):
    min_w, min_h, aspect = 20, 7, "any"

    def setup(self):
        self.title = self.rng.choice(
            ["CORRELATION", "LOAD MATRIX", "SECTOR GRID", "OCCUPANCY"])
        self.lw = 9 if self.w >= 28 else 0
        self.cols = max(6, min(32, (self.w - self.lw) // 2))
        want = max(3, min(16, self.h))
        pool = list(self.ctx.theme.nodes)
        self.rows = min(want, len(pool)) if self.lw else want
        self.cellh = max(1, min(3, self.h // self.rows))
        self.g = [[self.rng.random() for _ in range(self.cols)]
                  for _ in range(self.rows)]
        self.tg = [[self.rng.random() for _ in range(self.cols)]
                   for _ in range(self.rows)]
        self.labels = self.ctx.pick(pool, self.rows)

    def update(self, dt, t):
        for r in range(self.rows):
            for c in range(self.cols):
                if self.rng.random() < 0.02:
                    self.tg[r][c] = self.rng.random()
                self.g[r][c] += (self.tg[r][c] - self.g[r][c]) * min(1.0, dt * 2.2)

    def draw(self, buf):
        p = self.pal
        x, y, w, h = self.x, self.y, self.w, self.h
        lw = self.lw
        ch = self.cellh
        for r in range(self.rows):
            for k in range(ch):
                yy = y + r * ch + k
                if yy >= y + h:
                    break
                if lw:
                    txt = self.labels[r][:lw - 1].ljust(lw) if k == ch // 2 \
                        else " " * lw
                    buf.text(x, yy, txt, p["dim"])
                for c in range(self.cols):
                    buf.text(x + lw + c * 2, yy, "██",
                             ramp(p["heat"], self.g[r][c]))

    def status(self):
        avg = sum(sum(r) for r in self.g) / (self.rows * self.cols)
        return "μ %.2f" % avg


# -------------------------------------------------------------- meters ----

class Meters(Widget):
    min_w, min_h, aspect = 22, 6, "any"

    def setup(self):
        self.title = "SUBSYSTEM LOAD"
        pool = list(self.ctx.theme.meters)
        n = max(2, min(len(pool), self.h))
        names = self.ctx.pick(pool, n)
        self.rows = [Series(self.rng, name=s, lo=0, hi=100, vol=0.025,
                            spike=0.03) for s in names]
        self.spacing = 2 if self.h >= 2 * n else 1

    def update(self, dt, t):
        for s in self.rows:
            s.step(dt)

    def draw(self, buf):
        p = self.pal
        x, y, w, h = self.x, self.y, self.w, self.h
        rows = self.rows[:h]
        longest = max(len(s.name) for s in rows)
        lw = max(6, min(15, longest, w - 14))
        bw = max(4, w - lw - 6)
        for i, s in enumerate(rows):
            yy = y + i * self.spacing
            if yy >= y + h:
                break
            f = s.frac()
            col = p["good"] if f < 0.7 else (p["warn"] if f < 0.88 else p["bad"])
            buf.text(x, yy, s.name[:lw].ljust(lw), p["text"])
            buf.text(x + lw + 1, yy, "░" * bw, p["faint"])
            buf.text(x + lw + 1, yy, hbar(bw, f), col)
            buf.rtext(x + w - 1, yy, "%3.0f%%" % s.v, col)

    def status(self):
        return "%d CHANNELS" % len(self.rows)


# ------------------------------------------------------------ big stat ----

class BigStat(Widget):
    min_w, min_h, aspect = 20, 8, "any"

    def setup(self):
        spec = self.ctx.metric()
        self.s = self.ctx.make_series(spec, self.pal["accent"], vol=0.03,
                                      spike=0.06)
        self.title = spec[0]
        self.s.resize(max(8, self.w))

    def update(self, dt, t):
        self.s.step(dt)

    def draw(self, buf):
        p = self.pal
        x, y, w, h = self.x, self.y, self.w, self.h
        txt = fmt_num(self.s.v)
        while big_width(txt) > w and len(txt) > 1:
            txt = txt[:-1]
        bx = x + max(0, (w - big_width(txt)) // 2)
        by = y + max(0, (h - 5) // 2 - 1)
        draw_big(buf, bx, by, txt, p["accent"])
        unit = self.s.unit.strip()
        if unit:
            buf.text(bx + big_width(txt) + 1, by + 4, unit, p["dim"])
        d = self.s.delta
        arrow = "▲" if d >= 0 else "▼"
        col = p["good"] if d >= 0 else p["bad"]
        line = "%s %s  vs prev" % (arrow, fmt_num(abs(d) * 60))
        if by + 6 < y + h:
            buf.ctext(x, by + 6, w, line, col)
        if h >= 9:
            self.sparkline(buf, x, y + h - 1, w, self.s, dim(p["accent2"], 0.8))

    def status(self):
        return self.s.unit.strip() or "LIVE"


# --------------------------------------------------------------- table ----

class Table(Widget):
    min_w, min_h, aspect = 32, 7, "wide"

    def setup(self):
        spec = self.ctx.theme.table
        self.title = spec["title"]
        self.cols = spec["cols"]
        n = max(3, min(10, self.h - 1))
        syms = self.ctx.pick(self.ctx.theme.symbols, n)
        self.rows = []
        for s in syms:
            self.rows.append(dict(
                key=s,
                a=Series(self.rng, lo=1, hi=999, vol=0.03, spike=0.06),
                b=Series(self.rng, lo=-8, hi=8, vol=0.05),
                c=Series(self.rng, lo=0, hi=100, vol=0.02),
                state=self.rng.choice(STATES),
                mod=self.rng.choice(MODULATIONS),
            ))

    def update(self, dt, t):
        for r in self.rows:
            r["a"].step(dt)
            r["b"].step(dt)
            r["c"].step(dt)
            if self.rng.random() < 0.02 * dt * 60:
                r["state"] = self.rng.choice(STATES)

    def draw(self, buf):
        p = self.pal
        x, y, w, h = self.x, self.y, self.w, self.h
        ncol = len(self.cols)
        keyw = min(16, max(8, max(len(r["key"]) for r in self.rows) + 1))
        rest = w - keyw
        nval = max(1, ncol - 1)
        cw = max(4, rest // nval)
        # right edge of each value column; the last one lands on the border
        edges = [x + keyw + round(rest * (i + 1) / nval) - 1 for i in range(nval)]
        buf.text(x, y, self.cols[0][:keyw].ljust(keyw), p["dim"])
        for i, c in enumerate(self.cols[1:]):
            buf.rtext(edges[i], y, c[:cw], p["dim"])
        for i, r in enumerate(self.rows[:h - 1]):
            yy = y + 1 + i
            buf.text(x, yy, r["key"][:keyw - 1].ljust(keyw), p["title"])
            chg = r["b"].v
            cells = [
                (fmt_num(r["a"].v), p["text"]),
                (("%+.2f%%" % chg), p["good"] if chg >= 0 else p["bad"]),
                (fmt_num(r["c"].v * 137), p["text"]),
                (r["state"], p["accent2"]),
            ]
            for j in range(nval):
                if j >= len(cells):
                    break
                txt, col = cells[j]
                if j == nval - 1 and cw >= 8:
                    left = edges[j - 1] + 2 if j else x + keyw
                    self.sparkline(buf, left, yy, edges[j] - left + 1, r["a"],
                                   p["good"] if chg >= 0 else p["bad"])
                else:
                    buf.rtext(edges[j], yy, txt[:cw], col)

    def status(self):
        return "%d ROWS" % len(self.rows)


# ------------------------------------------------------------- network ----

class Network(Widget):
    min_w, min_h, aspect = 24, 9, "square"

    def setup(self):
        self.title = self.rng.choice(
            ["TOPOLOGY", "MESH STATUS", "LINK MAP", "ROUTING FABRIC"])
        names = self.ctx.pick(self.ctx.theme.nodes, min(8, self.rng.randint(5, 8)))
        self.nodes = []
        cols = 3 if self.w < 40 else 4
        rows = math.ceil(len(names) / cols)
        for i, n in enumerate(names):
            gx = i % cols
            gy = i // cols
            self.nodes.append(dict(
                name=n[:7],
                fx=(gx + 0.5 + self.rng.uniform(-0.12, 0.12)) / cols,
                fy=(gy + 0.5 + self.rng.uniform(-0.12, 0.12)) / rows,
                load=Series(self.rng, lo=0, hi=100, vol=0.03),
            ))
        self.edges = []
        for i in range(len(self.nodes)):
            for j in range(i + 1, len(self.nodes)):
                if self.rng.random() < 0.38:
                    self.edges.append((i, j))
        if not self.edges:
            self.edges = [(0, 1)]
        self.packets = []

    def update(self, dt, t):
        for n in self.nodes:
            n["load"].step(dt)
        for pk in self.packets:
            pk["p"] += dt * pk["v"]
        self.packets = [pk for pk in self.packets if pk["p"] <= 1.0]
        if self.rng.random() < 9.0 * dt:
            e = self.rng.randrange(len(self.edges))
            self.packets.append(dict(e=e, p=0.0, v=self.rng.uniform(0.35, 0.9),
                                     back=self.rng.random() < 0.5,
                                     col=self.rng.choice(self.pal["series"])))

    def _pos(self, n):
        return (self.x + n["fx"] * (self.w - 1), self.y + n["fy"] * (self.h - 1))

    def draw(self, buf):
        p = self.pal
        can = Braille(self.w, self.h)
        for (i, j) in self.edges:
            x0, y0 = self._pos(self.nodes[i])
            x1, y1 = self._pos(self.nodes[j])
            can.line((x0 - self.x) * 2, (y0 - self.y) * 4,
                     (x1 - self.x) * 2, (y1 - self.y) * 4, p["faint"])
        for pk in self.packets:
            i, j = self.edges[pk["e"]]
            if pk["back"]:
                i, j = j, i
            x0, y0 = self._pos(self.nodes[i])
            x1, y1 = self._pos(self.nodes[j])
            f = pk["p"]
            px = ((x0 + (x1 - x0) * f) - self.x) * 2
            py = ((y0 + (y1 - y0) * f) - self.y) * 4
            for k in range(3):
                can.dot(px - (x1 - x0) * 0.06 * k, py - (y1 - y0) * 0.12 * k,
                        dim(pk["col"], 1.0 - k * 0.3))
        can.blit(buf, self.x, self.y)
        for n in self.nodes:
            px, py = self._pos(n)
            px = int(px)
            py = int(py)
            f = n["load"].frac()
            col = p["good"] if f < 0.7 else (p["warn"] if f < 0.9 else p["bad"])
            lab = n["name"]
            sx = max(self.x, min(self.x + self.w - len(lab) - 2, px - len(lab) // 2))
            buf.text(sx, py, " " + lab + " ", p["title"], back=(18, 22, 30))
            if py + 1 < self.y + self.h:
                buf.text(sx + 1, py + 1, hbar(len(lab), f), col)

    def status(self):
        return "%d LINKS · %d PKT" % (len(self.edges), len(self.packets))


# ------------------------------------------------------------- scatter ----

class Scatter(Widget):
    min_w, min_h, aspect = 20, 8, "square"

    def setup(self):
        self.title = self.rng.choice(
            ["CLUSTER VIEW", "PHASE SPACE", "FEATURE PROJECTION", "DISPERSION"])
        cols = self.pal["series"]
        self.clusters = []
        for i in range(self.rng.randint(2, 4)):
            self.clusters.append(dict(
                cx=self.rng.uniform(0.2, 0.8), cy=self.rng.uniform(0.2, 0.8),
                vx=self.rng.gauss(0, 0.03), vy=self.rng.gauss(0, 0.03),
                sd=self.rng.uniform(0.04, 0.11), col=cols[i % len(cols)],
                pts=[(self.rng.gauss(0, 1), self.rng.gauss(0, 1))
                     for _ in range(self.rng.randint(30, 70))]))

    def update(self, dt, t):
        for c in self.clusters:
            c["cx"] += c["vx"] * dt
            c["cy"] += c["vy"] * dt
            if not 0.12 < c["cx"] < 0.88:
                c["vx"] *= -1
            if not 0.12 < c["cy"] < 0.88:
                c["vy"] *= -1
            if self.rng.random() < 2.0 * dt:
                i = self.rng.randrange(len(c["pts"]))
                c["pts"][i] = (self.rng.gauss(0, 1), self.rng.gauss(0, 1))

    def draw(self, buf):
        p = self.pal
        x, y, w, h = self.x, self.y, self.w, self.h
        for i in range(0, w, 4):
            for j in range(0, h, 2):
                buf.put(x + i, y + j, "·", p["faint"])
        can = Braille(w, h)
        for c in self.clusters:
            for (a, b) in c["pts"]:
                px = (c["cx"] + a * c["sd"]) * can.px
                py = (c["cy"] + b * c["sd"] * 1.4) * can.py
                can.dot(px, py, c["col"])
        can.blit(buf, x, y)

    def status(self):
        return "n=%d" % sum(len(c["pts"]) for c in self.clusters)


# --------------------------------------------------------------- scope ----

class Scope(Widget):
    min_w, min_h, aspect = 24, 7, "wide"

    def setup(self):
        self.title = self.rng.choice(
            ["WAVEFORM", "OSCILLOSCOPE", "SIGNAL TRACE", "PHASE MONITOR"])
        self.chans = []
        cols = self.pal["series"]
        for i in range(self.rng.randint(1, 2)):
            self.chans.append(dict(
                f1=self.rng.uniform(0.6, 2.6), f2=self.rng.uniform(3.0, 9.0),
                a1=self.rng.uniform(0.3, 0.55), a2=self.rng.uniform(0.05, 0.22),
                ph=self.rng.uniform(0, math.tau), col=cols[i % len(cols)],
                drift=self.rng.uniform(0.3, 1.5)))
        self.tdiv = self.rng.choice([0.5, 1, 2, 5, 10, 20])

    def update(self, dt, t):
        pass

    def draw(self, buf):
        p = self.pal
        x, y, w, h = self.x, self.y, self.w, self.h
        t = self.ctx.t
        for j in range(h):
            for i in range(0, w, max(4, w // 8)):
                buf.put(x + i, y + j, "┊", p["faint"])
        mid = y + h // 2
        buf.text(x, mid, "─" * w, p["faint"])
        can = Braille(w, h)
        for c in self.chans:
            prev = None
            for px in range(can.px):
                u = px / can.px
                v = (c["a1"] * math.sin(math.tau * (u * c["f1"] * 3 - t * c["drift"]) + c["ph"])
                     + c["a2"] * math.sin(math.tau * (u * c["f2"] * 3 + t * 1.7))
                     + 0.02 * math.sin(u * 91.3 + t * 30))
                py = int((0.5 - v) * (can.py - 1))
                if prev is not None:
                    can.line(px - 1, prev, px, py, c["col"])
                prev = py
        can.blit(buf, x, y)

    def status(self):
        return "%g ms/div" % self.tdiv


# --------------------------------------------------------------- tasks ----

class Tasks(Widget):
    min_w, min_h, aspect = 26, 6, "any"

    def setup(self):
        self.title = self.rng.choice(
            ["JOB QUEUE", "PIPELINE", "TASK MONITOR", "BATCH PROGRESS"])
        self.rows = [self._new() for _ in range(min(14, max(2, self.h)))]
        self.done = self.rng.randint(200, 9000)

    def _new(self):
        return dict(name="%s-%s" % (self.rng.choice(self.ctx.theme.log_sources).upper(),
                                    hexid(self.rng, 4)),
                    p=self.rng.random() * 0.6,
                    v=self.rng.uniform(0.02, 0.16),
                    hold=0.0,
                    fail=self.rng.random() < 0.12)

    def update(self, dt, t):
        for i, r in enumerate(self.rows):
            if r["hold"] > 0:
                r["hold"] -= dt
                if r["hold"] <= 0:
                    self.rows[i] = self._new()
                continue
            r["p"] += r["v"] * dt
            if r["p"] >= 1.0:
                r["p"] = 1.0
                r["hold"] = self.rng.uniform(0.8, 2.2)
                self.done += 1

    def draw(self, buf):
        p = self.pal
        x, y, w, h = self.x, self.y, self.w, self.h
        lw = 12
        bw = max(4, w - lw - 8)
        for i, r in enumerate(self.rows[:h]):
            yy = y + i
            if r["hold"] > 0:
                col = p["bad"] if r["fail"] else p["good"]
                label = "FAILED" if r["fail"] else "DONE"
            else:
                col = p["accent"]
                label = "%3.0f%%" % (r["p"] * 100)
            buf.text(x, yy, r["name"][:lw].ljust(lw), p["text"])
            buf.text(x + lw, yy, "░" * bw, p["faint"])
            buf.text(x + lw, yy, hbar(bw, r["p"]), col)
            buf.rtext(x + w - 1, yy, label, col)

    def status(self):
        return "%s DONE" % fmt_num(self.done)


# ---------------------------------------------------------- stat tiles ----

class StatTiles(Widget):
    min_w, min_h, aspect = 36, 5, "wide"
    weight = 1.2

    def setup(self):
        self.n = max(2, min(5, self.w // 18))
        specs = self.ctx.pick(self.ctx.theme.metrics, self.n)
        cols = self.pal["series"]
        self.stats = []
        for i, spec in enumerate(specs):
            s = self.ctx.make_series(spec, cols[i % len(cols)], vol=0.03,
                                     spike=0.05)
            s.resize(40)
            self.stats.append(s)
        self.title = "KEY INDICATORS"

    def update(self, dt, t):
        for s in self.stats:
            s.step(dt)

    def draw(self, buf):
        p = self.pal
        x, y, w, h = self.x, self.y, self.w, self.h
        tw = w // self.n
        for i, s in enumerate(self.stats):
            tx = x + i * tw
            if i:
                for j in range(h):
                    buf.put(tx - 1, y + j, "│", p["faint"])
            buf.text(tx + 1, y, s.name[:tw - 2], p["dim"])
            val = fmt_num(s.v, s.unit)
            buf.text(tx + 1, y + 1, val[:tw - 2], p["title"])
            d = s.delta * 60
            arrow = "▲" if d >= 0 else "▼"
            col = p["good"] if d >= 0 else p["bad"]
            if h >= 3:
                buf.text(tx + 1, y + 2, "%s%s" % (arrow, fmt_num(abs(d)))[:tw - 2], col)
            if h >= 8:
                self._minichart(buf, tx + 1, y + 4, tw - 2, h - 4, s)
            elif h >= 4:
                self.sparkline(buf, tx + 1, y + h - 1, tw - 2, s, s.color)

    def _minichart(self, buf, x, y, w, h, s):
        vals = s.window(w)
        lo, hi = autoscale(vals, 0.05)
        span = (hi - lo) or 1.0
        pad = w - len(vals)
        for i, v in enumerate(vals):
            total = ((v - lo) / span) * h
            full = int(total)
            for k in range(full):
                buf.put(x + pad + i, y + h - 1 - k, "█", dim(s.color, 0.45))
            if full < h and total - full > 0.1:
                buf.put(x + pad + i, y + h - 1 - full, vblock(total - full),
                        dim(s.color, 0.75))

    def status(self):
        return "LIVE"


# --------------------------------------------------------------- rings ----

class Rings(Widget):
    min_w, min_h, aspect = 26, 9, "wide"

    def setup(self):
        self.title = "CAPACITY"
        self.n = max(1, min(4, self.w // 14))
        names = self.ctx.pick(self.ctx.theme.meters, self.n)
        cols = self.pal["series"]
        self.gauges = [Series(self.rng, name=n, color=cols[i % len(cols)],
                              lo=0, hi=100, vol=0.02)
                       for i, n in enumerate(names)]

    def update(self, dt, t):
        for g in self.gauges:
            g.step(dt)

    def draw(self, buf):
        p = self.pal
        x, y, w, h = self.x, self.y, self.w, self.h
        tw = w // self.n
        gh = h - 1
        for i, g in enumerate(self.gauges):
            ox = x + i * tw
            cx = ox + (tw - 1) / 2.0
            cy = y + (gh - 1) / 2.0
            rx = max(2.0, (tw - 2) / 2.0)
            ry = max(1.5, (gh - 1) / 2.0)
            f = g.frac()
            for py in range(y, y + gh):
                for px in range(ox, ox + tw):
                    nx = (px - cx) / rx
                    ny = (py - cy) / ry
                    r = math.hypot(nx, ny)
                    if not 0.62 <= r <= 1.0:
                        continue
                    ang = (math.atan2(nx, -ny)) % math.tau
                    if ang <= f * math.tau:
                        buf.put(px, py, "█", g.color)
                    else:
                        buf.put(px, py, "█", p["faint"])
            buf.ctext(ox, int(cy), tw, "%2.0f%%" % g.v, p["title"])
            buf.ctext(ox, y + gh, tw, g.name[:tw - 1], p["dim"])

    def status(self):
        return "%d GAUGES" % len(self.gauges)


ALL_WIDGETS = [Radar, LineChart, AreaChart, Spectrum, BarsH, WorldMap,
               LogStream, Uptime, Heatmap, Meters, BigStat, Table, Network,
               Scatter, Scope, Tasks, StatTiles, Rings]
