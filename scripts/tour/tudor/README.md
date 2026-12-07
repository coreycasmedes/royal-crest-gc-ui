# Tudor Revival parts for the house tour

Reusable Blender builders for the 1920s Highland Park Tudor remake of `/preview-3d/`. They make the
pieces Poly Haven doesn't have; the integration session places them, maps the material slots onto
the scene's `Materials` class and renders.

| File | What it does |
|---|---|
| `parts.py` | The builders. Importing it runs nothing. |
| `fetch_tudor_assets.py` | Downloads the chosen Poly Haven textures (2k or less) and models (1k) into `.tour-assets/tudor/`. |
| `preview_parts.py` | Builds every part with stand-in materials and renders a contact sheet and a test facade into `.tour-assets/tudor/preview/`. |
| `tour_scene.py` | The tour itself: the full house (front from the parts, furnished ground floor under a lifting roof, back terrace) on the photo.py street, the scroll camera, and the frame render. On top of photo.py's look it adds a cloud backplate, aerial haze and a softer tone curve (`--no-grade` turns them off), weathering, lawn tone and mowing stripes, the everyday clutter of a lived-in house (AC unit, meter, hose reel, vents, mailbox), and camera motion blur (`--shutter`, `--no-blur`). See CLAUDE.md, "House tour frames". |
| `photo.py` | The look reference: the test facade on a Highland Park street (HDRI sky, lawn, street, beds, oaks, neighbours) shot like a real photo. Writes `preview/photo_*.png`. |

```bash
python3 scripts/tour/tudor/fetch_tudor_assets.py
B=/Applications/Blender.app/Contents/MacOS/Blender
$B -b --factory-startup --python scripts/tour/tudor/preview_parts.py -- --sheet --facade   # Cycles, 16 samples, 400x300, CPU
$B -b --factory-startup --python scripts/tour/tudor/preview_parts.py -- --parts door,oak --engine workbench --size 1200x900
$B -b --factory-startup --python scripts/tour/tudor/photo.py -- --shots hero,street,entry   # GPU, 128 samples, 1600x900
$B -b --factory-startup --python scripts/tour/tudor/photo.py -- --shots hero --sky midday --samples 32 --size 800x450
```

Using a part from a build script:

```python
sys.path.insert(0, str(REPO / "scripts/tour/tudor"))
import parts                       # puts .tour-assets/pylib on sys.path, as build_scene.py does
win = parts.leaded_casement(1.8, 1.55, lights=3, transom=True)
win.location = (-4.3, 2.0, 1.25)   # you place, rotate and parent; parts never do
```

## Conventions

- **Axes:** Blender axes, metres, z up. Every part is built at the origin facing -Y, like Poly Haven models. Parts don't use `T()` page coordinates; convert where you place them.
- **Wall-mounted parts** (windows, door, gable, chimney, quoins, trim, fig) put the wall's outer face on the plane y = 0, with the wall running into +y.
- **Returns:** each builder returns a root empty at the origin. Its meshes are parented with identity transforms, so no rotations are baked and nothing assumes a parent. Root custom properties give the sizes you need, for example `opening_width`, `opening_bottom` and `opening_top` (the rough opening to cut in a wall), plus `wall_depth_min`, `rise`, `eave_z` and `springing`.
- **Bevels:** hard-edged parts carry a live Bevel modifier (limit by angle), as `finish()` does. Slates, cames and leaves don't, to keep face counts down.
- **`piece_rand`:** a FACE float attribute (0..1) on every mesh. It is the same across one brick unit, slate, timber member, plank, stone block, flagstone or leaf card. Read it with an Attribute node (type Geometry) to vary tone and roughness per piece. Leaf cards mix a per-twig value with a per-card value, so foliage varies in clumps.
- **`UVMap`:** metre-scale UVs, where 1 unit = 1 m. Each face is projected in its own plane (u level, v up the face), so steep roof planes don't streak. Slates and flagstones get a random UV offset per piece, so a stone texture never repeats in step. Bark UVs run around and along each branch in metres. Leaf cards map into the leaf atlas (2 x 2 cells).

## Material slots

Materials are placeholders named by slot; each has only a viewport colour. Map them by material name.

| Slot | Used by | Suggested Poly Haven texture |
|---|---|---|
| `brick` | chimney, preview walls | `medieval_red_brick` (variegated red-brown with dark clinkers); `castle_brick_02_red` for a dirtier chimney |
| `stucco` | gable and wall infill, dormer cheeks, soffits | `white_stucco`, tinted warm off-white |
| `timber` | half-timbering, bargeboards, fascias, roof deck, oak window frames | `rough_wood`, darkened to stained oak |
| `door_wood` | door planks, frame, threshold | `wood_table_worn` |
| `stone` | surrounds, mullions, sills, labels, quoins, weatherings, coping, step | `rough_concrete` (cast stone is concrete), tinted limestone cream |
| `slate` | every slate | `dark_rock` at about 0.35 m, low normal strength, tone from `piece_rand` (blue-grey, green-grey, purple-grey). `roof_slates_02` (tiles both ways) suits distant LOD planes. |
| `glass` | casement quarries, lantern | none (tinted transmission) |
| `lead` | cames | none (dark grey, a little metallic) |
| `iron` | casement frames, hinges, ring, grille, lantern | none |
| `copper` | gutters, valleys, downspout | none (brown patina with a little verdigris) |
| `clay` | ridge tiles, chimney pots | none |
| `bark` | live oak | `jolcham_oak_bark_01` (has a displacement map) |
| `leaf` | oak, boxwood and fig cards | the generated atlas, see below |
| `leaf_core` | boxwood core | none (very dark green) |
| `leaf_dry` | leaf litter | none (tan to brown, from `piece_rand`) |
| `curtain` | curtains behind the glass | none (cream, sheen) |
| `interior` | the dim room box behind windows, grille backing | none (near black, warm) |
| `glow` | lantern flame | emission |
| `paving` | flagstones | `worn_rock_natural_01` (warm Texas limestone flags) |
| `mulch` | beds (no part uses it yet) | `wood_chips` |

`preview_parts.py` has stand-in versions of all of these. They are worth copying as recipes:
- `piece_rand` tone and roughness ramps
- ambient-occlusion grime in crevices
- a darker wall foot from world height
- pointiness edge wear on stone and door wood
- moss in the slate overlaps from a short-distance AO mask
- faint noise bump on the glass, for waviness
- translucency on the leaves

The cutaway fade is not wired in the stand-ins.

**Leaf atlas:** `parts.leaf_atlas()` draws `.tour-assets/tudor/generated/live_oak_leaves.png` with numpy on first use. It holds four sprigs of small elliptic live oak leaves, in sRGB with straight alpha. We draw it ourselves, so it is CC0 by construction and the pipeline stays reproducible. The `leaf` material carries its path as the custom property `atlas`. Use the alpha through a Transparent BSDF, and mix in about 30% Translucent. Alpha cards stack, so keep `transparent_max_bounces` at 16 or more (the preview uses 24).

## Parts

### Windows and doors
- **`leaded_casement(width, height, lights=3, cames="diamond", stone_surround=True, transom=False, reveal=0.18, label=True, interior="curtains", seed)`**
  - `width` and `height` are the daylight opening of the whole group. `lights` is a count across, or `(across, tiers)`.
  - The stone surround is swept as one profile, so its chamfer mitres at the corners. Mullions are chamfered both sides; the sill has horns, a weathered top and a drip groove; the label (hood) mould has square stops.
  - The glass sits `reveal` back from the wall face. Each diamond or grid quarry is its own pane, tilted a fraction of a degree, with raised lead cames and an iron casement frame on the lower lights.
  - `interior="curtains"` adds pleated curtains and a shallow dim room box; `"dark"` gives the box only; `None` gives neither. Pass `None` where the real interior is modelled (the cutaway stop).
  - `stone_surround=False` gives an oak surround for half-timbered walls and dormers.
  - Origin: centre of the opening at sill-top height.
- **`tudor_arch_door(width=1.05, height=2.3, depth=0.36, rise=None, speakeasy=True, step=True, hood=True, seed)`**
  - A true four-centred arch (`TudorArch`, solved numerically; `rise` defaults to 0.27 x width) inside a square-headed cast stone frame, with spandrels and a hood mould. The frame has two orders: a 2.5 cm step, a chamfer and the soffit.
  - Inside is an oak frame and a recessed plank door with random plank thickness and V gaps. The ironwork is two strap hinges with spear ends, nail heads and pintles, a ring pull on a backplate, a keyhole plate and a small grille.
  - Also a bullnosed stone step and an oak threshold.
  - Origin: threshold level. `springing` is in props.

### Walls
- **`half_timber_gable(span, rise, thickness=0.2, pattern="braced", post_spacing=1.2, rail_frac=0.42, openings=(), seed)`**
  - A sill beam, rafters that meet at the apex and sit on the sill, a king post, a rail, then posts, studs and curved arch braces. Patterns: `braced`, `close_studs` or `cross`.
  - Members butt rather than overlap, so nothing z-fights. Each is bowed a few millimetres, lifted and twisted slightly, and gets oak pegs at its ends.
  - The stucco face sits 2 cm behind the timber face, at y = 0.02.
  - `openings` are kept clear and framed, ready for a window.
- **`half_timber_wall(width, height, thickness, pattern, post_spacing, rails=1, openings, seed)`**: the rectangular version.

### Chimney
- **`tudor_chimney(width=2.2, depth=0.75, height=11.5, pots=3, eave=6.2, back=0.9, seed)`**
  - A stone plinth, two shoulders with sloped cast stone weatherings (sides and front), and an upper stack with a sunk panel.
  - At the top: three corbelled brick courses, a stone crown with flaunching, and 2 or 3 clay pots of different heights, each leaning slightly.
  - Above `eave` the stack also runs `back` into +y, so it stands clear of the roof.

### Roofs
- **`slate_field(...)`** (the shared core):
  - Real slates, each a solid, laid in graduated courses (about 56 cm long at the eave down to 36 cm at the ridge) with a double eave course, about 7.6 cm headlap and half bond.
  - Widths are random. Each slate rests on the two courses below and is tilted, rotated and jittered; about 15% have a chipped corner. A timber deck sits underneath.
- **`steep_roof(width, depth, pitch=52, ridge="x"|"y", eave_overhang, gable_overhang, sag=0.02, gutters, bargeboards=True|"front"|False, ridge_tiles, clip=(), seed)`**
  - Boxed eaves (fascia and soffit), copper half-round gutters with a bead, end caps and hangers.
  - Clay half-round ridge tiles, each a little off line.
  - Bargeboards with a pendant finial. The ridge sags slightly (2 cm by default).
  - `ridge="y"` gives a front-facing gable.
  - `clip` takes `(point, normal)` half-spaces in the part's coordinates. Slates are kept where `(p - point) . normal >= 0`, which is how a cross gable or dormer stops cleanly at the main roof plane (see the facade in `preview_parts.py`).
  - Origin: centre of the footprint at wall-plate height; the eave drops below it.
- **`catslide(width, run, pitch=52, kick=0.8, kick_pitch=32, ...)`**: one long slope falling toward -y, with a gentler sprocketed kick at the eave, a gutter and bargeboards on both sides. Origin: the top edge, where it meets the main roof.
- **`dormer(width, height, pitch, roof_pitch, front="half_timber"|"stucco", window=True, seed)`**: a close-studded front and gable, an oak-framed leaded window, stucco cheeks, and a slate roof clipped to the host roof plane. Origin: where the front stands on the host roof.
- **`valley_flashing(p_top, p_bottom, normal_a, normal_b, width)`**: a folded copper valley.
- **`downspout(height, offset, leader_head=True)`**: a copper downspout with a leader head, wall straps and a shoe.

### Stone trim
- **`quoins`**: L-shaped blocks alternating long and short faces, 1.5 cm proud. Built for a right-hand corner; rotate the root by -90 degrees about z for a left-hand one.
- **`sill`**, **`lintel(keystone=)`**, **`coping(kind="saddleback"|"weathered")`**, **`string_course`** and **`label`** (a stand-alone hood mould). Coping and string courses come in separate stones with joints.

### Grounds and planting
- **`live_oak(height=9, spread=16, seed, leaf_cards=12000)`**
  - Shape:
    - A short, root-flared, ridged trunk.
    - 6 to 8 limbs that rise and then run out nearly level. Two lower limbs droop toward the lawn before turning up.
    - Secondary branches and twigs fill the crown, under a soft height limit.
  - Mesh:
    - Tubes framed by parallel transport, with bark furrows modelled in the trunk and limbs, and bark UVs.
    - About 17k bark faces and 24k leaf faces per tree.
  - Leaves: clumped atlas cards with per-clump colour, so the crown breaks up with sky gaps.
- **`boxwood(size, shape="ball"|"hedge", cards)`**: clipped box, a dark core with small leaf cards ray-cast onto its surface.
- **`creeping_fig(width, height, density)`**: leaf cards pressed onto a wall face, thick at the foot with a ragged top. It sells "old house" on brick and on the chimney.
- **`flagstone_walk(length, width, stone, joint)`**: irregular Voronoi flags with 1.8 cm joints, each slightly proud, sunk or tilted, with rough edges.
- **`leaf_litter(size, count)`**: small curled fallen leaves, thicker toward the middle.
- **`gas_lantern(kind="post"|"wall")`**: a tapered glass head with an iron cage and pyramid cap, a flame, and a warm point light.

## Poly Haven assets

All CC0. `fetch_tudor_assets.py` downloads them to `.tour-assets/tudor/textures` and `.tour-assets/tudor/models`.

**Textures**, chosen from thumbnails for a Highland Park Tudor:
- **`medieval_red_brick`**: the closest to variegated red-brown clinker brick. `mixed_brick_wall` has too many white bricks, and `brick_wall_001` is too even.
- **`white_stucco`**: fine and granular, without the damage in `white_rough_plaster`.
- **`rough_wood`**: an adzed, weathered grain that reads as old oak beams. The plank textures (`medieval_wood`, `dark_wooden_planks`) carry plank seams, which beams don't have.
- **`rough_concrete`**: cast stone is concrete. `white_sandstone_blocks_02` has block joints baked in, which fight the modelled surrounds.
- **`dark_rock`**: for each slate's face. Since slates are geometry, the texture needs no slate pattern, and `roof_slates_02` would double the joints.
- Also downloaded:
  - `roof_slates_02`, for distant roof planes
  - `worn_rock_natural_01`, for flagstones
  - `jolcham_oak_bark_01`, which is real oak bark with displacement
  - `wood_table_worn`, for the door
  - `wood_chips` and `forest_leaves_02`, for beds under the oaks

**Models:**
- `street_lamp_02`: a wall carriage lantern, the right shape for the entry. `Lantern_01` is a hurricane oil lamp and `wooden_lantern_01` a camping lantern, so neither fits.
- `planter_pot_clay`, `fern_02`, `periwinkle_plant` (ground cover under the oaks) and `large_iron_gate`.
- For the interior: `wooden_bookshelf_worn`, `gothic_coffee_table`, `WoodenTable_01` and `Chandelier_02`.
- **Not taken:** `shrub_01..04`. They are wild, weedy shrubs, so the clipped boxwood is built here instead.

## Photo look (`photo.py`)

What turns the parts into something that reads as a photograph, roughly in order of how much it matters:

1. **A real sky.** A Poly Haven pure-sky HDRI lights the scene; its sun is found (brightest pixel) and the
   sky is turned so the sun rakes across the facade from the camera's front left. `golden` is
   `qwantani_late_afternoon_puresky` (sun at 19 degrees, the default vibe); `midday` is
   `kloofendal_48d_partly_cloudy_puresky`, with cumulus.
2. **Context.** Street (`asphalt_02`) with 15 cm curbs, a jointed broom-finish sidewalk and driveway
   (`brushed_concrete`), a parkway, oaks over the street and behind the roof, property-line hedges, the
   house itself instanced mirrored on the next lots, and `island_tree_02` far off to close the skyline.
3. **Grass.** St. Augustine as hair strands (260k parents, 5 children each), densest near the camera,
   masked off paving, beds and the house. Each blade has its own green, a few are dry, roots are dark
   and tips light. Set `hair_length` after any velocity setting: it is stored as `normal_factor`.
4. **Planting beds** with curved fronts, mulch, steel edging, boxwood, a low hedge, ferns, periwinkle
   and clay pots by the door.
5. **A photographer's camera.** Level, with lens shift for height so verticals stay vertical; 28 mm
   for the street view, 50 mm at f/2.8 for the entry. AgX Medium High Contrast, +0.3 exposure.
6. **Lens and sensor.** Fog-glow bloom, slight barrel distortion and dispersion in the compositor;
   vignette and fine grain on the saved file (`finish`).
7. **Lived in.** Lamps on behind the curtains (a faint warm `interior`), the gas lantern lit.

Cost on the M2 GPU: about 4 GB at peak; roughly 1 minute a shot at 800x450 and 32 samples.

## Realism bar: what each part does about it

| Problem | What the parts do |
|---|---|
| Uniform tone | `piece_rand` on every piece; clumped leaf colour |
| Grime | the stand-ins show AO and wall-foot recipes |
| Flat geometry | Real depth where it shows: slates with thickness, tilt and overlap; timbers 2 cm proud; glass 18 cm back; profiled sills, labels and arch orders; corbelled chimney cap; strap hinges and nail heads |
| Nothing straight | ridge sag, bowed timbers, jittered slates, leaning pots |
| Glass | tinted quarries at different tilts, raised cames, curtains and a dim room behind |
| Scale | brick on a 20 x 6.5 cm module (from the texture), slates 30 to 56 cm, sills about 5.5 cm thick at the nose, door 2.25 to 2.3 m |

## Known gaps

- **Brick** relies on the texture (no per-brick geometry). Use its displacement map, or the bump from `disp` as the stand-in does, so mortar catches raking light. The chimney's "decorative brick" is the corbelling and a sunk panel; diaper patterns would be a shader job.
- **Stone joints:** stone surrounds are single pieces, with no block joints. The long sills, copings and string courses are jointed.
- **Valleys** are a folded copper strip laid over the intersection, so slates aren't cut to the valley line. At 3 to 5 m it reads fine. Dormer cheeks have no step flashing.
- **The live oak** is good at 10 m and more. Up close the cards show as flat sprigs, and the joints between limbs are plain intersections, with no branch collars.
- **Ivy:** the creeping fig is cards only; there are no visible stems.
- **`quoins`** handle outside corners only. Boxwood hedges (`shape="hedge"`) are thinner at the ends than along the sides.
- **Not built:** the oriel or bay window and the wrought iron railing. Bed edging is in `photo.py`.
- **Renders:** the part previews used Cycles at 16 samples, 400 x 300, on the CPU (the main render held the GPU), so expect some denoiser smoothing. The `photo_*` shots are full GPU renders.
