#!/usr/bin/env python3
"""Generate liv.ico: emerald rounded square, brass open book.

Reproducible with Pillow. Sizes 16..256 so the desktop, Start Menu
and taskbar all stay readable.
"""
from pathlib import Path

from PIL import Image, ImageDraw

EMERALD = (8, 42, 30, 255)
EMERALD_LIGHT = (18, 74, 52, 255)
BRASS = (201, 169, 89, 255)
BRASS_LIGHT = (230, 205, 143, 255)
CREAM = (243, 234, 214, 255)


def draw(size: int) -> Image.Image:
    s = size * 4  # supersample
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = int(s * 0.18)
    d.rounded_rectangle([0, 0, s - 1, s - 1], radius=r, fill=EMERALD)
    d.rounded_rectangle([0, 0, s - 1, int(s * 0.55)], radius=r,
                        fill=EMERALD_LIGHT)
    d.rectangle([0, int(s * 0.40), s - 1, int(s * 0.55)],
                fill=EMERALD_LIGHT)
    # brass frame
    m = int(s * 0.055)
    d.rounded_rectangle([m, m, s - m, s - m], radius=int(r * 0.8),
                        outline=BRASS, width=max(2, int(s * 0.016)))
    # open book: two cream pages with brass cover beneath
    cx, top, bot = s // 2, int(s * 0.30), int(s * 0.74)
    half = int(s * 0.30)
    lift = int(s * 0.055)
    for sign in (-1, 1):
        x0 = cx + sign * half
        cover = [(cx, top + lift), (x0, top), (x0, bot - lift),
                 (cx, bot)]
        d.polygon(cover, fill=BRASS)
        inset = int(s * 0.028)
        page = [(cx, top + lift + inset),
                (x0 - sign * inset, top + inset),
                (x0 - sign * inset, bot - lift - inset),
                (cx, bot - inset)]
        d.polygon(page, fill=CREAM)
        # text lines
        for i in range(3):
            y = top + int(s * (0.13 + i * 0.11))
            lx0 = cx + sign * int(s * 0.055)
            lx1 = cx + sign * int(s * 0.215)
            d.line([(lx0, y + lift // 2), (lx1, y)],
                   fill=BRASS, width=max(2, int(s * 0.020)))
    d.line([(cx, top + lift), (cx, bot)], fill=BRASS,
           width=max(2, int(s * 0.018)))
    return img.resize((size, size), Image.LANCZOS)


def main() -> int:
    out = Path(__file__).with_name("liv.ico")
    sizes = [16, 24, 32, 48, 64, 128, 256]
    imgs = [draw(n) for n in sizes]
    imgs[-1].save(out, format="ICO",
                  sizes=[(n, n) for n in sizes],
                  append_images=imgs[:-1])
    # preview for human inspection
    draw(256).save(Path(__file__).with_name("liv-icon-preview.png"))
    print(f"wrote {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
