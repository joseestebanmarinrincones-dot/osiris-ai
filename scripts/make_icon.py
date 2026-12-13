"""Genera el icono de Osiris sin depender de recursos externos."""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
ASSETS.mkdir(parents=True, exist_ok=True)

SIZE = 1024
CYAN = (72, 220, 255)
CYAN_SOFT = (35, 150, 210)
AMBER = (255, 178, 72)
DARK = (4, 13, 26, 255)


def rounded_background() -> Image.Image:
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    margin = 36
    radius = 210
    # Sombra exterior.
    shadow = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle(
        (margin - 12, margin - 6, SIZE - margin + 12, SIZE - margin + 18),
        radius=radius + 12,
        fill=(0, 0, 0, 190),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(26))
    image.alpha_composite(shadow)

    # Fondo con degradado vertical.
    bg = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bg)
    for y in range(margin, SIZE - margin):
        t = (y - margin) / (SIZE - 2 * margin)
        r = int(5 + 3 * t)
        g = int(18 + 12 * t)
        b = int(32 + 22 * t)
        bd.line((margin, y, SIZE - margin, y), fill=(r, g, b, 255))
    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (margin, margin, SIZE - margin, SIZE - margin), radius=radius, fill=255
    )
    image.paste(bg, (0, 0), mask)

    # Rejilla sutil.
    grid = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    for i in range(0, SIZE, 54):
        gd.line((margin, i, SIZE - margin, i), fill=(60, 180, 220, 12), width=1)
        gd.line((i, margin, i, SIZE - margin), fill=(60, 180, 220, 12), width=1)
    image.alpha_composite(Image.composite(grid, Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0)), mask))

    border = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    bdr = ImageDraw.Draw(border)
    bdr.rounded_rectangle(
        (margin, margin, SIZE - margin, SIZE - margin),
        radius=radius,
        outline=(80, 220, 255, 135),
        width=4,
    )
    image.alpha_composite(border)
    return image


def ring_layer() -> Image.Image:
    layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    cx = cy = SIZE // 2
    # Anillos segmentados exteriores.
    specs = [
        (390, 5, 9, -25, 235, 170),
        (350, 3, 28, 115, 310, 120),
        (312, 2, 16, 15, 155, 90),
        (275, 2, 9, 190, 330, 160),
    ]
    for radius, width, segments, start, end, alpha in specs:
        span = end - start
        step = span / segments
        for i in range(segments):
            a0 = start + i * step + 3
            a1 = start + (i + 1) * step - 3
            d.arc(
                (cx - radius, cy - radius, cx + radius, cy + radius),
                a0,
                a1,
                fill=(*CYAN, alpha),
                width=width,
            )
    # Anillo continuo fino.
    d.ellipse((cx - 240, cy - 240, cx + 240, cy + 240), outline=(90, 230, 255, 70), width=2)
    d.ellipse((cx - 206, cy - 206, cx + 206, cy + 206), outline=(90, 230, 255, 35), width=1)
    # Marcas radiales.
    for angle in range(0, 360, 15):
        rad = math.radians(angle)
        r0 = 402
        r1 = 424 if angle % 45 == 0 else 414
        d.line(
            (cx + r0 * math.cos(rad), cy + r0 * math.sin(rad), cx + r1 * math.cos(rad), cy + r1 * math.sin(rad)),
            fill=(*CYAN, 150 if angle % 45 == 0 else 70),
            width=3 if angle % 45 == 0 else 1,
        )
    # Acentos ámbar.
    d.arc((cx - 330, cy - 330, cx + 330, cy + 330), 202, 238, fill=(*AMBER, 190), width=3)
    d.arc((cx - 330, cy - 330, cx + 330, cy + 330), 22, 58, fill=(*AMBER, 190), width=3)
    return layer


def core_layer() -> Image.Image:
    layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    cx = cy = SIZE // 2
    # Hexágono interior.
    points = []
    for i in range(6):
        a = math.radians(60 * i - 90)
        points.append((cx + 168 * math.cos(a), cy + 168 * math.sin(a)))
    d.polygon(points, outline=(*CYAN, 120), width=3)
    points_inner = []
    for i in range(6):
        a = math.radians(60 * i - 90)
        points_inner.append((cx + 128 * math.cos(a), cy + 128 * math.sin(a)))
    d.polygon(points_inner, outline=(*CYAN, 55), width=2)

    # Núcleo luminoso.
    core = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    cd = ImageDraw.Draw(core)
    for r in range(115, 8, -1):
        t = 1 - r / 115
        alpha = int(8 + 120 * (t**2))
        cd.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(70, 225, 255, alpha))
    core = core.filter(ImageFilter.GaussianBlur(10))
    layer.alpha_composite(core)

    d = ImageDraw.Draw(layer)
    d.ellipse((cx - 62, cy - 62, cx + 62, cy + 62), fill=(188, 250, 255, 235))
    d.ellipse((cx - 46, cy - 46, cx + 46, cy + 46), fill=(230, 255, 255, 255))
    d.ellipse((cx - 24, cy - 24, cx + 24, cy + 24), fill=(255, 255, 255, 255))
    # Cruz de mira.
    for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0)):
        d.line((cx + dx * 74, cy + dy * 74, cx + dx * 96, cy + dy * 96), fill=(*CYAN, 180), width=3)
    return layer


def build() -> None:
    base = rounded_background()
    rings = ring_layer().filter(ImageFilter.GaussianBlur(0.6))
    base.alpha_composite(rings)

    glow = ring_layer().filter(ImageFilter.GaussianBlur(12))
    glow.putalpha(glow.getchannel("A").point(lambda a: int(a * 0.55)))
    base.alpha_composite(glow)
    base.alpha_composite(core_layer())

    # Brillo general del reactor.
    halo = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    hd = ImageDraw.Draw(halo)
    hd.ellipse((SIZE // 2 - 250, SIZE // 2 - 250, SIZE // 2 + 250, SIZE // 2 + 250), fill=(40, 210, 255, 40))
    halo = halo.filter(ImageFilter.GaussianBlur(55))
    base = Image.alpha_composite(base, halo)

    icon = base.resize((512, 512), Image.LANCZOS)
    icon.save(ASSETS / "icon.png")
    icon.save(ASSETS / "icon_small.png", sizes=[(128, 128)])
    icon.save(
        ASSETS / "icon.ico",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print("Iconos generados en", ASSETS)


if __name__ == "__main__":
    build()
