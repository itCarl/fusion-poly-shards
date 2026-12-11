"""Shard layout: splits a flat outline into low-poly shards with straight cuts.

Pure Python, no Fusion imports, so it can be tested outside Fusion.
Unit-agnostic: all lengths use the unit of the input outline.
A region is a list of rings. Each ring is a list of (x, y, is_cut); is_cut marks the edge that
starts at this vertex as an earlier cut. Material is always left of a ring
(outer ring counter-clockwise, holes clockwise).
"""
import math
import random
from dataclasses import dataclass

HARD_TURN = 12.0    # degrees; sharper vertices count as corners
MIN_ANGLE = 33.0    # smallest angle between a cut and the outline
MAX_ANGLE = 155.0   # flatter angles make the gap run along the outline
NOTCH = 295.0       # interior angle of deep notches (waist of a B)


@dataclass
class Settings:
    pattern: str = 'shards'      # shards | slant | burst | shatter
    size: float = 80.0           # typical shard edge length
    min_width: float = 25.0      # smallest allowed short side of a shard
    gap: float = 4.0
    irregularity: float = 0.5    # 0..1
    angle_a: float = 62.0        # slant: main direction, degrees
    angle_b: float = -35.0       # slant: second direction, degrees
    center: tuple = (0.0, 0.0)   # burst and shatter centre
    growth: float = 0.5          # burst, shatter: 0 = same size everywhere, 1 = strong growth outwards
    reach: float = 1000.0        # burst, shatter: distance at which the full size is reached
    seed: int = 1
    tries: int = 4
    unique: bool = True          # same letters: True = different cuts each time, False = identical cuts


@dataclass
class Cut:
    a: tuple
    b: tuple
    ext_a: float    # how far the gap must run past the end to leave the outline cleanly
    ext_b: float


def ring_area(r):
    return sum(r[i-1][0]*r[i][1] - r[i][0]*r[i-1][1] for i in range(len(r))) / 2


def region_area(rings):
    return sum(ring_area(r) for r in rings)


def contains(ring, x, y):
    inside = False
    for i in range(len(ring)):
        x1, y1 = ring[i-1][:2]
        x2, y2 = ring[i][:2]
        if (y1 > y) != (y2 > y) and x < (x2-x1)*(y-y1)/(y2-y1) + x1:
            inside = not inside
    return inside


def make_region(outer, holes=()):
    """Region from plain (x, y) point lists in any orientation."""
    def clean(pts, ccw):
        out = []
        for p in pts:
            if not out or math.dist(p[:2], out[-1][:2]) > 1e-6:
                out.append((p[0], p[1], False))
        if len(out) > 1 and math.dist(out[0][:2], out[-1][:2]) <= 1e-6:
            out.pop()
        return out if (ring_area(out) > 0) == ccw else out[::-1]
    return [clean(outer, True)] + [clean(h, False) for h in holes]


def hull(pts):
    pts = sorted(set((p[0], p[1]) for p in pts))
    if len(pts) < 3:
        return pts
    def half(seq):
        h = []
        for p in seq:
            while len(h) > 1 and (h[-1][0]-h[-2][0])*(p[1]-h[-2][1]) - (h[-1][1]-h[-2][1])*(p[0]-h[-2][0]) <= 0:
                h.pop()
            h.append(p)
        return h[:-1]
    return half(pts) + half(reversed(pts))


def shape_quality(rings):
    """(convexity 0..1, short side, aspect ratio 0..1) of a region."""
    h = hull(rings[0])
    best = None
    for i in range(len(h)):
        ux, uy = h[i][0]-h[i-1][0], h[i][1]-h[i-1][1]
        n = math.hypot(ux, uy)
        if n < 1e-9:
            continue
        ux, uy = ux/n, uy/n
        s = [p[0]*ux + p[1]*uy for p in h]
        t = [p[1]*ux - p[0]*uy for p in h]
        w, d = max(s)-min(s), max(t)-min(t)
        if best is None or w*d < best[0]:
            best = (w*d, min(w, d), max(w, d))
    if best is None:
        return 0, 0, 0
    return region_area(rings)/max(ring_area(h), 1e-9), best[1], best[1]/max(best[2], 1e-9)


def inscribed_diameter(rings, precision=0.03):
    """Diameter of the largest circle that fits into the region (grid refinement)."""
    edges = [(r[i-1][0], r[i-1][1], r[i][0], r[i][1]) for r in rings for i in range(len(r))]

    def dist(x, y):
        best = 1e18
        for x1, y1, x2, y2 in edges:
            dx, dy = x2-x1, y2-y1
            q = dx*dx + dy*dy
            t = 0 if q == 0 else max(0, min(1, ((x-x1)*dx + (y-y1)*dy)/q))
            best = min(best, (x1+t*dx-x)**2 + (y1+t*dy-y)**2)
        inside = sum(contains(r, x, y) for r in rings) % 2 == 1
        return math.sqrt(best) if inside else -math.sqrt(best)

    xs, ys = [p[0] for p in rings[0]], [p[1] for p in rings[0]]
    w, h = max(xs)-min(xs), max(ys)-min(ys)
    step = min(w, h)/4 or 1e-6
    cells = [(min(xs)+step*(i+.5), min(ys)+step*(j+.5)) for i in range(int(w/step)+1) for j in range(int(h/step)+1)]
    best = 0
    goal = precision*min(w, h)
    while cells and step > goal:
        scored = [(dist(x, y), x, y) for x, y in cells]
        best = max(best, max(scored)[0])
        step /= 2
        reach = step*1.4143*2
        cells = [(x+sx*step/2, y+sy*step/2) for d, x, y in scored if d+reach > best+goal/2 for sx in (-1, 1) for sy in (-1, 1)]
    return 2*best


def _between(ax, ay, bx, by):
    return math.degrees(math.acos(max(-1, min(1, ax*bx + ay*by))))


def _candidates(rings, target_side, cfg):
    """Possible cut ends: (x, y, weight, dir_prev, dir_next, interior angle, on_cut, ring, edge index, is_vertex)."""
    out = []
    step = target_side*.16
    for ri, r in enumerate(rings):
        n = len(r)
        geo = []
        for i in range(n):
            x, y = r[i][:2]
            x2, y2 = r[(i+1) % n][:2]
            length = math.hypot(x2-x, y2-y) or 1e-12
            geo.append(((x2-x)/length, (y2-y)/length, length))
        hard = []   # (index, margin)
        for i in range(n):
            px, py, _ = geo[i-1]
            nx, ny, _ = geo[i]
            turn = math.degrees(math.atan2(px*ny - py*nx, px*nx + py*ny))
            change = r[i-1][2] != r[i][2]
            on_cut = r[i-1][2] or r[i][2]
            if not change and abs(turn) < HARD_TURN:
                continue
            interior = 180-turn
            margin = max(cfg.gap*1.6, target_side*(.36 if interior > NOTCH else .13))
            hard.append((i, margin))
            if not on_cut:
                x, y = r[i][:2]
                out.append((x, y, 1.1 if turn < 0 else .35, (-px, -py), (nx, ny), interior, False, ri, i, True))
        runs = [(hard[k], hard[(k+1) % len(hard)]) for k in range(len(hard))] if hard else [((0, 0), (0, 0))]
        for (i0, m0), (i1, m1) in runs:
            idx, k = [], i0
            while True:
                idx.append(k)
                k = (k+1) % n
                if k == i1:
                    break
            total = sum(geo[k][2] for k in idx)
            free = total-m0-m1
            if free <= 0:
                continue
            count = int(free/step)+1
            stops = [m0 + free*(c+.5)/count for c in range(count)]
            pos, s = 0.0, 0
            for k in idx:
                ux, uy, length = geo[k]
                while s < count and stops[s] <= pos+length:
                    t = stops[s]-pos
                    out.append((r[k][0]+ux*t, r[k][1]+uy*t, .12 if len(idx) > 2 else 0.0, (-ux, -uy), (ux, uy), 180.0, r[k][2], ri, k, False))
                    s += 1
                pos += length
    return out


def _visible(edges, a, b):
    """True when the segment a-b touches no outline edge except at its own ends."""
    ax, ay, bx, by = a[0], a[1], b[0], b[1]
    dx, dy = bx-ax, by-ay
    length = math.hypot(dx, dy)
    eps = 1e-7
    for x1, y1, x2, y2 in edges:
        s1 = (dx*(y1-ay) - dy*(x1-ax))/length
        s2 = (dx*(y2-ay) - dy*(x2-ax))/length
        if (s1 > eps and s2 > eps) or (s1 < -eps and s2 < -eps):
            continue
        if abs(s1) <= eps and abs(s2) <= eps:
            t1 = ((x1-ax)*dx + (y1-ay)*dy)/length
            t2 = ((x2-ax)*dx + (y2-ay)*dy)/length
            if max(t1, t2) > eps and min(t1, t2) < length-eps:
                return False
            continue
        f = s1/(s1-s2)
        t = ((x1+(x2-x1)*f-ax)*dx + (y1+(y2-y1)*f-ay)*dy)/length
        if 1e-5*length < t < length*(1-1e-5):
            return False
    return True


def _has_clearance(edges, a, b, clear):
    """False when the cut passes close to an outline corner, which would leave a fragile web."""
    dx, dy = b[0]-a[0], b[1]-a[1]
    length = math.hypot(dx, dy)
    ux, uy = dx/length, dy/length
    low, high = 1.7*clear, length-1.7*clear
    for x, y, _, _ in edges:
        t = (x-a[0])*ux + (y-a[1])*uy
        if low < t < high and abs((y-a[1])*ux - (x-a[0])*uy) < clear:
            return False
    return True


def _split(rings, a, b):
    """Cut the region along a-b. Returns one region (cut opened a hole) or several."""
    ra, rb = a[7], b[7]

    def walk(ring, start, end):
        """Vertices from cut end `start` to cut end `end` along the ring, both included."""
        n = len(ring)
        out = [(start[0], start[1], ring[start[8]][2])]
        k = (start[8]+1) % n
        stop = end[8] if end[9] else (end[8]+1) % n
        same_edge = start[8] == end[8] and not end[9]
        if same_edge:
            ahead = math.dist(ring[start[8]][:2], end[:2]) > math.dist(ring[start[8]][:2], start[:2])
            if ahead:
                return out + [(end[0], end[1], True)]
        first = True
        while first or k != stop:
            if k == stop and not same_edge:
                break
            first = False
            out.append(ring[k])
            k = (k+1) % n
        return out + [(end[0], end[1], True)]

    rest = [r for i, r in enumerate(rings) if i not in (ra, rb)]
    if ra == rb:
        new = [walk(rings[ra], a, b), walk(rings[ra], b, a)]
    else:
        new = [walk(rings[ra], a, a) + walk(rings[rb], b, b)]
    rings = new + rest
    outers = [r for r in rings if ring_area(r) > 0]
    holes = [r for r in rings if ring_area(r) <= 0]
    regions = [[o] for o in outers]
    for h in holes:
        owner = [g for g in regions if contains(g[0], (h[0][0]+h[1][0])/2, (h[0][1]+h[1][1])/2)]
        if not owner:
            return None
        min(owner, key=lambda g: ring_area(g[0])).append(h)
    return regions


def _near(a, b):
    d = abs(a-b) % 180
    return min(d, 180-d)


def _side_at(cfg, dist):
    """Target shard side at a distance from the burst/shatter centre."""
    f = min(1, dist/max(cfg.reach, 1e-9))
    return cfg.size*(1 - (.5 if cfg.pattern == 'burst' else .7)*cfg.growth*(1-f))


_web_cache = {}


def _web(cfg):
    """Shatter: irregular spider web around the centre as (ray angles, ring radii per ray).

    Rays leave the centre at uneven angles; rings sit wider apart further out and wobble per ray,
    so ring chords and ray pieces form the cracks of a shattered pane."""
    key = (cfg.seed, cfg.size, cfg.growth, cfg.reach, cfg.irregularity, cfg.center)
    if key not in _web_cache:
        rng = random.Random('web/%s' % cfg.seed)
        jitter = .2 + .8*cfg.irregularity
        n = max(7, min(28, round(2*math.pi*cfg.reach*.45/max(cfg.size, 1e-9))))
        base = rng.random()*2*math.pi
        angles = sorted(base + 2*math.pi*(k + (rng.random()-.5)*.6*jitter)/n for k in range(n))
        radii, r = [], 0.0
        while r < cfg.reach*1.3 + cfg.size:
            r += _side_at(cfg, r)*(1 + (rng.random()-.5)*.5*jitter)
            radii.append(r)
        rings = [[r*(1 + (rng.random()-.5)*.35*jitter) for _ in angles] for r in radii]
        _web_cache.clear()
        _web_cache[key] = (angles, rings)
    return _web_cache[key]


def _web_point(cfg, angle, r):
    return cfg.center[0] + r*math.cos(angle), cfg.center[1] + r*math.sin(angle)


def _web_segments(cfg, x, y):
    """Web segments near (x, y): ray pieces and ring chords of the sector around the point."""
    angles, rings = _web(cfg)
    n = len(angles)
    a = math.atan2(y-cfg.center[1], x-cfg.center[0])
    j = min(range(n), key=lambda k: (a - angles[k]) % (2*math.pi))   # ray just before the point
    dist = math.hypot(x-cfg.center[0], y-cfg.center[1])
    i = sum(1 for ring in rings if min(ring[j], ring[(j+1) % n]) < dist)
    out = []
    for ri in range(max(0, i-1), min(len(rings), i+2)):
        for k in (j-1, j, j+1):
            k0, k1 = k % n, (k+1) % n
            out.append((_web_point(cfg, angles[k0], rings[ri][k0]), _web_point(cfg, angles[k1], rings[ri][k1])))
    for k in (j, (j+1) % n):
        prev = 0.0
        for ri in range(0, min(len(rings), i+2)):
            if ri >= i-1:
                out.append((_web_point(cfg, angles[k], prev), _web_point(cfg, angles[k], rings[ri][k])))
            prev = rings[ri][k]
    return out


def _shatter_style(cfg, ux, uy, x, y):
    """High when the cut lies on a crack of the web, low otherwise."""
    side = _side_at(cfg, math.hypot(x-cfg.center[0], y-cfg.center[1]))
    best = 0.0
    for (x1, y1), (x2, y2) in _web_segments(cfg, x, y):
        dx, dy = x2-x1, y2-y1
        length = math.hypot(dx, dy)
        if length < 1e-9:
            continue
        sx, sy = dx/length, dy/length
        along = abs(ux*sx + uy*sy)
        if along < .97:     # more than about 14 degrees off
            continue
        t = (x-x1)*sx + (y-y1)*sy
        if t < -.3*side or t > length + .3*side:
            continue
        off = abs((x-x1)*sy - (y-y1)*sx)
        best = max(best, (along-.97)/.03*max(0, 1-off/(.3*side)))
    return 3.0*best - 1.2*(1-best)


def _style(cfg, ux, uy, x, y):
    d = math.degrees(math.atan2(uy, ux)) % 180
    if cfg.pattern == 'shatter':
        return _shatter_style(cfg, ux, uy, x, y)
    square = .5 if min(_near(d, 0), _near(d, 90)) < 9 else 0
    if cfg.pattern == 'slant':
        return 1.5*max(0, 1-_near(d, cfg.angle_a)/24) + 1.1*max(0, 1-_near(d, cfg.angle_b)/24)
    if cfg.pattern == 'burst':
        r = math.degrees(math.atan2(y-cfg.center[1], x-cfg.center[0]))
        return 1.5*max(0, 1-_near(d, r)/25) + .8*max(0, 1-_near(d, r+90)/25) - 1.6*square
    return -square


def _target(cfg, rings):
    if cfg.pattern in ('burst', 'shatter'):
        r = rings[0]
        x, y = sum(p[0] for p in r)/len(r), sum(p[1] for p in r)/len(r)
        return _side_at(cfg, math.hypot(x-cfg.center[0], y-cfg.center[1]))
    return cfg.size


def _extension(gap, angles):
    """Distance the gap has to overshoot so that no web of material stays at the outline."""
    need = 0.0
    for t in angles:
        if t > 90:
            need = max(need, gap/2/math.tan(math.radians(max(180-t, 7))))
    return need + gap*.5


def _similarity(a, b, avoid, reach):
    """1 when the cut a-b repeats a cut in avoid, 0 when it is at least `reach` away from all of them."""
    best = reach
    for p, q in avoid:
        best = min(best, max(math.dist(a, p), math.dist(b, q)), max(math.dist(a, q), math.dist(b, p)))
    return 1-best/reach


def _best_cut(rings, rng, cfg, side, avoid):
    target = side*side
    cand = _candidates(rings, side, cfg)
    edges = [(r[i-1][0], r[i-1][1], r[i][0], r[i][1]) for r in rings for i in range(len(r))]
    area = region_area(rings)
    longest = 2.2*math.sqrt(area) + .4*side
    shortest = max(cfg.gap*1.2, side*.05)
    noise = .9*cfg.irregularity
    scale = max(side, .7*math.sqrt(area))     # big regions need long cuts first
    scored = []
    for i, a in enumerate(cand):
        for j in range(i+1, len(cand)):
            b = cand[j]
            dx, dy = b[0]-a[0], b[1]-a[1]
            length = math.hypot(dx, dy)
            if not shortest < length < longest:
                continue
            ux, uy = dx/length, dy/length
            a1, a2 = _between(ux, uy, *a[3]), _between(ux, uy, *a[4])
            low = min(a1, a2)
            if low < MIN_ANGLE or abs(a1+a2-a[5]) > 1 or max(a1, a2) > (172 if a[5] > NOTCH else MAX_ANGLE):
                continue
            if a[5] == 180.0 and uy*a[4][0] - ux*a[4][1] <= 0:
                continue
            b1, b2 = _between(-ux, -uy, *b[3]), _between(-ux, -uy, *b[4])
            low = min(low, b1, b2)
            if low < MIN_ANGLE or abs(b1+b2-b[5]) > 1 or max(b1, b2) > (172 if b[5] > NOTCH else MAX_ANGLE):
                continue
            if b[5] == 180.0 and -uy*b[4][0] + ux*b[4][1] <= 0:
                continue
            score = (a[2] + b[2] - 1.1*length/scale + .25*min(low, 70)/70
                     + _style(cfg, ux, uy, (a[0]+b[0])/2, (a[1]+b[1])/2) + rng.random()*noise)
            if avoid:
                score -= 2.6*_similarity(a[:2], b[:2], avoid, .55*side)
            scored.append((score, i, j, (a1, a2), (b1, b2)))
    scored.sort(key=lambda s: -s[0])
    best, tested, tried = None, 0, 0
    for score, i, j, aa, ab in scored:
        if tested >= 40 or tried >= 1500:
            break
        if best and score + 4.8 < best[0]:
            break
        a, b = cand[i], cand[j]
        if not _visible(edges, a, b) or not _has_clearance(edges, a, b, max(cfg.gap*1.2, side*.1)):
            continue
        tried += 1
        parts = _split(rings, a, b)
        if not parts:
            continue
        if len(parts) == 1:
            if len(parts[0]) >= len(rings):
                continue
            tested += 1
            value = score + 1.5
        else:
            areas = [region_area(p) for p in parts]
            if min(areas) < .42*target:
                continue
            tested += 1     # only real options count, not cut-off corners
            q = [shape_quality(p) for p in parts]
            if min(x[1] for x in q) < cfg.min_width + cfg.gap:
                continue
            value = score + 1.3*min(x[0] for x in q) + 1.1*min(min(x[2] for x in q), .6) + .9*min(areas)/area
            if min(x[2] for x in q) < .33:
                value -= 1.5
        if best is None or value > best[0]:
            cut = Cut((a[0], a[1]), (b[0], b[1]),
                      0.0 if a[6] else _extension(cfg.gap, aa), 0.0 if b[6] else _extension(cfg.gap, ab))
            best = (value, parts, cut)
    return best


def _shatter(region, rng, cfg, avoid):
    todo, done, cuts = [region], [], []
    while todo:
        rings = todo.pop()
        side = _target(cfg, rings)
        area = region_area(rings)
        convex = shape_quality(rings)[0]
        if len(rings) == 1 and area < side*side*(1.45 if convex > .8 else .95)*(1 + cfg.irregularity*(rng.random()*.35-.15)):
            done.append(rings)
            continue
        hit = _best_cut(rings, rng, cfg, side, avoid)
        if hit:
            todo += hit[1]
            cuts.append(hit[2])
        else:
            done.append(rings)
    return done, cuts


def layout(region, cfg, key='', avoid=()):
    """Best of several random layouts. Returns (shards, cuts). avoid = cuts (a, b) that should not be repeated."""
    def score(result):
        q = [shape_quality(r) for r in result[0]]
        n = len(q)
        return (sum(min(x[2], .6) for x in q)/n + sum(x[0] for x in q)/n + min(x[2] for x in q) + .7*min(x[0] for x in q)
                - sum(len(r)-1 for r in result[0])
                - (1.5*sum(_similarity(c.a, c.b, avoid, .55*cfg.size) for c in result[1])/max(1, len(result[1])) if avoid else 0))
    runs = [_shatter(region, random.Random('%s/%s/%d' % (cfg.seed, key, t)), cfg, avoid) for t in range(max(1, cfg.tries))]
    return max(runs, key=score)


def _signature(region):
    xs, ys = [p[0] for p in region[0]], [p[1] for p in region[0]]
    return (min(xs), min(ys)), (max(xs)-min(xs), max(ys)-min(ys), math.sqrt(region_area(region))), len(region)


def same_shape(a, b):
    """True for repeated letters: same size, area and number of holes, only moved."""
    (_, da, ha), (_, db, hb) = _signature(a), _signature(b)
    return ha == hb and all(abs(x-y) < .01*max(x, y) for x, y in zip(da, db))


def layout_all(regions, cfg):
    """Layouts for several shapes; repeated letters become unique or identical (cfg.unique)."""
    results, families = [], []      # family = list of indices with the same shape
    for i, region in enumerate(regions):
        family = next((f for f in families if same_shape(regions[f[0]], region)), None)
        if family is None:
            family = []
            families.append(family)
        (x, y), _, _ = _signature(region)

        def moved(k):
            (x0, y0), _, _ = _signature(regions[k])
            return x-x0, y-y0

        if family and not cfg.unique:
            dx, dy = moved(family[0])
            shards, cuts = results[family[0]]
            results.append(([[[(p[0]+dx, p[1]+dy, p[2]) for p in r] for r in s] for s in shards],
                            [Cut((c.a[0]+dx, c.a[1]+dy), (c.b[0]+dx, c.b[1]+dy), c.ext_a, c.ext_b) for c in cuts]))
        else:
            avoid = []
            for k in family:
                dx, dy = moved(k)
                avoid += [((c.a[0]+dx, c.a[1]+dy), (c.b[0]+dx, c.b[1]+dy)) for c in results[k][1]]
            results.append(layout(region, cfg, str(i+1), avoid))
        family.append(i)
    return results


def even_depth(outers):
    """Indices of outlines that are no counters (holes) of another selected outline."""
    keep = []
    for i, r in enumerate(outers):
        x, y = interior_point(r)
        depth = sum(1 for j, o in enumerate(outers) if j != i and abs(ring_area(o)) > abs(ring_area(r)) and contains(o, x, y))
        if depth % 2 == 0:
            keep.append(i)
    return keep


def interior_point(ring):
    """A point safely inside a simple ring."""
    ys = sorted(p[1] for p in ring)
    y = ys[0] + (ys[-1]-ys[0])*.4931
    xs = []
    for i in range(len(ring)):
        x1, y1 = ring[i-1][:2]
        x2, y2 = ring[i][:2]
        if (y1 > y) != (y2 > y):
            xs.append((x2-x1)*(y-y1)/(y2-y1) + x1)
    xs.sort()
    w, x = max((xs[i+1]-xs[i], (xs[i+1]+xs[i])/2) for i in range(0, len(xs)-1, 2))
    return x, y


def region_point(rings):
    """A point safely inside a region with holes: middle of the widest span over a few scan lines."""
    ys = sorted(p[1] for p in rings[0])
    best = None
    for f in (.4931, .3, .7, .2, .8, .6, .4):
        y = ys[0] + (ys[-1]-ys[0])*f
        xs = []
        for r in rings:
            for i in range(len(r)):
                x1, y1 = r[i-1][:2]
                x2, y2 = r[i][:2]
                if (y1 > y) != (y2 > y):
                    xs.append((x2-x1)*(y-y1)/(y2-y1) + x1)
        xs.sort()
        for i in range(0, len(xs)-1, 2):
            if best is None or xs[i+1]-xs[i] > best[0]:
                best = (xs[i+1]-xs[i], (xs[i+1]+xs[i])/2, y)
    return best[1], best[2]
