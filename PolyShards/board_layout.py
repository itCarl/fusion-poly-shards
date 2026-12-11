"""Base board layout: LED holes, wiring chain, board outline and the 1:1 paper template.

Pure Python, no Fusion imports, so it can be tested outside Fusion.
Regions and lengths use the unit of the shard layout (cm inside Fusion).
"""
import math

try:
    from . import shard_layout as sl
except ImportError:     # tests import the modules directly
    import shard_layout as sl


def signed_distance(rings, x, y, cut_extra=0.0):
    """Distance to the outline; positive inside the region, negative outside.

    Edges marked as cuts count `cut_extra` closer, because half of the gap is taken from them."""
    best = 1e18
    for r in rings:
        for i in range(len(r)):
            x1, y1 = r[i-1][:2]
            x2, y2 = r[i][:2]
            dx, dy = x2-x1, y2-y1
            q = dx*dx + dy*dy
            t = 0 if q == 0 else max(0, min(1, ((x-x1)*dx + (y-y1)*dy)/q))
            d = math.hypot(x1+t*dx-x, y1+t*dy-y)
            if len(r[i-1]) > 2 and r[i-1][2]:
                d -= cut_extra
            best = min(best, d)
    inside = sum(sl.contains(r, x, y) for r in rings) % 2 == 1
    return best if inside else -best


def _main_angle(rings):
    """Direction of the longest side of the smallest box around the region, in degrees."""
    h = sl.hull(rings[0])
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
            angle = math.degrees(math.atan2(uy, ux))
            best = (w*d, angle if w >= d else angle+90)
    return best[1] if best else 0.0


def rect_corners(x, y, width, length, angle):
    """Corners of a rectangle centred on (x, y); length runs along angle (degrees)."""
    a = math.radians(angle)
    ux, uy = math.cos(a), math.sin(a)
    hl, hw = length/2, width/2
    return [(x+ux*hl-uy*hw, y+uy*hl+ux*hw), (x-ux*hl-uy*hw, y-uy*hl+ux*hw),
            (x-ux*hl+uy*hw, y-uy*hl-ux*hw), (x+ux*hl+uy*hw, y+uy*hl-ux*hw)]


def _slack(rings, corners, cut_extra):
    """Smallest distance from the rectangle outline to the region outline (negative = sticks out)."""
    step = min(math.dist(corners[0], corners[1]), math.dist(corners[1], corners[2]))/5
    best = 1e18
    for i in range(4):
        (x1, y1), (x2, y2) = corners[i-1], corners[i]
        n = max(1, int(math.dist((x1, y1), (x2, y2))/step))
        for k in range(n):
            best = min(best, signed_distance(rings, x1+(x2-x1)*k/n, y1+(y2-y1)*k/n, cut_extra))
    return best


def place_led(rings, width, length, margin, cut_extra=0.0):
    """(x, y, angle) of an LED hole that keeps `margin` to the outline (plus `cut_extra` at cuts), or None."""
    xs, ys = [p[0] for p in rings[0]], [p[1] for p in rings[0]]
    step = max(max(xs)-min(xs), max(ys)-min(ys))/12
    cells = [(min(xs)+step*(i+.5), min(ys)+step*(j+.5)) for i in range(13) for j in range(13)]
    scored = sorted(((signed_distance(rings, x, y, cut_extra), x, y) for x, y in cells), reverse=True)
    main = _main_angle(rings)
    angles = [main, main+90] if abs(width-length) > 1e-9 else [main]
    best = None
    for d, x0, y0 in scored[:6]:
        if d <= 0:
            break
        for a in angles:
            x, y, move = x0, y0, step/2
            value = _slack(rings, rect_corners(x, y, width, length, a), cut_extra)
            while move > step/40:       # pattern search towards the most room
                moved = False
                for dx, dy in ((move, 0), (-move, 0), (0, move), (0, -move)):
                    v = _slack(rings, rect_corners(x+dx, y+dy, width, length, a), cut_extra)
                    if v > value:
                        x, y, value, moved = x+dx, y+dy, v, True
                        break
                if not moved:
                    move /= 2
            if value >= margin and (best is None or value > best[0]):
                best = (value, x, y, a % 180)
        if best and best[0] > 2*margin:
            break
    return best[1:] if best else None


def chain(points):
    """Wiring order: start at the leftmost point (topmost on ties), then always the nearest next one."""
    if not points:
        return []
    rest = list(range(len(points)))
    k = min(rest, key=lambda i: (round(points[i][0], 3), -points[i][1]))
    order = [k]
    rest.remove(k)
    while rest:
        p = points[order[-1]]
        k = min(rest, key=lambda i: math.dist(p, points[i]))
        order.append(k)
        rest.remove(k)
    # 2-opt: reverse stretches while that shortens the path (removes crossings and long jumps)
    def d(i, j):
        return math.dist(points[order[i]], points[order[j]])
    improved = True
    while improved:
        improved = False
        for i in range(1, len(order)-1):
            for j in range(i+1, len(order)):
                before = d(i-1, i) + (d(j, j+1) if j+1 < len(order) else 0)
                after = d(i-1, j) + (d(i, j+1) if j+1 < len(order) else 0)
                if after < before - 1e-9:
                    order[i:j+1] = order[i:j+1][::-1]
                    improved = True
    return order


def board_box(regions, margin):
    """(x0, y0, x1, y1) of the board around all regions."""
    pts = [p for r in regions for p in r[0]]
    return (min(p[0] for p in pts)-margin, min(p[1] for p in pts)-margin,
            max(p[0] for p in pts)+margin, max(p[1] for p in pts)+margin)


def feed_end(box, start):
    """Point on the nearest board edge for the feed cable channel, straight out from start."""
    x0, y0, x1, y1 = box
    x, y = start
    options = [(x-x0, (x0, y)), (x1-x, (x1, y)), (y-y0, (x, y0)), (y1-y, (x, y1))]
    return min(options)[1]


def feed_end_outline(rings, start, overshoot):
    """Nearest point on the board outline from start, pushed a little past the edge."""
    best = None
    for r in rings:
        for i in range(len(r)):
            (x1, y1), (x2, y2) = r[i-1], r[i]
            dx, dy = x2-x1, y2-y1
            q = dx*dx + dy*dy
            t = 0 if q == 0 else max(0, min(1, ((start[0]-x1)*dx + (start[1]-y1)*dy)/q))
            p = (x1+t*dx, y1+t*dy)
            d = math.dist(p, start)
            if best is None or d < best[0]:
                best = (d, p)
    d, (x, y) = best
    if d < 1e-9:
        return x, y
    return x + (x-start[0])/d*overshoot, y + (y-start[1])/d*overshoot


def board_path(plan, fx, fy, mirror):
    """SVG path of the board outline in page coordinates."""
    if plan.get('outline'):
        return ''.join('M' + ' '.join('%.3f,%.3f' % (fx(p[0]), fy(p[1])) for p in r) + 'Z' for r in plan['outline'])
    x0, y0, x1, y1 = plan['box']
    return rounded_rect_path(x0, y0, x1, y1, plan['radius'], fx, fy, mirror)


def rounded_rect_path(x0, y0, x1, y1, r, fx, fy, mirror=False):
    """SVG path of the board outline; fx/fy map layout to page coordinates."""
    r = max(0.0, min(r, (x1-x0)/2, (y1-y0)/2))
    rs = abs(fx(x0+r)-fx(x0))
    pts = [(x0+r, y0), (x1-r, y0), ('a', x1, y0+r), (x1, y1-r), ('a', x1-r, y1), (x0+r, y1), ('a', x0, y1-r), (x0, y0+r), ('a', x0+r, y0)]
    out = ['M %.3f %.3f' % (fx(x0+r), fy(y0))]
    for p in pts[1:]:
        if p[0] == 'a':
            out.append('A %.3f %.3f 0 0 %d %.3f %.3f' % (rs, rs, 1 if mirror else 0, fx(p[1]), fy(p[2])) if r > 0 else 'L %.3f %.3f' % (fx(p[1]), fy(p[2])))
        else:
            out.append('L %.3f %.3f' % (fx(p[0]), fy(p[1])))
    return ' '.join(out) + ' Z'


def template_svg(plan, scale=10.0, mirror_front=False):
    """1:1 paper template as SVG text. plan: dict from the builder, lengths in layout units; scale = mm per unit.

    Page 1 shows the front (pockets grey, LED holes black), page 2 the back seen from behind
    (LED holes black, wire channels orange)."""
    x0, y0, x1, y1 = plan['box']
    w, h = (x1-x0)*scale, (y1-y0)*scale
    pad, gap_y = 15.0, 30.0
    page_w, page_h = w+2*pad, 2*h+gap_y+3*pad+20
    parts = []

    def page(top, mirror, body):
        def fx(x):
            return pad + ((x1-x) if mirror else (x-x0))*scale

        def fy(y):
            return top + (y1-y)*scale
        parts.append(body(fx, fy))

    def ring_path(rings, fx, fy):
        return ''.join('M' + ' '.join('%.3f,%.3f' % (fx(p[0]), fy(p[1])) for p in r) + 'Z' for r in rings)

    def poly(pts, fx, fy):
        return ' '.join('%.3f,%.3f' % (fx(p[0]), fy(p[1])) for p in pts)

    clear, gap = plan['clearance']*scale, plan['gap']

    def front(fx, fy):
        out = ['<path d="%s" fill="none" stroke="#000" stroke-width="0.3"/>' % board_path(plan, fx, fy, mirror_front)]
        for region, cuts in plan['shapes']:
            out.append('<path d="%s" fill="#b8b8b8" stroke="#b8b8b8" stroke-width="%.3f" stroke-linejoin="round" fill-rule="evenodd"/>'
                       % (ring_path(region, fx, fy), 2*clear))
        for region, cuts in plan['shapes']:
            for c in cuts:
                strip = sl_strip(c, max(gap-2*plan['clearance'], gap*.2))
                out.append('<polygon points="%s" fill="#fff"/>' % poly(strip, fx, fy))
        for led in plan['leds']:
            out.append('<polygon points="%s" fill="#000"/>' % poly(rect_corners(led[0], led[1], plan['hole'], plan['hole'], led[4]), fx, fy))
        return '\n'.join(out)

    def back(fx, fy):
        out = ['<path d="%s" fill="none" stroke="#000" stroke-width="0.3"/>' % board_path(plan, fx, fy, not mirror_front)]
        for region, cuts in plan['shapes']:
            out.append('<path d="%s" fill="none" stroke="#ccc" stroke-width="0.3" fill-rule="evenodd"/>' % ring_path(region, fx, fy))
        for a, b in plan['channels']:
            out.append('<polyline points="%s" fill="none" stroke="#f07818" stroke-width="%.3f" stroke-linecap="round"/>'
                       % (poly([a, b], fx, fy), plan['channel_width']*scale))
        for led in plan['leds']:
            out.append('<polygon points="%s" fill="#6a6a6a"/>' % poly(rect_corners(*led), fx, fy))
            for p in pad_points(led):
                out.append('<polygon points="%s" fill="#f07818"/>' % poly(rect_corners(p[0], p[1], led[2], plan['pad']+.1, led[4]), fx, fy))
            out.append('<polygon points="%s" fill="#000"/>' % poly(rect_corners(led[0], led[1], plan['hole'], plan['hole'], led[4]), fx, fy))
        return '\n'.join(out)

    top1 = pad+8
    top2 = top1+h+gap_y
    page(top1, mirror_front, front)
    page(top2, not mirror_front, back)
    font = 'font-family="Segoe UI, Helvetica, Arial, sans-serif" font-size="4.5"'
    texts = [
        (top1-3, 'FRONT - grey: shard pockets, %.1f mm deep. Black: LED holes, through.' % (plan['pocket']*scale)),
        (top2-3, 'BACK (seen from behind) - dark grey: strip piece recesses, %.1f mm deep. Orange: wire channels and solder pad '
         'pockets, %.1f mm deep. Black: LED holes, through.' % (plan['recess']*scale, plan['channel_depth']*scale)),
    ]
    for y, t in texts:
        parts.append('<text x="%.1f" y="%.1f" %s>%s</text>' % (pad, y, font, t))
    bar_y = page_h-pad+5
    parts.append('<path d="M %.1f %.1f h 100 M %.1f %.1f v -3 M %.1f %.1f v -3" stroke="#000" stroke-width="0.4"/>' % (pad, bar_y, pad, bar_y, pad+100, bar_y))
    parts.append('<text x="%.1f" y="%.1f" %s>100 mm - check this length after printing (print at 100 %%, no scaling)</text>' % (pad+104, bar_y+1.5, font))
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%.1fmm" height="%.1fmm" viewBox="0 0 %.1f %.1f">\n'
            '<rect width="100%%" height="100%%" fill="#fff"/>\n%s\n</svg>\n' % (page_w, page_h, page_w, page_h, '\n'.join(parts)))


def sl_strip(cut, width):
    """Gap strip of a cut with the given width (same as the add-in cuts, without Fusion)."""
    length = math.dist(cut.a, cut.b)
    ux, uy = (cut.b[0]-cut.a[0])/length, (cut.b[1]-cut.a[1])/length
    ax, ay = cut.a[0]-ux*cut.ext_a, cut.a[1]-uy*cut.ext_a
    bx, by = cut.b[0]+ux*cut.ext_b, cut.b[1]+uy*cut.ext_b
    h = width/2
    return [(ax-uy*h, ay+ux*h), (bx-uy*h, by+ux*h), (bx+uy*h, by-ux*h), (ax+uy*h, ay-ux*h)]


def _overlap(a, b):
    """True when two convex polygons overlap (separating axis test)."""
    for poly in (a, b):
        for i in range(len(poly)):
            (x1, y1), (x2, y2) = poly[i-1], poly[i]
            nx, ny = y1-y2, x2-x1
            pa = [nx*x + ny*y for x, y in a]
            pb = [nx*x + ny*y for x, y in b]
            if max(pa) <= min(pb) + 1e-9 or max(pb) <= min(pa) + 1e-9:
                return False
    return True


PAD = .4     # length of the solder pad zone at each end of a strip piece (layout units, cm in Fusion)


def pad_points(led):
    """(in, out) centres of the solder pad zones at both ends of a strip piece."""
    x, y, width, length, angle = led
    a = math.radians(angle)
    d = length/2 - PAD/2 + .05
    return (x - math.cos(a)*d, y - math.sin(a)*d), (x + math.cos(a)*d, y + math.sin(a)*d)


def plan_board(shapes, gap, margin, radius, hole, piece_width, piece_length, led_margin, clearance, pocket, recess,
               channel_width, channel_depth, outline=False):
    """Everything the board and the template need. shapes: list of (region, shard regions, cuts).

    Each shard gets one LED: a piece of strip with one 5050 LED sits in a recess in the back, the LED
    shines through a square hole into the shard chamber. Wire channels in the back run from the out-pads
    of one piece to the in-pads of the next; at both ends of every piece a pad pocket as wide as the strip
    and as deep as the channels leaves room for the solder joints. Pieces are turned along the wire run.
    Returns (plan dict, list of (shape, shard) whose chamber has no room for the LED hole)."""
    box = board_box([s[0] for s in shapes], margin)
    rings = outline_rings([s[0] for s in shapes], margin) if outline else None
    centres, missing = [], []
    for si, (region, shards, cuts) in enumerate(shapes):
        for k, shard in enumerate(shards):
            c = place_led(shard, hole, hole, led_margin, gap/2)
            if c:
                centres.append((c[0], c[1]))
            else:
                missing.append((si, k))
    centres = [centres[i] for i in chain(centres)]
    leds, channels, prev = [], [], None
    for i, (x, y) in enumerate(centres):
        if prev is None:
            prev = feed_end_outline(rings, (x, y), channel_width) if rings else feed_end(box, (x, y))
        nxt = centres[i+1] if i+1 < len(centres) else (2*x - prev[0], 2*y - prev[1])
        run = math.degrees(math.atan2(nxt[1] - prev[1], nxt[0] - prev[0]))     # along the wire run
        placed = [rect_corners(*l) for l in leds]
        ahead = [rect_corners(cx, cy, piece_width, piece_length, run) for cx, cy in centres[i+1:i+4]]
        for turn in (0, 25, -25, 50, -50, 75, -75, 90):     # turn away from neighbouring pieces
            led = (x, y, piece_width, piece_length, run + turn)
            mine = rect_corners(*led)
            if not any(_overlap(mine, o) for o in placed + ahead):
                break
        else:
            led = (x, y, piece_width, piece_length, run)
        a, b = pad_points(led)
        leds.append(led)
        channels.append((prev, a))
        prev = b
    plan = dict(outline=rings, box=box, radius=radius, shapes=[(s[0], s[2]) for s in shapes], leds=leds, channels=channels,
                hole=hole, recess=recess, pad=PAD, gap=gap, clearance=clearance, pocket=pocket, channel_width=channel_width,
                channel_depth=channel_depth)
    return plan, missing


# ---------------------------------------------------------------- outline board

def _edt_1d(f):
    """Exact 1D squared distance transform (Felzenszwalb and Huttenlocher)."""
    n = len(f)
    d, v, z = [0.0]*n, [0]*n, [0.0]*(n+1)
    k, inf = 0, 1e20
    v[0], z[0], z[1] = 0, -inf, inf
    for q in range(1, n):
        while True:
            s = ((f[q]+q*q) - (f[v[k]]+v[k]*v[k]))/(2*q-2*v[k])
            if s <= z[k] and k > 0:
                k -= 1
            else:
                break
        if s <= z[k]:       # k == 0 and parabola dominated
            v[0], z[0], z[1] = q, -inf, inf
            continue
        k += 1
        v[k], z[k], z[k+1] = q, s, inf
    k = 0
    for q in range(n):
        while z[k+1] < q:
            k += 1
        d[q] = (q-v[k])**2 + f[v[k]]
    return d


def _simplify(pts, eps):
    """Ramer-Douglas-Peucker on a closed ring."""
    if len(pts) < 4:
        return pts

    def rdp(seg):
        if len(seg) < 3:
            return seg
        (x1, y1), (x2, y2) = seg[0], seg[-1]
        dx, dy = x2-x1, y2-y1
        n = math.hypot(dx, dy) or 1e-12
        k, best = 0, -1.0
        for i in range(1, len(seg)-1):
            d = abs((seg[i][0]-x1)*dy - (seg[i][1]-y1)*dx)/n
            if d > best:
                k, best = i, d
        if best <= eps:
            return [seg[0], seg[-1]]
        return rdp(seg[:k+1])[:-1] + rdp(seg[k:])
    far = max(range(len(pts)), key=lambda i: math.dist(pts[0], pts[i]))
    out = rdp(pts[:far+1])[:-1] + rdp(pts[far:] + [pts[0]])[:-1]
    return out


def outline_rings(regions, margin, smooth=None, cells=1400):
    """Board outline that follows the shapes at `margin` distance: list of outer rings (counter-clockwise).

    Letters closer than twice the margin merge; holes inside the shapes and between them are filled.
    Notches narrower than 2*smooth (default: the margin) are filled.
    Raster based (exact distance transform plus marching squares), about cells x cells at most."""
    smooth = margin if smooth is None else smooth
    outers = [r[0] for r in regions]
    pts = [p for r in outers for p in r]
    reach = margin+smooth
    x0, y0 = min(p[0] for p in pts)-reach, min(p[1] for p in pts)-reach
    x1, y1 = max(p[0] for p in pts)+reach, max(p[1] for p in pts)+reach
    cell = max((x1-x0), (y1-y0))/cells
    cell = min(cell, margin/4)
    pad = 2
    nx, ny = int((x1-x0)/cell)+2*pad+1, int((y1-y0)/cell)+2*pad+1
    ox, oy = x0-pad*cell, y0-pad*cell
    inf = 1e20
    grid = [[inf]*nx for _ in range(ny)]
    edges = [(r[i-1][0], r[i-1][1], r[i][0], r[i][1]) for r in outers for i in range(len(r))]
    for j in range(ny):     # scanline fill of the outer rings (holes count as filled)
        y = oy + j*cell
        xs = sorted(x1_+(x2_-x1_)*(y-y1_)/(y2_-y1_) for x1_, y1_, x2_, y2_ in edges if (y1_ > y) != (y2_ > y))
        row = grid[j]
        for a, b in zip(xs[0::2], xs[1::2]):
            for i in range(max(0, int(math.ceil((a-ox)/cell))), min(nx, int((b-ox)/cell)+1)):
                row[i] = 0.0
    for j in range(ny):
        grid[j] = _edt_1d(grid[j])
    for i in range(nx):
        col = _edt_1d([grid[j][i] for j in range(ny)])
        for j in range(ny):
            grid[j][i] = col[j]
    # closing: grow by margin + smooth, then shrink by smooth, so narrow notches between letters fill up
    grow = (margin+smooth)/cell
    out = [[0.0 if g > grow*grow else inf for g in row] for row in grid]     # 0 = outside the grown shape
    for j in range(ny):
        out[j] = _edt_1d(out[j])
    for i in range(nx):
        col = _edt_1d([out[j][i] for j in range(ny)])
        for j in range(ny):
            out[j][i] = col[j]
    sm = smooth/cell
    val = [[sm - math.sqrt(g) for g in row] for row in out]     # <= 0 inside the board

    # marching squares, segments keyed by edge so they chain into rings
    def interp(a, b, pa, pb):
        t = a/(a-b) if a != b else .5
        return (pa[0]+(pb[0]-pa[0])*t, pa[1]+(pb[1]-pa[1])*t)
    nxt = {}
    for j in range(ny-1):
        for i in range(nx-1):
            c = [val[j][i], val[j][i+1], val[j+1][i+1], val[j+1][i]]
            idx = sum(1 << k for k in range(4) if c[k] <= 0)
            if idx in (0, 15):
                continue
            corners = [(i, j), (i+1, j), (i+1, j+1), (i, j+1)]
            e = {}
            for k in range(4):
                a, b = k, (k+1) % 4
                if (c[a] <= 0) != (c[b] <= 0):
                    key = tuple(sorted((corners[a], corners[b])))
                    e[k] = (key, interp(c[a], c[b], corners[a], corners[b]))
            ks = sorted(e)
            pairs = [(ks[0], ks[1])] if len(ks) == 2 else [(ks[0], ks[1]), (ks[2], ks[3])]
            for ka, kb in pairs:
                # orient so the board (<= 0) is on the left
                (keya, pa), (keyb, pb) = e[ka], e[kb]
                mx, my = (pa[0]+pb[0])/2, (pa[1]+pb[1])/2
                inside = [corners[k] for k in range(4) if c[k] <= 0]
                cx = sum(p[0] for p in inside)/len(inside) - mx
                cy = sum(p[1] for p in inside)/len(inside) - my
                if (pb[0]-pa[0])*cy - (pb[1]-pa[1])*cx < 0:
                    (keya, pa), (keyb, pb) = (keyb, pb), (keya, pa)
                nxt[keya] = (keyb, pa)
    rings, seen = [], set()
    for start in list(nxt):
        if start in seen:
            continue
        ring, k = [], start
        while k in nxt and k not in seen:
            seen.add(k)
            ring.append(nxt[k][1])
            k = nxt[k][0]
        if len(ring) > 2:
            rings.append([(ox+p[0]*cell, oy+p[1]*cell) for p in ring])
    rings = [_simplify(r, cell*.35) for r in rings]
    outer = [r for r in rings if sl.ring_area([(p[0], p[1]) for p in r]) > 0]
    # drop outer rings that sit inside another one (islands inside filled gaps cannot happen, but be safe)
    keep = [r for r in outer if not any(o is not r and sl.contains(o, *r[0]) for o in outer)]
    return keep
