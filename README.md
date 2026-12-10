<p align="center"><img src="docs/hero.svg" alt="Poly Shards" width="820"></p>

<p align="center">
<b>Autodesk Fusion add-in that breaks logos, letters and shapes into low-poly shards.</b><br>
Every shard can become its own hollow light chamber, ready for 3D printing and addressable LEDs.
</p>

## Examples

![Christmas tree, heart, lightning bolt, ghost, rocket and mug split into glowing shards](docs/motifs.svg)

The cuts in these pictures come from the add-in's own layout code, the glow is painted. All six motifs are in [`docs/motifs`](docs/motifs) as SVG files, ready to try in Fusion.

This is what Fusion creates from the tree: closed front, hollow back.

![The tree as LED chambers in Fusion, front and back](docs/fusion.png)

## Features

- **Straight cuts, even gaps.** Curves of the original outline stay round.
- **Three patterns** with endless variations.
- **LED chambers, solid shards or plain cut lines** in a sketch.
- **Live preview** with shard count and the space left in the tightest shard, so you know whether your LEDs fit.
- **Unique letters:** the three E's in a word can all look different, or all be the same part.
- **Editable afterwards:** height and wall thickness stay normal features in the timeline.

## Patterns

![The patterns Shards, Slant and Burst on a heart](docs/patterns.svg)

| Pattern | Look |
| --- | --- |
| Shards | Irregular pieces, like broken glass |
| Slant | Cuts follow two directions you choose |
| Burst | Cuts radiate from a point you pick |

## Install

1. Download the ZIP file from the [latest release](https://github.com/itCarl/fusion-poly-shards/releases/latest) and unpack it.
2. In Fusion open **Utilities > Add-Ins**, click **+** and choose the `PolyShards` folder.
3. Run **PolyShards**. It starts with Fusion from then on.

Fusion loads the add-in from that folder, so keep it in place. Developed and tested on Windows; macOS is untested.

## Use

The add-in adds this button to the toolbar of the Design workspace:

![Fusion toolbar, Solid tab, Poly Shards button marked in the Create group](docs/toolbar.png)

<img src="docs/dialog.png" alt="Poly Shards dialog" width="300" align="right">

1. Insert an SVG into a sketch and finish the sketch.
2. Click <img src="PolyShards/resources/64x64.png" alt="Poly Shards icon" width="20" align="top"> **Poly Shards** in the **Solid** tab, group **Create**.
3. Window-select the whole logo. Holes inside letters are skipped automatically.
4. Click **From selection** to get a matching shard size.
5. Play with **Variation** until you like the cuts.
6. Set height, wall and front thickness in the **Body** tab.
7. Click **Create**.

Flat faces of existing bodies work too. The whole body is cut.

<br clear="right">

## Settings

![Effect of shard size and unique letters](docs/options.svg)

| Setting | Effect |
| --- | --- |
| Shard size | Typical edge length. Larger means fewer shards and less wiring |
| Minimum shard width | No cut creates a narrower shard |
| Gap | Distance between shards |
| Irregularity | From calm and even to wild |
| Variation | Every number gives another arrangement |
| Unique letters | On: repeated letters get different cuts. Off: they are identical |
| Quality | Layouts tried per shape. Higher is nicer but slower |
| Main and second direction | Cut directions of the Slant pattern |
| Burst centre and growth | Origin of the Burst pattern and how much smaller the shards are near it |
| Create | LED chambers (hollow), solid shards or cut lines only |
| Height, wall, front | Dimensions of the bodies. The front is the diffuser |
| Open side | Chambers are open at the back by default |

## Tips for LED signs

- Put the LEDs and cables on a flat carrier board and set the chambers on top, open side down.
- Choose the minimum shard width from your LED strip or pixel width plus two walls.
- Prefer large shards. Each one needs at least one LED of its own.
- With [WLED](https://kno.wled.ge) you can give every shard its own segment.

## Inspiration

The idea came from [this WLED build on r/WLED](https://www.reddit.com/r/WLED/comments/1jy4y53/thank_you_wled/). Go and give it some love.

## Development

| Path | Holds |
| --- | --- |
| `PolyShards/shard_layout.py` | Plans the cuts. Plain Python, runs without Fusion |
| `PolyShards/builder.py` | Creates the Fusion geometry |
| `PolyShards/PolyShards.py` | Dialog, add-in start and stop |
| `tests/test_layout.py` | Checks the layouts, needs `shapely` |
| `tools/draw_images.py` | Draws the pictures above, needs `shapely` and `matplotlib` |
| `tools/make_icons.py` | Draws the toolbar icons, needs `Pillow` |

## License

[MIT](LICENSE)
