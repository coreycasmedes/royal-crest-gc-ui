"""Download the Poly Haven assets the tour scene uses into .tour-assets/ (not committed).

Poly Haven assets are CC0: free for any use, no attribution required.
Run from the repo root:  python3 scripts/tour/fetch_assets.py
"""

import json
import pathlib
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2] / ".tour-assets"
HEADERS = {"User-Agent": "asset-fetch/1.0"}

# id -> resolution
TEXTURES = {
    "brick_wall_001": "2k",
    "grey_roof_tiles": "2k",
    "white_planks_clean": "2k",
    "oak_wood_planks": "2k",
    "marble_01": "1k",
    "concrete_floor_02": "2k",
    "brown_planks_05": "2k",
}
TEXTURE_MAPS = {"Diffuse": "diff", "nor_gl": "nor", "Rough": "rough"}

MODELS = {
    "Sofa_01": "1k",
    "ArmChair_01": "1k",
    "dining_chair_02": "1k",
    "bar_chair_round_01": "1k",
    "potted_plant_01": "1k",
    "potted_plant_02": "1k",
    "outdoor_table_chair_set_01": "1k",
    "stone_fire_pit": "1k",
    "island_tree_01": "1k",
    "tree_small_02": "1k",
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
    for asset, res in TEXTURES.items():
        files = json.loads(get(f"https://api.polyhaven.com/files/{asset}"))
        for key, short in TEXTURE_MAPS.items():
            save(files[key][res]["jpg"]["url"], ROOT / "textures" / asset / f"{short}.jpg")

    for asset, res in MODELS.items():
        gltf = json.loads(get(f"https://api.polyhaven.com/files/{asset}"))["gltf"][res]["gltf"]
        folder = ROOT / "models" / asset
        save(gltf["url"], folder / f"{asset}.gltf")
        for relative, include in gltf.get("include", {}).items():
            save(include["url"], folder / relative)


if __name__ == "__main__":
    main()
