"""Poly Shards: Fusion add-in that splits logos and letters into low-poly shards."""
import json
import math
import os
import traceback

import adsk.core
import adsk.fusion

from . import board_layout
from . import builder
from . import shard_layout as sl

CMD_ID = 'itcarlPolyShards'
PANEL_ID = 'SolidCreatePanel'
HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS_FILE = os.path.join(HERE, 'settings.json')
with open(os.path.join(HERE, 'PolyShards.manifest'), encoding='utf-8') as _f:
    VERSION = json.load(_f)['version']
PATTERNS = {'Shards (irregular)': 'shards', 'Slant (two directions)': 'slant', 'Burst (from a point)': 'burst',
            'Shatter (spider web)': 'shatter'}

DEFAULTS = {
    'pattern': 'Shards (irregular)', 'size': '36 mm', 'min_width': '11 mm', 'gap': '2 mm', 'irregularity': 50, 'seed': 1, 'tries': 3, 'unique': True,
    'angle_a': '62 deg', 'angle_b': '-35 deg', 'growth': 50, 'skip_counters': True, 'preview': True,
    'output': builder.CHAMBER, 'height': '15 mm', 'wall': '1.6 mm', 'front': '1 mm', 'open': 'Back',
    'board': builder.NO_BOARD, 'board_shape': builder.RECTANGLE, 'margin': '10 mm', 'radius': '8 mm', 'thickness': '7 mm', 'pocket': '1.5 mm', 'clearance': '0.2 mm',
    'hole': '6 mm', 'piece_width': '10.5 mm', 'piece_length': '17 mm', 'recess': '1 mm', 'channel_width': '4 mm', 'channel_depth': '3 mm',
}
BOARD_KEYS = ('margin', 'radius', 'thickness', 'pocket', 'clearance', 'hole', 'piece_width', 'piece_length', 'recess',
              'channel_width', 'channel_depth')

app = adsk.core.Application.get()
handlers = []       # command definition handlers, live as long as the add-in
cmd_handlers = []   # handlers of the open dialog
cache = {'key': None, 'items': None}


def load_settings():
    s = dict(DEFAULTS)
    try:
        with open(SETTINGS_FILE, encoding='utf-8') as f:
            s.update({k: v for k, v in json.load(f).items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    return s


def report(where):
    text = traceback.format_exc()
    app.log('Poly Shards %s failed:\n%s' % (where, text))
    return text.strip().splitlines()[-1]


def on(event, base, func, keep):
    class Handler(base):
        def notify(self, args):
            try:
                func(args)
            except Exception:
                app.userInterface.messageBox('Poly Shards: %s\n\nDetails are in the Text Commands window.' % report(func.__name__))
    h = Handler()
    event.add(h)
    keep.append(h)


# ---------------------------------------------------------------- dialog

def created(args):
    cmd = args.command
    cache.update(key=None, items=None)
    s = load_settings()
    cmd.setDialogInitialSize(380, 620)
    cmd.okButtonText = 'Create'
    unit = adsk.fusion.Design.cast(app.activeProduct).unitsManager.defaultLengthUnits

    inputs = cmd.commandInputs
    t1 = inputs.addTabCommandInput('tabLayout', 'Layout').children
    sel = t1.addSelectionInput('shapes', 'Shapes', 'Select sketch profiles (letters, logo) or flat faces of bodies')
    sel.addSelectionFilter('Profiles')
    sel.addSelectionFilter('PlanarFaces')
    sel.setSelectionLimits(1, 0)

    def dropdown(parent, key, name, options):
        d = parent.addDropDownCommandInput(key, name, adsk.core.DropDownStyles.TextListDropDownStyle)
        for o in options:
            d.listItems.add(o, o == s[key])
        if not d.selectedItem:
            d.listItems.item(0).isSelected = True
        return d

    def value(parent, key, name, tip, units=None):
        v = parent.addValueInput(key, name, units or unit, adsk.core.ValueInput.createByString(s[key]))
        v.tooltip = tip

    def slider(parent, key, name, low, high, tip):
        i = parent.addIntegerSliderCommandInput(key, name, low, high)
        i.valueOne = s[key]
        i.tooltip = tip

    def check(parent, key, name, tip):
        parent.addBoolValueInput(key, name, True, '', s[key]).tooltip = tip

    dropdown(t1, 'pattern', 'Pattern', PATTERNS)
    k = t1.addSelectionInput('whole', 'Keep whole', 'Shapes that stay one piece: no cuts, but still a chamber with an LED. Optional.')
    k.addSelectionFilter('Profiles')
    k.addSelectionFilter('PlanarFaces')
    k.setSelectionLimits(0, 0)
    value(t1, 'size', 'Shard size', 'Typical edge length of a shard. Larger = fewer shards and less wiring.')
    b = t1.addBoolValueInput('suggest', 'Suggest size', False, '', False)
    b.text = 'From selection'
    b.tooltip = 'Sets a shard size that gives about four shards per letter.'
    value(t1, 'min_width', 'Minimum shard width', 'No cut may create a shard narrower than this. Use LED width plus walls.')
    value(t1, 'gap', 'Gap', 'Distance between neighbouring shards.')
    slider(t1, 'irregularity', 'Irregularity %', 0, 100, '0 = calm and even, 100 = wild.')
    t1.addIntegerSpinnerCommandInput('seed', 'Variation', 1, 9999, 1, s['seed']).tooltip = 'Every number gives another arrangement of the cuts.'
    check(t1, 'unique', 'Unique letters',
          'On: repeated letters (B, B, B) each get their own cuts. Off: repeated letters get identical cuts, so parts can be printed several times.')
    slider(t1, 'tries', 'Quality', 1, 12, 'Layouts tried per shape; the best one wins. Higher = nicer but slower.')
    value(t1, 'angle_a', 'Main direction', 'Slant pattern: main cut direction.', 'deg')
    value(t1, 'angle_b', 'Second direction', 'Slant pattern: second cut direction.', 'deg')
    c = t1.addSelectionInput('center', 'Centre', 'Burst and Shatter: point the cuts radiate from. Empty = middle of the selection')
    for f in ('SketchPoints', 'Vertices', 'ConstructionPoints'):
        c.addSelectionFilter(f)
    c.setSelectionLimits(0, 1)
    slider(t1, 'growth', 'Growth %', 0, 100, 'Burst and Shatter: how much smaller the shards are near the centre.')
    check(t1, 'skip_counters', 'Skip letter holes',
          'Ignores selected profiles that are holes of other selected profiles (inside of O, B, R), so you can window-select a logo.')
    check(t1, 'preview', 'Live preview', 'Shows the cuts while you change values.')
    t1.addTextBoxCommandInput('info', 'Result', 'Select profiles or faces.', 3, True)

    t2 = inputs.addTabCommandInput('tabBody', 'Body').children
    dropdown(t2, 'output', 'Create', (builder.CHAMBER, builder.SOLID, builder.LINES))
    value(t2, 'height', 'Height', 'Extrusion height for sketch profiles. Ignored for faces: the whole body is cut.')
    value(t2, 'wall', 'Wall thickness', 'Side walls of the LED chambers.')
    value(t2, 'front', 'Front thickness', 'Closed side of the chamber, the diffuser.')
    dropdown(t2, 'open', 'Open side', ('Back', 'Front')).tooltip = 'Back = the sketch plane, or the side opposite to a selected face.'

    t3 = inputs.addTabCommandInput('tabBoard', 'Base board').children
    dropdown(t3, 'board', 'Base board', (builder.NO_BOARD, builder.PRINTED_BOARD, builder.WOOD_BOARD)).tooltip = (
        'Board behind the shards: pockets in the front to glue the shards in, an LED hole per shard, recesses for the strip '
        'pieces and wire channels in the back so it hangs flush on the wall. Wood: saves a 1:1 paper template instead.')
    dropdown(t3, 'board_shape', 'Shape', (builder.RECTANGLE, builder.OUTLINE)).tooltip = (
        'Rounded rectangle around everything, or a board that follows the outline of the shapes at the margin distance.')
    value(t3, 'margin', 'Margin', 'Board edge around the logo.')
    value(t3, 'radius', 'Corner radius', 'Rounded corners of the board.')
    value(t3, 'thickness', 'Thickness', '3D-printed board: total thickness.')
    value(t3, 'pocket', 'Pocket depth', 'Depth of the pockets the shards are glued into.')
    value(t3, 'clearance', 'Pocket clearance', 'Pockets are this much larger than the shards on every side.')
    value(t3, 'hole', 'LED hole', 'Square hole through the board for the LED (5050 LED: 5 mm plus a little).')
    value(t3, 'piece_width', 'Strip piece width', 'One piece of LED strip with one LED sits in a recess in the back. Strip width plus a little.')
    value(t3, 'piece_length', 'Strip piece length', 'Length of one cut piece (60 LEDs/m: 16.7 mm) plus a little.')
    value(t3, 'recess', 'Strip recess depth', 'Depth of the strip piece recess in the back.')
    value(t3, 'channel_width', 'Channel width', 'Wire channels in the back, from the pads of one strip piece to the next and to the board edge.')
    value(t3, 'channel_depth', 'Channel depth', 'Depth of the wire channels and of the solder pad pockets (full strip width at both ends '
          'of every piece). Deep enough for wires and solder joints.')

    show_inputs(inputs)
    on(cmd.inputChanged, adsk.core.InputChangedEventHandler, changed, cmd_handlers)
    on(cmd.validateInputs, adsk.core.ValidateInputsEventHandler, validate, cmd_handlers)
    on(cmd.executePreview, adsk.core.CommandEventHandler, preview, cmd_handlers)
    on(cmd.execute, adsk.core.CommandEventHandler, execute, cmd_handlers)
    on(cmd.destroy, adsk.core.CommandEventHandler, destroyed, cmd_handlers)


def destroyed(args):
    cmd_handlers.clear()
    cache.update(key=None, items=None)      # do not hold on to Fusion objects of a closed dialog


def get(inputs, key):
    i = inputs.itemById(key)
    for tab in ('tabLayout', 'tabBody', 'tabBoard'):
        if i:
            break
        t = inputs.itemById(tab)
        i = t.children.itemById(key) if t else None
    return i


def show_inputs(inputs):
    pattern = PATTERNS[get(inputs, 'pattern').selectedItem.name]
    output = get(inputs, 'output').selectedItem.name
    hollow = output == builder.CHAMBER
    for key in ('angle_a', 'angle_b'):
        get(inputs, key).isVisible = pattern == 'slant'
    for key in ('center', 'growth'):
        get(inputs, key).isVisible = pattern in ('burst', 'shatter')
    get(inputs, 'height').isVisible = output != builder.LINES
    for key in ('wall', 'front', 'open'):
        get(inputs, key).isVisible = hollow
    board = get(inputs, 'board').selectedItem.name
    for key in BOARD_KEYS:
        get(inputs, key).isVisible = board != builder.NO_BOARD and (key != 'thickness' or board == builder.PRINTED_BOARD)
    get(inputs, 'board_shape').isVisible = board != builder.NO_BOARD
    if board != builder.NO_BOARD:
        get(inputs, 'radius').isVisible = get(inputs, 'board_shape').selectedItem.name == builder.RECTANGLE


def selected(inputs, key='shapes'):
    i = get(inputs, key)
    return [i.selection(k).entity for k in range(i.selectionCount)]


def changed(args):
    inputs = args.firingEvent.sender.commandInputs
    if args.input.id == 'suggest':
        shapes = selected(inputs)
        if shapes:
            size = builder.suggest_size(builder.read_items(shapes, get(inputs, 'skip_counters').value))
            get(inputs, 'size').expression = '%.0f mm' % max(1, size*10)
    if args.input.id in ('pattern', 'output', 'board', 'board_shape'):
        show_inputs(inputs)


def read_inputs(inputs):
    """Dialog values as (settings dict, layout settings, body settings)."""
    s = {}
    for key, default in DEFAULTS.items():
        i = get(inputs, key)
        if key in ('pattern', 'output', 'open', 'board', 'board_shape'):
            s[key] = i.selectedItem.name
        elif key in ('irregularity', 'tries', 'growth'):
            s[key] = i.valueOne
        elif isinstance(default, (bool, int)):
            s[key] = i.value
        else:
            s[key] = i.expression

    def num(key):
        return get(inputs, key).value

    cfg = sl.Settings(pattern=PATTERNS[s['pattern']], size=num('size'), min_width=num('min_width'), gap=num('gap'),
                      irregularity=s['irregularity']/100, angle_a=math.degrees(num('angle_a')), angle_b=math.degrees(num('angle_b')),
                      growth=s['growth']/100, seed=s['seed'], tries=s['tries'], unique=s['unique'])
    bs = builder.BodySettings(output=s['output'], height=s['height'], wall=s['wall'], front=s['front'], open_back=s['open'] == 'Back',
                              skip_counters=s['skip_counters'])
    board = builder.BoardSettings(kind=s['board'], shape=s['board_shape'], **{k: s[k] for k in BOARD_KEYS})
    return s, cfg, bs, board


def validate(args):
    inputs = args.firingEvent.sender.commandInputs
    args.areInputsValid = False
    output = get(inputs, 'output').selectedItem.name
    lengths = ['size', 'gap', 'min_width']
    if output == builder.CHAMBER:
        lengths += ['wall', 'front']
    if not all(get(inputs, k).isValidExpression for k in lengths+['angle_a', 'angle_b', 'height']):
        return
    v = {k: get(inputs, k).value for k in lengths+['height']}
    if min(v[k] for k in lengths) <= 0 or v['gap'] >= v['size']/3:
        return
    height = abs(v['height'])
    if output != builder.LINES and height < 1e-4:
        return
    if output == builder.CHAMBER:
        if v['wall'] >= v['size']/4 or v['front'] >= height or v['wall'] >= height:
            return
    board = get(inputs, 'board').selectedItem.name
    if board != builder.NO_BOARD:
        if not all(get(inputs, k).isValidExpression for k in BOARD_KEYS):
            return
        if min(get(inputs, k).value for k in BOARD_KEYS if k != 'clearance') <= 0 or get(inputs, 'clearance').value < 0:
            return
        if board == builder.PRINTED_BOARD and (output == builder.LINES or
                                               get(inputs, 'pocket').value + max(get(inputs, 'channel_depth').value, get(inputs, 'recess').value)
                                               >= get(inputs, 'thickness').value):
            return
    args.areInputsValid = get(inputs, 'shapes').selectionCount > 0


def layout_for(inputs, cfg, bs):
    """Computed items; cached so that Create uses exactly the previewed layout."""
    shapes = selected(inputs)
    center = selected(inputs, 'center') if cfg.pattern in ('burst', 'shatter') else []
    whole = {builder.entity_key(e) for e in selected(inputs, 'whole')}
    key = (repr(cfg), bs.skip_counters, tuple(e.entityToken for e in shapes), tuple(e.entityToken for e in center), tuple(sorted(whole)))
    if cache['key'] != key:
        items = builder.read_items(shapes, bs.skip_counters)
        for it in items:
            it.whole = builder.entity_key(it.entity) in whole
        if cfg.pattern in ('burst', 'shatter'):
            point = None
            if center:
                point = center[0].worldGeometry if adsk.fusion.SketchPoint.cast(center[0]) else center[0].geometry
            builder.set_burst_center(items, cfg, point)
        builder.compute(items, cfg)
        cache.update(key=key, items=items)
    return cache['items']


def describe(items, cfg, bs):
    room = min(sl.inscribed_diameter(r) for it in items for r in it.shards) - cfg.gap
    if bs.output == builder.CHAMBER:
        room -= 2*builder.to_cm(bs.wall)
    text = '%d shapes, %d shards.<br>Tightest shard has room for about %.0f mm diameter.' % (
        len(items), sum(len(it.shards) for it in items), max(0, room*10))
    hint = builder.cut_hint(items, cfg)
    return text + ('<br><b>%s</b>' % hint if hint else '')


def preview(args):
    inputs = args.command.commandInputs
    s, cfg, bs, board = read_inputs(inputs)
    args.isValidResult = False
    if not s['preview']:
        return
    items = layout_for(inputs, cfg, bs)
    get(inputs, 'info').formattedText = describe(items, cfg, bs)
    draw(items, cfg.gap)


def draw(items, gap):
    root = adsk.fusion.Design.cast(app.activeProduct).rootComponent
    for it in items:
        if not it.cuts:
            continue
        coords, index = [], []
        for c in it.cuts:
            k = len(coords)//3
            for x, y in builder.strip_corners(c, gap):
                p = it.frame.to3d(x, y, .01)
                coords += [p.x, p.y, p.z]
            index += [k, k+1, k+2, k, k+2, k+3, k+2, k+1, k, k+3, k+2, k]
        group = root.customGraphicsGroups.add()
        if it.occ:
            group.transform = it.occ.transform2
        mesh = group.addMesh(adsk.fusion.CustomGraphicsCoordinates.create(coords), index, [], [])
        mesh.color = adsk.fusion.CustomGraphicsSolidColorEffect.create(adsk.core.Color.create(255, 90, 20, 255))
        mesh.depthPriority = 5


def execute(args):
    inputs = args.command.commandInputs
    s, cfg, bs, board = read_inputs(inputs)
    try:
        items = layout_for(inputs, cfg, bs)
        count, warnings, plans = builder.build(items, cfg, bs, board)
        hint = builder.cut_hint(items, cfg)
        if hint:
            warnings.append(hint)
    except Exception:
        args.executeFailed = True
        args.executeFailedMessage = 'Poly Shards: %s' % report('build')
        return
    with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
        json.dump(s, f, indent=1)
    if board.kind == builder.WOOD_BOARD and plans:
        save_template(plans, warnings)
    app.log('Poly Shards %s: %d shards. %s' % (VERSION, count, ' '.join(warnings)))
    if warnings:
        app.userInterface.messageBox('%d shards created.\n\n%s' % (count, '\n'.join(warnings)), 'Poly Shards')


def save_template(plans, warnings):
    """Asks where to save the 1:1 paper template(s) of a wood board."""
    dlg = app.userInterface.createFileDialog()
    dlg.title = 'Save the 1:1 template for the wood board'
    dlg.filter = 'SVG (*.svg)'
    dlg.initialFilename = 'poly-shards-template.svg'
    if dlg.showSave() != adsk.core.DialogResults.DialogOK:
        warnings.append('No template saved.')
        return
    path = dlg.filename
    for k, plan in enumerate(plans):
        name = path if len(plans) == 1 else '%s-%d.svg' % (path[:-4] if path.lower().endswith('.svg') else path, k+1)
        with open(name, 'w', encoding='utf-8', newline='\n') as f:
            f.write(board_layout.template_svg(plan, mirror_front=plan['mirror_front']))
    warnings.append('Template saved: %s. Print it at 100 %% and check the 100 mm bar.' % path)


# ---------------------------------------------------------------- add-in

def remove(ui):
    panel = ui.allToolbarPanels.itemById(PANEL_ID)
    for item in (panel.controls.itemById(CMD_ID) if panel else None, ui.commandDefinitions.itemById(CMD_ID)):
        if item:
            item.deleteMe()


def run(context):
    try:
        ui = app.userInterface
        remove(ui)
        d = ui.commandDefinitions.addButtonDefinition(
            CMD_ID, 'Poly Shards', 'Splits letters and logos into low-poly shards with even gaps.\n\n'
            'Select sketch profiles or flat faces. Creates LED chambers, solid shards or cut lines.',
            os.path.join(HERE, 'resources'))
        on(d.commandCreated, adsk.core.CommandCreatedEventHandler, created, handlers)
        ui.allToolbarPanels.itemById(PANEL_ID).controls.addCommand(d).isPromoted = True
    except Exception:
        report('start')


def stop(context):
    try:
        remove(app.userInterface)
        handlers.clear()
        cmd_handlers.clear()
    except Exception:
        report('stop')
