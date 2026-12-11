"""Checks the base board layout: LED holes, strip pieces, wire channels and paper template. Needs shapely.

python tests/test_board.py
"""
import os
import sys
import xml.etree.ElementTree as ET

from shapely.geometry import Polygon

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'PolyShards'))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
import board_layout as bl  # noqa: E402
import shard_layout as sl  # noqa: E402
from test_layout import SHAPES, cut_result  # noqa: E402

HOLE, PIECE_W, PIECE_L, WALL, GAP = 6.0, 10.5, 17.0, 1.6, 3.0


def check():
    names = ['B', 'L', 'U', 'O', 'E', 'Dots', 'Block']
    letters, x = [], 0.0
    for n in names:      # letters side by side, scaled to a 300 mm wide word-ish sign
        outer, holes = SHAPES[n]
        dx = x - min(p[0] for p in outer)
        letters.append(([(p[0]+dx, p[1]) for p in outer], [[(p[0]+dx, p[1]) for p in h] for h in holes]))
        x = max(p[0] for p in letters[-1][0]) + 25
    regions = [sl.make_region(*s) for s in letters]
    placed = total = 0
    for pattern in ('shards', 'shatter'):
        cfg = sl.Settings(pattern=pattern, size=70, gap=GAP, min_width=22, seed=2, tries=2, center=(x/2, 98), reach=x/2)
        results = sl.layout_all(regions, cfg)
        shapes = [(r, s, c) for r, (s, c) in zip(regions, results)]
        plan, missing = bl.plan_board(shapes, GAP, margin=10, radius=8, hole=HOLE, piece_width=PIECE_W, piece_length=PIECE_L,
                                      led_margin=WALL, clearance=.2, pocket=1.5, recess=1, channel_width=PIECE_W, channel_depth=2.5,
                                      outline=pattern == 'shatter')
        # every LED hole lies inside the chamber of a real shard (shard minus half gap and wall)
        real = [p for (outer, holes), (_, cuts) in zip(letters, results) for p in cut_result(outer, holes, cuts, GAP)]
        for led in plan['leds']:
            hole = Polygon(bl.rect_corners(led[0], led[1], HOLE, HOLE, led[4]))
            assert any(p.buffer(-WALL+.05).contains(hole) for p in real), (pattern, 'LED hole outside a chamber', led)
        placed += len(plan['leds'])
        total += len(plan['leds']) + len(missing)
        # one channel per piece; the first starts at the board edge, each next one starts at the previous out-pads
        chans = plan['channels']
        assert len(chans) == len(plan['leds'])
        board = Polygon(plan['outline'][0]) if plan['outline'] else Polygon([(x, y) for x in plan['box'][0::2] for y in plan['box'][1::2]]).convex_hull
        assert board.exterior.distance(Polygon(bl.rect_corners(chans[0][0][0], chans[0][0][1], .01, .01, 0))) < PIECE_W+.01, 'feed not at edge'
        for i, led in enumerate(plan['leds']):
            a, b = bl.pad_points(led)
            assert chans[i][1] == a and (i+1 == len(chans) or chans[i+1][0] == b), (pattern, 'channel does not meet the pads', i)
            assert board.contains(Polygon(bl.rect_corners(*led))), (pattern, 'strip piece off the board', i)
        # template is valid SVG with a 1:1 mm page
        root = ET.fromstring(bl.template_svg(plan, scale=1.0))
        assert root.get('width').endswith('mm')
        assert len([e for e in root.iter() if e.tag.endswith('polygon')]) >= 2*len(plan['leds'])
    assert placed >= .8*total, ('too few LED holes', placed, total)
    print('ok, %d of %d LED holes placed' % (placed, total))


if __name__ == '__main__':
    check()
