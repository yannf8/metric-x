#!/usr/bin/env python3
"""Render metric-x frames to PNG / animated GIF for the README.

    python3 tools/shot.py docs/quant.png --size 128x36 --theme quant --seed 7
    python3 tools/shot.py docs/hero.gif  --size 112x32 --anim 48 --fps 10

Uses a font with full box-drawing / block / braille coverage so the image is
pixel-identical everywhere, unlike an SVG that depends on the viewer's fonts.
"""

import argparse
import os
import shutil
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, ROOT)

FONTS = [
    "/usr/share/fonts/adwaita-mono-fonts/AdwaitaMono-Regular.ttf",
    "/usr/share/fonts/dejavu-sans-mono-fonts/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    # Adwaita Mono on macOS (brew install --cask font-adwaita) and Windows,
    # installed for the user or for everyone. Menlo, SF Mono, Consolas and
    # DejaVu Sans Mono have no braille, so the line charts come out as boxes.
    os.path.expanduser("~/Library/Fonts/AdwaitaMono-Regular.ttf"),
    "/Library/Fonts/AdwaitaMono-Regular.ttf",
    os.path.join(os.environ.get("LOCALAPPDATA", ""),
                 "Microsoft", "Windows", "Fonts", "AdwaitaMono-Regular.ttf"),
    os.path.join(os.environ.get("WINDIR", "C:\\Windows"),
                 "Fonts", "AdwaitaMono-Regular.ttf"),
]

PAD = 18
BAR = 30
RADIUS = 10
DOTS = [(255, 95, 86), (255, 189, 46), (39, 201, 63)]


def load_font(size, path=None):
    for candidate in [path] if path else FONTS:
        if os.path.exists(candidate):
            return ImageFont.truetype(candidate, size)
    raise SystemExit("no suitable monospace font found; pass --font-file "
                     "or edit FONTS in shot.py")


def render_frame(dash, font, cw, ch, yoff, title):
    buf = dash.buf
    bg = dash.ctx.pal["bg"]
    w = PAD * 2 + buf.w * cw
    h = PAD * 2 + BAR + buf.h * ch
    img = Image.new("RGB", (w, h), tuple(max(0, c - 3) for c in bg))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w - 1, h - 1], RADIUS,
                        fill=tuple(max(0, c - 3) for c in bg))
    # window chrome
    for i, col in enumerate(DOTS):
        cx = PAD + 6 + i * 16
        d.ellipse([cx - 5, BAR // 2 - 5 + 4, cx + 5, BAR // 2 + 5 + 4], fill=col)
    tf = font.font_variant(size=max(10, int(font.size * 0.8)))
    d.text((w // 2, BAR // 2 + 3), title, font=tf, anchor="mm",
           fill=(150, 160, 176))
    ox, oy = PAD, PAD + BAR
    d.rectangle([ox, oy, ox + buf.w * cw - 1, oy + buf.h * ch - 1], fill=bg)
    for y, row in enumerate(buf.rows):
        py = oy + y * ch
        for x, (chx, fg, back) in enumerate(row):
            px = ox + x * cw
            if back is not None and back != bg:
                d.rectangle([px, py, px + cw - 1, py + ch - 1], fill=back)
            if chx != " " and fg is not None:
                d.text((px, py + yoff), chx, font=font, fill=fg)
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--size", default="128x36", help="terminal size, COLSxROWS")
    ap.add_argument("--theme")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--warm", type=int, default=140, help="frames to settle")
    ap.add_argument("--anim", type=int, default=0, help="GIF frame count")
    ap.add_argument("--fps", type=float, default=10.0)
    ap.add_argument("--font", type=int, default=17, help="font size")
    ap.add_argument("--font-file", help="monospace TTF with box drawing, "
                    "block elements and braille (default: Adwaita Mono)")
    args = ap.parse_args()

    cols, rows = (int(v) for v in args.size.lower().split("x"))
    shutil.get_terminal_size = lambda *a: os.terminal_size((cols, rows))
    import metric_x

    font = load_font(args.font, args.font_file)
    bb = font.getbbox("█")
    cw = round(font.getlength("█"))
    ch = bb[3] - bb[1]
    yoff = -bb[1]

    dash = metric_x.Dashboard(seed=args.seed, theme_id=args.theme)
    title = "metric-x — %s" % dash.ctx.theme.id
    dt = 1.0 / args.fps
    for _ in range(args.warm):
        dash.update(1 / 18.0)

    if not args.anim:
        dash.draw()
        render_frame(dash, font, cw, ch, yoff, title).save(args.out)
        print("wrote", args.out)
        return

    frames = []
    for _ in range(args.anim):
        dash.update(dt)
        dash.draw()
        frames.append(render_frame(dash, font, cw, ch, yoff, title))
    base = frames[0].quantize(colors=200, method=Image.MEDIANCUT)
    seq = [base] + [f.quantize(palette=base, dither=Image.FLOYDSTEINBERG)
                    for f in frames[1:]]
    seq[0].save(args.out, save_all=True, append_images=seq[1:],
                duration=int(1000 / args.fps), loop=0, optimize=True)
    print("wrote %s (%d frames, %.1f MB)"
          % (args.out, len(seq), os.path.getsize(args.out) / 1e6))


if __name__ == "__main__":
    main()
