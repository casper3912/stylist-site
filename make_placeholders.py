#!/usr/bin/env python3
"""make_placeholders.py — synthesize stand-in photos in img-src/ so the pipeline can be exercised
before the client sends real ones (P9). Two of them carry deliberate EXIF traps so the build's
strip/transposition path is tested, not assumed:
  • g02-bridal-upd.jpg has Orientation=6 (camera held portrait) — build must rotate, then strip.
  • g05-copper.jpg carries GPS coordinates — build must drop them (I5).
Delete img-src/ contents and replace with real photos at GATE-1.
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent / "img-src"
OUT.mkdir(exist_ok=True)

PALETTES = {
    "g01-balayage": ((196, 139, 149), (250, 235, 226)),
    "g02-bridal-updo": ((214, 190, 176), (255, 250, 245)),
    "g03-glam-makeup": ((120, 78, 90), (233, 196, 190)),
    "g04-bob": ((80, 72, 78), (222, 214, 210)),
    "g05-copper": ((176, 96, 60), (250, 220, 190)),
    "g06-bridal-makeup": ((230, 205, 200), (255, 246, 240)),
    "g07-blonde": ((222, 196, 150), (252, 246, 232)),
    "g08-half-up": ((140, 110, 120), (240, 226, 228)),
    "portrait": ((142, 74, 88), (246, 233, 234)),
}


def gradient(size, color_start, color_stop, seed):
    w, h = size
    im = Image.new("RGB", size)
    px = im.load()
    for y in range(h):
        for x in range(w):
            t = (x / w * 0.6 + y / h * 0.4)
            t = t + 0.08 * math.sin((x + seed * 31) / 90.0) * math.cos((y - seed * 17) / 120.0)
            t = max(0.0, min(1.0, t))
            px[x, y] = tuple(int(color_start[i] + (color_stop[i] - color_start[i]) * t) for i in range(3))
    return im


def label(im, text):
    draw = ImageDraw.Draw(im)
    try:
        f = ImageFont.truetype("/usr/share/fonts/truetype/google-fonts/Poppins-Medium.ttf", im.width // 22)
    except OSError:
        f = ImageFont.load_default()
    tw = draw.textlength(text, font=f)
    draw.rounded_rectangle([im.width / 2 - tw / 2 - 30, im.height * 0.86 - 20, im.width / 2 + tw / 2 + 30, im.height * 0.86 + im.width // 22 + 20], 30, fill=(255, 255, 255, 200))
    draw.text((im.width / 2 - tw / 2, im.height * 0.86), text, font=f, fill=(60, 40, 45))
    return im


for i, (stem, (color_start, color_stop)) in enumerate(PALETTES.items()):
    size = (1200, 1200) if stem == "portrait" else (1200, 1500)
    if stem == "g02-bridal-updo":
        size = (1500, 1200)  # landscape pixels + Orientation=6 ⇒ displays portrait
    im = label(gradient(size, color_start, color_stop, i), "sample photo — " + (stem.split("-", 1)[1] if "-" in stem else stem).replace("-", " "))
    if stem == "g02-bridal-updo":
        ex = Image.Exif()
        ex[0x0112] = 6
        im.save(OUT / f"{stem}.jpg", quality=92, exif=ex.tobytes())
    elif stem == "g05-copper":
        ex = Image.Exif()
        ex[0x0112] = 1
        gps = ex.get_ifd(0x8825)  # GPSInfo IFD
        gps[1] = "N"
        gps[2] = (39.0, 45.0, 48.0)
        gps[3] = "W"
        gps[4] = (86.0, 23.0, 54.0)
        im.save(OUT / f"{stem}.jpg", quality=92, exif=ex.tobytes())
    else:
        im.save(OUT / f"{stem}.png", optimize=True)
    print("wrote", stem, size)
