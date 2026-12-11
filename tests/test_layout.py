"""Checks the shard layouts on simple letter shapes. Needs shapely.

python tests/test_layout.py
"""
import math
import os
import sys

from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'PolyShards'))
import shard_layout as sl  # noqa: E402


def arc(cx, cy, rx, ry, start, end, n=40):
    angles = [math.radians(start+(end-start)*i/n) for i in range(n+1)]
    return [(round(cx+rx*math.cos(t), 4), round(cy+ry*math.sin(t), 4)) for t in angles]


def circle(cx, cy, r):
    return arc(cx, cy, r, r, 0, 360, 80)[:-1]


SHAPES = {
    'L': ([(0, 0), (155, 0), (155, 56), (65, 56), (65, 196), (0, 196)], []),
    'E': ([(0, 0), (165, 0), (165, 54), (64, 54), (64, 75), (158, 75), (158, 122), (64, 122), (64, 142), (165, 142), (165, 196), (0, 196)], []),
    'O': (arc(105, 98, 105, 100, 0, 360, 120)[:-1], [arc(105, 98, 42, 44, 0, 360, 80)[:-1]]),
    'U': ([(0, 196), (0, 95)] + arc(97, 95, 97, 97, 180, 360) + [(194, 196), (128, 196), (128, 95)] + arc(97, 95, 31, 31, 360, 180) + [(66, 196)], []),
    'B': ([(0, 0), (110, 0)] + arc(110, 54, 74, 54, -90, 60) + arc(105, 148, 72, 48, -60, 90) + [(0, 196)],
          [[(64, 50), (100, 50)] + arc(100, 65, 16, 15, -90, 90) + [(64, 80)], [(64, 119), (95, 119)] + arc(95, 133, 16, 14, -90, 90) + [(64, 147)]]),
    'Block': ([(0, 0), (300, 0), (300, 375), (0, 375)], []),
    'Disc': (circle(150, 150, 150), []),
    'Dots': ([(0, 0), (186, 0), (186, 196), (0, 196)], [circle(105, 130, 35), circle(42, 88, 23), circle(84, 50, 23), circle(40, 24, 15)]),
}
WORD = ['B', 'L', 'U', 'B', 'B', 'E', 'O', 'Dots', 'Block', 'Disc']


def word():
    """Letters side by side as (outer, holes)."""
    out, x = [], 0
    for name in WORD:
        outer, holes = SHAPES[name]
        out.append(([(px+x, py) for px, py in outer], [[(px+x, py) for px, py in h] for h in holes]))
        x += max(p[0] for p in outer)+16
    return out, x-16


def cut_result(outer, holes, cuts, gap):
    """Shards as Fusion will build them: outline minus gap strips."""
    strips = []
    for c in cuts:
        n = math.dist(c.a, c.b)
        ux, uy = (c.b[0]-c.a[0])/n, (c.b[1]-c.a[1])/n
        line = LineString([(c.a[0]-ux*c.ext_a, c.a[1]-uy*c.ext_a), (c.b[0]+ux*c.ext_b, c.b[1]+uy*c.ext_b)])
        strips.append(line.buffer(gap/2, cap_style='flat'))
    result = Polygon(outer, holes).difference(unary_union(strips))
    return list(getattr(result, 'geoms', [result]))


def relative(cuts, outer):
    x = min(p[0] for p in outer)
    return sorted((round(c.a[0]-x, 3), round(c.a[1], 3), round(c.b[0]-x, 3), round(c.b[1], 3)) for c in cuts)


def check():
    letters, _ = word()
    assert all(Polygon(*letter).is_valid for letter in letters), 'broken test shape'
    regions = [sl.make_region(*letter) for letter in letters]
    total = 0
    for pattern in ('shards', 'slant', 'burst', 'shatter'):
        for seed in (1, 2, 3):
            for size, gap in ((80, 4), (55, 3), (110, 8)):
                for unique in (True, False):
                    cfg = sl.Settings(pattern=pattern, seed=seed, size=size, gap=gap, min_width=size*.3, center=(0, 0), tries=2, unique=unique)
                    results = sl.layout_all(regions, cfg)
                    for name, (outer, holes), (shards, cuts) in zip(WORD, letters, results):
                        area = Polygon(outer, holes).area
                        assert abs(sum(sl.region_area(s) for s in shards)-area) < 1e-6*area, (name, 'area')
                        assert len(cut_result(outer, holes, cuts, gap)) == len(shards), (pattern, seed, size, name, 'shard count')
                        assert max(sl.region_area(s) for s in shards) < 4*size*size, (pattern, seed, size, name, 'shard left uncut')
                        total += len(shards)
                    bs = [relative(r[1], letter[0]) for n, r, letter in zip(WORD, results, letters) if n == 'B']
                    assert (bs[0] == bs[1] == bs[2]) is not unique, (pattern, seed, size, 'unique letters')
    print('ok, %d shards checked' % total)


if __name__ == '__main__':
    check()
