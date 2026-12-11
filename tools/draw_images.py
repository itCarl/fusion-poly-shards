"""Draws the README images and the example motifs. Needs shapely and matplotlib.

python tools/draw_images.py

The cuts come from the same code the add-in uses; only the glow is painted.
"""
import colorsys
import math
import os
import sys

from matplotlib.font_manager import FontProperties
from matplotlib.textpath import TextPath
from shapely.geometry import Polygon

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path[:0] = [os.path.join(ROOT, 'PolyShards'), os.path.join(ROOT, 'tests')]
import shard_layout as sl  # noqa: E402
from test_layout import arc, circle, cut_result  # noqa: E402

WARM = [(255, 214, 92), (255, 150, 40), (255, 92, 30)]


def star(cx, cy, r1, r2, n):
    return [(cx+(r2 if k % 2 else r1)*math.sin(math.pi*k/n), cy+(r2 if k % 2 else r1)*math.cos(math.pi*k/n)) for k in range(2*n)]


def heart(size):
    pts = []
    for k in range(160):
        t = 2*math.pi*k/160
        pts.append((size*(16*math.sin(t)**3)/34, size*(13*math.cos(t)-5*math.cos(2*t)-2*math.cos(3*t)-math.cos(4*t))/34))
    return pts


# every motif is a list of (outer, holes, colours)
GREEN = [(120, 255, 120), (30, 215, 95), (10, 170, 110)]
MOTIFS = {
    'tree': [
        ([(0, 345), (72, 248), (40, 248), (106, 158), (66, 158), (145, 55), (-145, 55), (-66, 158), (-106, 158), (-40, 248), (-72, 248)], [], GREEN),
        ([(-28, 0), (28, 0), (28, 46), (-28, 46)], [], [(255, 150, 60), (230, 110, 40)]),
        (star(0, 378, 40, 18, 5), [], [(255, 235, 130), (255, 205, 60)])],
    'heart': [(heart(330), [], [(255, 120, 150), (255, 50, 90), (205, 20, 85)])],
    'bolt': [([(30, 380), (-120, 170), (-22, 170), (-70, 0), (130, 232), (28, 232), (112, 380)], [], [(255, 245, 140), (255, 205, 40), (255, 150, 20)])],
    'ghost': [(arc(0, 225, 130, 135, 0, 180, 60) + [(-130, 10), (-87, 52), (-43, 10), (0, 52), (43, 10), (87, 52), (130, 10)],
               [arc(-48, 230, 24, 32, 0, 360, 50)[:-1], arc(48, 230, 24, 32, 0, 360, 50)[:-1]], [(190, 225, 255), (110, 170, 255), (140, 100, 255)])],
    'rocket': [
        (arc(-110, 240, 180, 145, 52.33, 0, 16) + [(70, 110), (-70, 110)] + arc(110, 240, 180, 145, 180, 127.67, 16)[:-1],
         [circle(0, 245, 30)], [(235, 245, 255), (130, 190, 255), (80, 130, 255)]),
        ([(78, 205), (140, 110), (140, 40), (78, 102)], [], [(255, 90, 90), (235, 40, 70)]),
        ([(-78, 205), (-140, 110), (-140, 40), (-78, 102)], [], [(255, 90, 90), (235, 40, 70)]),
        ([(-48, 102), (48, 102), (26, 40), (0, 0), (-26, 40)], [], WARM)],
    'mug': [
        ([(-120, 0), (80, 0), (80, 250), (-120, 250)], [], [(255, 190, 90), (255, 140, 40), (235, 100, 25)]),
        ([(88, 215)] + arc(88, 130, 85, 85, 90, -90, 40) + [(88, 85)] + arc(88, 130, 42, 45, -90, 90, 30), [], [(255, 170, 70), (235, 110, 30)]),
        ([(-120, 258), (80, 258)] + arc(62, 290, 40, 40, -50, 110, 20) + arc(-18, 318, 52, 48, 20, 160, 24) + arc(-100, 290, 40, 40, 70, 230, 20), [], [(255, 255, 245), (255, 240, 205)])],
}


def text(word, size):
    """Letters of a word as (outer, holes). Montserrat (OFL) when installed, otherwise DejaVu Sans."""
    path = TextPath((0, 0), word, size=size*10, prop=FontProperties(family=['Montserrat', 'DejaVu Sans'], weight=800))
    rings = [[(float(x)/10, float(y)/10) for x, y in poly[:-1]] for poly in path.to_polygons(closed_only=True)]
    rings = [[p for k, p in enumerate(r) if math.dist(p, r[k-1]) > .05] for r in rings]
    polys = [Polygon(r) for r in rings]
    out = []
    for i, p in enumerate(polys):
        if sum(q.contains(p.representative_point()) for j, q in enumerate(polys) if j != i and q.area > p.area) % 2 == 0:
            holes = [rings[j] for j, q in enumerate(polys) if j != i and q.area < p.area and p.contains(Polygon(q.exterior).buffer(-.1))]
            out.append((rings[i], holes))
    return sorted(out, key=lambda s: min(p[0] for p in s[0]))


def move(shape, dx, dy):
    return [(x+dx, y+dy) for x, y in shape[0]], [[(x+dx, y+dy) for x, y in h] for h in shape[1]]


def mix(stops, t):
    t = max(0, min(.9999, t))*(len(stops)-1)
    a, b, f = stops[int(t)], stops[int(t)+1], t % 1
    return tuple(a[i]+(b[i]-a[i])*f for i in range(3))


def rainbow(t):
    return tuple(255*c for c in colorsys.hsv_to_rgb(t % 1, .8, 1))


class Canvas:
    def __init__(self, width, height):
        self.w, self.h, self.shards, self.labels = width, height, [], []

    def add(self, shapes, cfg, colour):
        """Cuts the shapes and lights every shard; colour(x, y) gets shard centres as 0..1 of the group."""
        regions = [sl.make_region(*s) for s in shapes]
        xs, ys = [p[0] for s in shapes for p in s[0]], [p[1] for s in shapes for p in s[0]]
        for shape, (_, cuts) in zip(shapes, sl.layout_all(regions, cfg)):
            for k, p in enumerate(cut_result(*shape, cuts, cfg.gap)):
                c = p.centroid
                rgb = colour((c.x-min(xs))/(max(xs)-min(xs)), (c.y-min(ys))/(max(ys)-min(ys)))
                light = 1-.13*((k*7) % 3)/2
                d = ''.join('M'+' '.join('%.1f,%.1f' % (x, self.h-y) for x, y in list(r.simplify(.05).coords)[:-1])+'Z' for r in (p.exterior, *p.interiors))
                self.shards.append('<path fill="#%02x%02x%02x" d="%s"/>' % (*(int(v*light) for v in rgb), d))

    def label(self, x, y, content, size=24):
        self.labels.append('<text x="%d" y="%d" font-size="%d">%s</text>' % (x, self.h-y, size, content))

    def save(self, name):
        glow = '<filter id="g" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="16"/></filter>'
        with open(os.path.join(ROOT, 'docs', name), 'w', encoding='utf-8', newline='\n') as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d"><defs>%s<g id="s" fill-rule="evenodd">%s</g></defs>\n'
                    '<rect width="100%%" height="100%%" rx="18" fill="#15161b"/><use href="#s" filter="url(#g)" opacity=".6"/><use href="#s"/>\n'
                    '<g fill="#b9bcc8" font-family="Segoe UI, Helvetica, Arial, sans-serif" text-anchor="middle">%s</g></svg>\n'
                    % (self.w, self.h, glow, '\n'.join(self.shards), ''.join(self.labels)))


def hero():
    letters = text('POLY', 330)
    second = text('SHARDS', 330)
    width = max(p[0] for s in second for p in s[0])
    shift = (width-max(p[0] for s in letters for p in s[0]))/2
    c = Canvas(int(width)+120, 720)
    c.add([move(s, 60+shift, 390) for s in letters] + [move(s, 50, 85) for s in second],
          sl.Settings(size=88, gap=5, min_width=26, tries=10, seed=4), lambda x, y: rainbow(.02+.82*x))
    c.save('hero.svg')


def motifs():
    c = Canvas(1400, 1060)
    for i, (name, parts) in enumerate(MOTIFS.items()):
        ys = [p[1] for outer, _, _ in parts for p in outer]
        cx, cy = 240+460*(i % 3), (800 if i < 3 else 290)
        dy = cy-(min(ys)+max(ys))/2
        for k, (outer, holes, stops) in enumerate(parts):
            size = 74 if k == 0 else 62
            c.add([move((outer, holes), cx, dy)], sl.Settings(size=size, gap=5, min_width=18, tries=12, seed=3+k), lambda x, y, s=stops: mix(s, 1-y))
        write_motif(name, parts)
    c.save('motifs.svg')


def write_motif(name, parts):
    """Uncut motif as SVG, ready for Insert SVG in Fusion."""
    pts = [p for outer, _, _ in parts for p in outer]
    x0, y1 = min(p[0] for p in pts), max(p[1] for p in pts)
    d = ['<path d="%s"/>' % ''.join('M'+' '.join('%.2f,%.2f' % (x-x0, y1-y) for x, y in r)+'Z' for r in [outer]+holes) for outer, holes, _ in parts]
    w, h = max(p[0] for p in pts)-x0, y1-min(p[1] for p in pts)
    with open(os.path.join(ROOT, 'docs', 'motifs', name+'.svg'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('<svg xmlns="http://www.w3.org/2000/svg" width="%.0f" height="%.0f" viewBox="0 0 %.0f %.0f" fill-rule="evenodd">\n%s\n</svg>\n' % (w, h, w, h, '\n'.join(d)))


def patterns():
    c = Canvas(1860, 520)
    outer, holes, stops = MOTIFS['heart'][0]
    for i, (pattern, label) in enumerate((('shards', 'Shards'), ('slant', 'Slant'), ('burst', 'Burst'), ('shatter', 'Shatter'))):
        cx = 240+460*i
        cfg = sl.Settings(pattern=pattern, size=78, gap=5, min_width=18, tries=12, seed=2, center=(cx, 290), reach=200, growth=.6)
        c.add([move((outer, holes), cx, 290)], cfg, lambda x, y: mix(stops, 1-y))
        c.label(cx, 36, label, 30)
    c.save('patterns.svg')


def options():
    c = Canvas(1500, 640)
    bolt = MOTIFS['bolt'][0]
    for i, size in enumerate((45, 70, 110)):
        cx = 170+275*i
        c.add([move(bolt[:2], cx, 210)], sl.Settings(size=size, gap=5, min_width=size*.28, tries=10), lambda x, y: mix(bolt[2], 1-y))
        c.label(cx-40, 155, ('small', 'medium', 'large')[i])
    c.label(405, 50, 'Shard size', 30)
    word = text('EEE', 250)
    for row, unique in enumerate((False, True)):
        base = 405-235*row
        c.add([move(s, 930, base) for s in word], sl.Settings(size=62, gap=5, min_width=20, tries=10, unique=unique), lambda x, y: mix(WARM, x))
        c.label(1180, base-40, 'Unique letters on' if unique else 'Unique letters off')
    c.label(1180, 50, 'Repeated letters', 30)
    c.save('options.svg')


if __name__ == '__main__':
    for draw in (hero, motifs, patterns, options):
        draw()
