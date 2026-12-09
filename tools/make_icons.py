"""Draws the toolbar icons: a hexagon split into shards. Run: python tools/make_icons.py"""
import math, os
from PIL import Image, ImageDraw
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'PolyShards', 'resources')
S = 1024
im = Image.new('RGBA', (S, S), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
h = [(S/2+S*.47*math.cos(math.radians(60*k-90)), S/2+S*.47*math.sin(math.radians(60*k-90))) for k in range(6)]
c, e = (S*.44, S*.56), (S*.78, S*.44)
for poly, col in (([h[0], h[1], e, c], '#ff9a4d'), ([h[1], h[2], e], '#ffc08a'), ([e, h[2], h[3], c], '#f26a1b'), ([c, h[3], h[4]], '#ff9a4d'), ([c, h[4], h[5], h[0]], '#d9530b')):
    d.polygon(poly, fill=col)
for a, b in ((h[0], c), (h[1], e), (c, e), (e, h[2]), (c, h[3]), (c, h[4])):
    d.line([a, b], fill=(0, 0, 0, 0), width=64)
for n in (16, 32, 64): im.resize((n, n), Image.LANCZOS).save(os.path.join(out, f'{n}x{n}.png'))
