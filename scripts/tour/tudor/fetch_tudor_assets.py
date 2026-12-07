"""Download the Poly Haven assets the Tudor Revival tour uses into .tour-assets/tudor/ (not committed).

Poly Haven assets are CC0: free for any use, no attribution required.
Run from the repo root:  python3 scripts/tour/tudor/fetch_tudor_assets.py

The parts in parts.py only name material slots; these are the textures and models picked to fill
them (see README.md for why each was chosen). Textures stop at 2k and models at 1k.
"""

import json
import pathlib
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[3] / ".tour-assets" / "tudor"
HEADERS = {"User-Agent": "asset-fetch/1.0"}

# slot -> (Poly Haven id, resolution). Every one tiles in both directions.
TEXTURES = {
    "brick": ("medieval_red_brick", "2k"),        # variegated red-brown with dark clinkers, 2 m tile
    "brick_alt": ("castle_brick_02_red", "2k"),   # dirtier, damp; good for the chimney and plinth
    "stucco": ("white_stucco", "2k"),             # fine granular render; tint warm off-white
    "timber": ("rough_wood", "1k"),               # adzed, weathered oak grain for half-timbering
    "door_wood": ("wood_table_worn", "1k"),       # warm worn oak for the plank door
    "stone": ("rough_concrete", "2k"),            # cast stone is concrete; tint to limestone cream
    "slate": ("dark_rock", "2k"),                 # cleft dark rock for each slate's face; tint grey-green
    "slate_far": ("roof_slates_02", "2k"),        # whole-roof slate texture for distant roof planes
    "paving": ("worn_rock_natural_01", "2k"),     # warm limestone flags (Texas flagstone)
    "bark": ("jolcham_oak_bark_01", "2k"),        # deep furrowed oak bark, has a displacement map
    "mulch": ("wood_chips", "2k"),                # bed mulch under the oaks
    "leaf_ground": ("forest_leaves_02", "2k"),    # leaf litter under the trees
    "asphalt": ("asphalt_02", "2k"),              # the street
    "concrete": ("brushed_concrete", "2k"),       # broom-finished sidewalk, driveway and curb
    "lawn": ("leafy_grass", "2k"),                # ground colour under the grass blades
}
# Pure-sky HDRIs (no ground in them): the sky, clouds and sunlight for photo renders.
HDRIS = {
    "qwantani_late_afternoon_puresky": "4k",       # warm low sun, clear: the default "golden hour" look
    "kloofendal_48d_partly_cloudy_puresky": "4k",  # high sun with big cumulus clouds: a midday look
    "table_mountain_1_puresky": "4k",              # low sun with broken cloud: golden hour with a real sky
}
TEXTURE_MAPS = {"Diffuse": "diff", "nor_gl": "nor", "Rough": "rough", "Displacement": "disp"}

MODELS = {
    "street_lamp_02": "1k",        # wall-mounted carriage lantern for the entry
    "planter_pot_clay": "1k",
    "fern_02": "1k",
    "periwinkle_plant": "1k",      # ground cover under the oaks
    "large_iron_gate": "1k",
    "wooden_bookshelf_worn": "1k",
    "gothic_coffee_table": "1k",
    "WoodenTable_01": "1k",
    "Chandelier_02": "1k",
    "island_tree_02": "1k",        # broad trees for the far background behind the oaks
    # Furnishing for the interior cutaway.
    "side_table_01": "1k",
    "ClassicConsole_01": "1k",
    "vintage_grandfather_clock_01": "1k",
    "Ottoman_01": "1k",
    "vintage_cabinet_01": "1k",     # dining sideboard
    "fancy_picture_frame_01": "1k",
    "fancy_picture_frame_02": "1k",
    "hanging_picture_frame_02": "1k",
    "ornate_mirror_01": "1k",
    "mantel_clock_01": "1k",
    "brass_candleholders": "1k",
    "book_encyclopedia_set_01": "1k",
    "antique_ceramic_vase_01": "1k",
    "ceramic_vase_02": "1k",
    "brass_vase_01": "1k",
    "wicker_basket_01": "1k",
    "wooden_bowl_01": "1k",
    "pot_enamel_01": "1k",
    "potted_plant_04": "1k",
    # The everyday clutter of a lived-in house, outside.
    "garden_hose_wall_mounted_01": "1k",
    "watering_can_metal_01": "1k",
}


def get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS)) as response:
        return response.read()


def save(url: str, path: pathlib.Path) -> None:
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(get(url))
    print(f"  {path.relative_to(ROOT)}")


def main() -> None:
    for asset, res in TEXTURES.values():
        files = json.loads(get(f"https://api.polyhaven.com/files/{asset}"))
        for key, short in TEXTURE_MAPS.items():
            if key in files:
                save(files[key][res]["jpg"]["url"], ROOT / "textures" / asset / f"{short}.jpg")

    for asset, res in HDRIS.items():
        files = json.loads(get(f"https://api.polyhaven.com/files/{asset}"))
        save(files["hdri"][res]["hdr"]["url"], ROOT / "hdri" / f"{asset}.hdr")

    for asset, res in MODELS.items():
        gltf = json.loads(get(f"https://api.polyhaven.com/files/{asset}"))["gltf"][res]["gltf"]
        folder = ROOT / "models" / asset
        save(gltf["url"], folder / f"{asset}.gltf")
        for relative, include in gltf.get("include", {}).items():
            save(include["url"], folder / relative)


if __name__ == "__main__":
    main()
