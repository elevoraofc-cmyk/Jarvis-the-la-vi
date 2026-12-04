"""Desenha uma Display com PIL (testes e pré-visualização sem interface gráfica)."""
from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont


def _font(size=13):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/segoeui.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except Exception:
            pass
    return ImageFont.load_default()



def draw_display(D, img: Image.Image | None = None, trash=None, hands=None, title: str = "") -> Image.Image:
    W, H = D.W, D.H
    if img is None:
        img = Image.new("RGB", (W, H), (4, 5, 7))
        g = ImageDraw.Draw(img, "RGBA")
        for y in range(0, H, 4):
            a = int(16 * (1 - y / H))
            g.rectangle([0, y, W, y + 4], fill=(150, 160, 175, a))
    d = ImageDraw.Draw(img, "RGBA")
    for (x0, y0, x1, y1, ax) in D.grid:
        d.line([x0, y0, x1, y1], fill=(190, 200, 214, 52 if ax else 24), width=1)
    for (cx, cy, rx, ry, a) in D.shadows:
        d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=(0, 0, 0, int(255 * a)))
    for i in range(len(D.poly)):
        pts = [tuple(p) for p in D.poly[i]]
        fa = int(D.fill[i][3])
        if fa:
            d.polygon(pts, fill=tuple(int(v) for v in D.fill[i]))
        d.line(pts + [pts[0]], fill=tuple(int(v) for v in D.edge[i]), width=max(1, int(round(D.ew[i]))))
    for (pts, col, w, closed) in D.lines:
        if len(pts) >= 2:
            d.line([tuple(p) for p in pts] + ([tuple(pts[0])] if closed else []), fill=col, width=max(1, int(w)))
    for (pts, w, col) in D.points:
        r = max(1.0, w / 2)
        for x, y in pts:
            d.ellipse([x - r, y - r, x + r, y + r], fill=col)
    for (x0, y0, x1, y1, c) in D.brackets:
        L = max(8, min(22, (x1 - x0) * 0.25, (y1 - y0) * 0.25))
        for (ax, ay, sx, sy) in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
            d.line([ax, ay, ax + sx * L, ay], fill=(*c, 255), width=2)
            d.line([ax, ay, ax, ay + sy * L], fill=(*c, 255), width=2)
    for (txt, x, y, c) in D.labels:
        d.text((x - 3.4 * len(txt), y - 8), txt, fill=(*c[:3], 255), font=_font(13))
    if trash is not None:
        draw_trash(d, trash)
    if hands:
        for (x, y, pinched) in hands:
            r = 9 if pinched else 14
            d.ellipse([x - r, y - r, x + r, y + r], outline=(57, 217, 138, 255) if pinched else (0, 212, 255, 255), width=2)
    if title:
        d.text((10, 8), title, fill=(0, 212, 255, 255), font=_font(14))
    return img


def draw_trash(d: ImageDraw.ImageDraw, tr) -> None:
    x, y, w, h = tr["rect"]
    lid = tr["lid"]
    col = (255, 96, 72) if lid > 0.5 else (0, 212, 255)
    d.rectangle([x + w * .14, y + h * .30, x + w * .86, y + h], outline=(*col, 255), fill=(0, 30, 45, 200), width=2)
    for k in range(1, 4):
        xx = x + w * (.14 + .72 * k / 4)
        d.line([xx, y + h * .4, xx, y + h * .92], fill=(*col, 150))
    cx = x + w * .14
    cy = y + h * .30
    import math
    ang = math.radians(lid * 70)
    L = w * .72
    d.line([cx, cy, cx + L * math.cos(ang), cy - L * math.sin(ang)], fill=(*col, 255), width=3)
