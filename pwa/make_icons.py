# Fabrique les icônes de l'appli (soleil bas sur l'horizon : l'heure dorée). À relancer seulement pour changer le dessin.
import math, sys
from PIL import Image, ImageDraw
out = sys.argv[1] if len(sys.argv) > 1 else "."
BG, SUN, LINE = (23, 33, 30), (226, 166, 64), (228, 236, 232)

def icon(size, maskable):
    S = size * 4
    im = Image.new("RGB", (S, S), BG)
    d = ImageDraw.Draw(im)
    k = 0.72 if maskable else 0.9            # le dessin reste dans la zone sûre des icônes adaptatives
    c, hy, r = S / 2, S / 2 + S * 0.12 * k, S * 0.24 * k
    d.pieslice([c - r, hy - r, c + r, hy + r], 180, 360, fill=SUN)
    for a in (200, 235, 270, 305, 340):
        t = math.radians(a)
        d.line([c + math.cos(t) * r * 1.3, hy + math.sin(t) * r * 1.3, c + math.cos(t) * r * 1.75, hy + math.sin(t) * r * 1.75], fill=SUN, width=int(S * 0.035 * k))
    w = S * 0.04 * k
    d.rounded_rectangle([c - r * 1.9, hy + w * 0.6, c + r * 1.9, hy + w * 1.6], radius=w / 2, fill=LINE)
    d.rounded_rectangle([c - r * 1.2, hy + w * 2.6, c + r * 1.2, hy + w * 3.6], radius=w / 2, fill=LINE)
    return im.resize((size, size), Image.LANCZOS)

for n in (192, 512):
    icon(n, False).save(f"{out}/icon-{n}.png")
    icon(n, True).save(f"{out}/icon-maskable-{n}.png")
icon(180, False).save(f"{out}/apple-touch-icon.png")
print("Icônes OK")
