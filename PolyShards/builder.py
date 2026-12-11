"""Turns a shard layout into Fusion geometry. No dialog code in here."""
import math
from dataclasses import dataclass, field

import adsk.core
import adsk.fusion

from . import shard_layout as sl

SOLID, CHAMBER, LINES = 'Solid shards', 'LED chambers (hollow)', 'Cut lines only (sketch)'
V = adsk.core.ValueInput.createByString


@dataclass
class BodySettings:
    """Lengths are Fusion expressions such as '25 mm', so they stay editable in the timeline."""
    output: str = CHAMBER
    height: str = '25 mm'
    wall: str = '1.6 mm'
    front: str = '1 mm'
    open_back: bool = True
    skip_counters: bool = True


@dataclass
class Item:
    """One selected profile or face with its outline in frame coordinates (cm)."""
    entity: object
    comp: object
    occ: object
    frame: 'Frame'
    region: list
    shards: list = field(default_factory=list)
    cuts: list = field(default_factory=list)


class Frame:
    """Flat coordinate system in component space; n points to the front of the sign."""

    def __init__(self, origin, x, y):
        self.o, self.x, self.y = origin, x, y
        self.n = x.crossProduct(y)
        self.n.normalize()

    def to2d(self, p):
        v = self.o.vectorTo(p)
        return v.dotProduct(self.x), v.dotProduct(self.y)

    def depth(self, p):
        return self.o.vectorTo(p).dotProduct(self.n)

    def to3d(self, x, y, z=0.0):
        o, a, b, n = self.o, self.x, self.y, self.n
        return adsk.core.Point3D.create(o.x+a.x*x+b.x*y+n.x*z, o.y+a.y*x+b.y*y+n.y*z, o.z+a.z*x+b.z*y+n.z*z)

    def vec(self, x, y):
        a, b = self.x, self.y
        return adsk.core.Vector3D.create(a.x*x+b.x*y, a.y*x+b.y*y, a.z*x+b.z*y)


def to_cm(expression):
    units = adsk.fusion.Design.cast(adsk.core.Application.get().activeProduct).unitsManager
    return units.evaluateExpression(expression, 'cm')


def _loop_points(curves, tolerance):
    """Chains curve geometries into one closed point list."""
    strokes = []
    for c in curves:
        ev = c.evaluator
        _, start, end = ev.getParameterExtents()
        _, pts = ev.getStrokes(start, end, tolerance)
        strokes.append(list(pts))
    out = strokes.pop(0)
    if strokes:     # the first stroke may run against the loop
        ends = [p for s in strokes for p in (s[0], s[-1])]
        if min(out[-1].distanceTo(p) for p in ends) > 1e-3:
            out.reverse()
    while strokes:
        tail = out[-1]
        k, rev = min(((i, r) for i in range(len(strokes)) for r in (False, True)),
                     key=lambda t: tail.distanceTo(strokes[t[0]][-1 if t[1] else 0]))
        nxt = strokes.pop(k)
        out += (nxt[::-1] if rev else nxt)[1:]
    return out


def read_item(entity, tolerance=0.002):
    occ = entity.assemblyContext
    native = entity.nativeObject if occ else entity
    profile = adsk.fusion.Profile.cast(native)
    if profile:
        sketch = profile.parentSketch
        frame = Frame(sketch.origin, sketch.xDirection, sketch.yDirection)
        # profile curves come in sketch space
        flat = [(lp.isOuter, [(p.x, p.y) for p in _loop_points([c.geometry for c in lp.profileCurves], tolerance)])
                for lp in profile.profileLoops]
        comp = sketch.parentComponent
    else:
        _, normal = native.evaluator.getNormalAtPoint(native.pointOnFace)
        x = native.geometry.uDirection
        x.normalize()
        frame = Frame(native.pointOnFace, x, normal.crossProduct(x))
        flat = [(lp.isOuter, [frame.to2d(p) for p in _loop_points([c.edge.geometry for c in lp.coEdges], tolerance)])
                for lp in native.loops]
        comp = native.body.parentComponent
    outer = [pts for is_outer, pts in flat if is_outer][0]
    return Item(native, comp, occ, frame, sl.make_region(outer, [pts for is_outer, pts in flat if not is_outer]))


def _group_key(item):
    profile = adsk.fusion.Profile.cast(item.entity)
    return profile.parentSketch.entityToken if profile else item.entity.entityToken


def read_items(entities, skip_counters=True):
    items = [read_item(e) for e in entities]
    if skip_counters:
        groups = {}
        for it in items:
            if adsk.fusion.Profile.cast(it.entity):
                groups.setdefault(_group_key(it), []).append(it)
        drop = set()
        for g in groups.values():
            keep = set(sl.even_depth([it.region[0] for it in g]))
            drop |= {id(it) for i, it in enumerate(g) if i not in keep}
        items = [it for it in items if id(it) not in drop]
    # stable order, so the same selection always gives the same layout
    items.sort(key=lambda it: (round(min(p[0] for p in it.region[0]), 2), round(min(p[1] for p in it.region[0]), 2)))
    return items


def set_burst_center(items, cfg, point=None):
    """Centre is the picked point (world space) or the middle of everything."""
    pts = [(p[0], p[1]) for it in items for p in it.region[0]]
    if point:
        if items[0].occ:
            m = items[0].occ.transform2.copy()
            m.invert()
            point = point.copy()
            point.transformBy(m)
        cfg.center = items[0].frame.to2d(point)
    else:
        cfg.center = ((min(p[0] for p in pts)+max(p[0] for p in pts))/2, (min(p[1] for p in pts)+max(p[1] for p in pts))/2)
    cfg.reach = max(math.dist(cfg.center, p) for p in pts)


def suggest_size(items):
    """Shard size that gives about four shards per letter."""
    areas = sorted(sl.region_area(it.region) for it in items)
    return math.sqrt(areas[len(areas)//2]/3.6)


def compute(items, cfg):
    groups = {}     # only shapes in the same plane can be compared
    for it in items:
        groups.setdefault(_group_key(it), []).append(it)
    for g in groups.values():
        for it, result in zip(g, sl.layout_all([it.region for it in g], cfg)):
            it.shards, it.cuts = result


def strip_corners(cut, gap):
    length = math.dist(cut.a, cut.b)
    ux, uy = (cut.b[0]-cut.a[0])/length, (cut.b[1]-cut.a[1])/length
    ax, ay = cut.a[0]-ux*cut.ext_a, cut.a[1]-uy*cut.ext_a
    bx, by = cut.b[0]+ux*cut.ext_b, cut.b[1]+uy*cut.ext_b
    h = gap/2
    return [(ax-uy*h, ay+ux*h), (bx-uy*h, by+ux*h), (bx+uy*h, by-ux*h), (ax+uy*h, ay-ux*h)]


def _strips_body(item, gap, z0, z1):
    tmp = adsk.fusion.TemporaryBRepManager.get()
    tool = None
    for c in item.cuts:
        pts = strip_corners(c, gap)
        cx, cy = sum(p[0] for p in pts)/4, sum(p[1] for p in pts)/4
        length = math.dist(pts[0], pts[1])
        ux, uy = (pts[1][0]-pts[0][0])/length, (pts[1][1]-pts[0][1])/length
        box = tmp.createBox(adsk.core.OrientedBoundingBox3D.create(
            item.frame.to3d(cx, cy, (z0+z1)/2), item.frame.vec(ux, uy), item.frame.vec(-uy, ux), length, gap, z1-z0))
        if tool is None:
            tool = box
        else:
            tmp.booleanOperation(tool, box, adsk.fusion.BooleanTypes.UnionBooleanType)
    return tool


def _collection(entities):
    c = adsk.core.ObjectCollection.create()
    for e in entities:
        c.add(e)
    return c


def _flat_faces(body, frame, direction):
    """Planar faces whose outward normal is direction*n, as (depth, face)."""
    out = []
    for f in body.faces:
        if f.geometry.surfaceType != adsk.core.SurfaceTypes.PlaneSurfaceType:
            continue
        _, n = f.evaluator.getNormalAtPoint(f.pointOnFace)
        if n.dotProduct(frame.n)*direction > .9999:
            out.append((frame.depth(f.pointOnFace), f))
    return out


def _extreme_faces(body, frame, direction):
    faces = _flat_faces(body, frame, direction)
    if not faces:
        return []
    edge = max(d*direction for d, f in faces)
    return [f for d, f in faces if abs(d*direction-edge) < 1e-4]


def build(items, cfg, bs):
    """Creates the geometry for computed items. Returns (shard count, list of warnings)."""
    design = adsk.fusion.Design.cast(adsk.core.Application.get().activeProduct)
    parametric = design.designType == adsk.fusion.DesignTypes.ParametricDesignType
    start = design.timeline.markerPosition if parametric else 0
    warnings, count, offset = [], 0, 0
    groups = {}
    for it in items:
        groups.setdefault(_group_key(it), []).append(it)
    for group in groups.values():
        count += _build_group(group, cfg, bs, parametric, warnings, offset)
        offset += len(group)
    if parametric and design.timeline.markerPosition-start > 1:
        try:
            design.timeline.timelineGroups.add(start, design.timeline.markerPosition-1).name = 'Poly Shards'
        except RuntimeError:
            pass    # grouping is cosmetic
    return count, warnings


def _build_group(items, cfg, bs, parametric, warnings, offset):
    comp, frame = items[0].comp, items[0].frame
    is_profile = adsk.fusion.Profile.cast(items[0].entity) is not None
    feats = comp.features
    ops = adsk.fusion.FeatureOperations

    if bs.output == LINES:
        plane = items[0].entity.parentSketch.referencePlane if is_profile else items[0].entity
        sk = comp.sketches.addWithoutEdges(plane)
        sk.name = 'Shard cut lines'
        sk.isComputeDeferred = True
        for it in items:
            for c in it.cuts:
                sk.sketchCurves.sketchLines.addByTwoPoints(*(sk.modelToSketchSpace(frame.to3d(*p)) for p in (c.a, c.b)))
        sk.isComputeDeferred = False
        return sum(len(it.shards) for it in items)

    if is_profile:
        ei = feats.extrudeFeatures.createInput(_collection(it.entity for it in items), ops.NewBodyFeatureOperation)
        ei.setDistanceExtent(False, V(bs.height))
        ext = feats.extrudeFeatures.add(ei)
        ext.name = 'Shard outline'
        height = to_cm(bs.height)
        bodies = list(ext.bodies)
        targets = []
        for it in items:
            p = frame.to3d(*sl.interior_point(it.shards[0][0]), height/2)
            targets.append(next(b for b in bodies if b.pointContainment(p) == adsk.fusion.PointContainment.PointInsidePointContainment))
        z0, z1 = min(0, height), max(0, height)
        back = 1 if height < 0 else -1
    else:
        body = items[0].entity.body
        targets = [body]
        bb = body.boundingBox
        depths = [frame.depth(adsk.core.Point3D.create(x, y, z)) for x in (bb.minPoint.x, bb.maxPoint.x)
                  for y in (bb.minPoint.y, bb.maxPoint.y) for z in (bb.minPoint.z, bb.maxPoint.z)]
        z0, z1 = min(depths), max(depths)
        back = -1
    z0, z1 = z0-.1, z1+.1

    tools = {}
    cutting = [(i, _strips_body(it, cfg.gap, z0, z1)) for i, it in enumerate(items) if it.cuts]
    if cutting:
        if parametric:
            base = feats.baseFeatures.add()
            base.name = 'Shard gaps'
            base.startEdit()
            for i, tool in cutting:
                comp.bRepBodies.add(tool, base)
            base.finishEdit()
            added = list(base.bodies)
        else:
            before = {b.entityToken for b in comp.bRepBodies}
            for i, tool in cutting:
                comp.bRepBodies.add(tool)
            added = [b for b in comp.bRepBodies if b.entityToken not in before]
        # Fusion may split, merge or reorder the gap bodies, so match them by position
        tools = _assign_tools(added, items, cfg.gap, (z0+z1)/2)
    tool_tokens = {b.entityToken for bodies in tools.values() for b in bodies}
    shared = {t for t in tool_tokens if sum(any(b.entityToken == t for b in bodies) for bodies in tools.values()) > 1}
    leftovers = [b for b in (added if cutting else []) if b.entityToken not in tool_tokens]

    shards = []
    for i, (it, target) in enumerate(zip(items, targets)):
        parts = [target]
        if it.cuts and not tools.get(i):
            warnings.append('Shape %d: its cuts could not be applied.' % (i+1+offset))
        if tools.get(i):
            ci = feats.combineFeatures.createInput(target, _collection(tools[i]))
            ci.operation = ops.CutFeatureOperation
            ci.isKeepToolBodies = any(b.entityToken in shared for b in tools[i])
            cf = feats.combineFeatures.add(ci)
            found = list(cf.bodies) if parametric else [b for b in comp.bRepBodies if b.isSolid and _belongs(b, it)]
            parts = [b for b in found if b.entityToken not in tool_tokens]
        if len(parts) != len(it.shards):
            warnings.append('Shape %d: expected %d shards, got %d.' % (i+1+offset, len(it.shards), len(parts)))
        for k, b in enumerate(parts):
            b.name = 'Shard %02d-%02d' % (i+1+offset, k+1)
        shards += parts

    # gap bodies used by several shapes were kept; remove them and any unmatched ones
    for b in [b for b in comp.bRepBodies if b.entityToken in shared] + leftovers:
        if parametric:
            feats.removeFeatures.add(b)
        else:
            b.deleteMe()

    if bs.output == CHAMBER:
        _hollow(comp, frame, shards, bs, back if bs.open_back else -back, warnings)
    return len(shards)


def _assign_tools(bodies, items, gap, depth):
    """Gap bodies per item index: a body belongs to every item whose strip centre lies inside it."""
    inside = adsk.fusion.PointContainment.PointInsidePointContainment
    tools = {}
    for i, it in enumerate(items):
        for c in it.cuts:
            pts = strip_corners(c, gap)
            p = it.frame.to3d(sum(q[0] for q in pts)/4, sum(q[1] for q in pts)/4, depth)
            for b in bodies:
                if b.pointContainment(p) == inside and not any(b is x for x in tools.get(i, [])):
                    tools.setdefault(i, []).append(b)
    return tools


def cut_hint(items, cfg):
    """Warning when shapes stay uncut because the minimum width does not fit the strokes."""
    uncut = [it for it in items if not it.cuts and sl.region_area(it.region) > 1.45*cfg.size*cfg.size]
    if not uncut:
        return ''
    stroke = min(sl.inscribed_diameter(it.region) for it in uncut)
    need = cfg.min_width + cfg.gap
    if need < stroke:
        return '%d shapes stay uncut. Try a smaller shard size.' % len(uncut)
    return ('%d shapes stay uncut: minimum width plus gap (%.0f mm) is wider than the strokes (about %.0f mm). '
            'Lower Minimum shard width or Gap.' % (len(uncut), need*10, stroke*10))


def _belongs(body, it):
    """Direct modelling: does this body lie inside the outline of the item?"""
    faces = _flat_faces(body, it.frame, 1)
    if not faces:
        return False
    x, y = it.frame.to2d(faces[0][1].pointOnFace)
    return sum(sl.contains(r, x, y) for r in it.region) % 2 == 1


def _hollow(comp, frame, shards, bs, side, warnings):
    """Shells every shard from one side and sets the front thickness."""
    feats = comp.features
    ops = adsk.fusion.FeatureOperations
    wall, front = to_cm(bs.wall), to_cm(bs.front)
    open_faces = [f for b in shards for f in _extreme_faces(b, frame, side)]

    def shell(faces):
        si = feats.shellFeatures.createInput(_collection(faces), False)
        si.insideThickness = V(bs.wall)
        return feats.shellFeatures.add(si)

    hollow = list(shards)
    try:
        shell(open_faces).name = 'Shard chambers'
    except RuntimeError:
        hollow, failed = [], []
        for b in shards:
            try:
                shell(_extreme_faces(b, frame, side))
                hollow.append(b)
            except RuntimeError:
                failed.append(b.name)
        if failed:
            warnings.append('Could not hollow %s. Use thinner walls or larger shards.' % ', '.join(failed))
    if not hollow:
        return

    if abs(wall-front) > 1e-5:
        inner = []
        for b in hollow:
            outside = max(d*-side for d, f in _flat_faces(b, frame, -side))
            inner += [f for d, f in _flat_faces(b, frame, side) if abs(outside-wall-d*-side) < 1e-3]
        if inner:
            cut = front < wall
            ei = feats.extrudeFeatures.createInput(_collection(inner), ops.CutFeatureOperation if cut else ops.JoinFeatureOperation)
            ei.setDistanceExtent(False, V('-((%s) - (%s))' % (bs.wall, bs.front) if cut else '(%s) - (%s)' % (bs.front, bs.wall)))
            ei.participantBodies = hollow
            feats.extrudeFeatures.add(ei).name = 'Front thickness'
