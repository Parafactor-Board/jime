"""Board backdrop and fog art from the game assets, for the 2D map window.

    python tools/find_map_art.py           # saves data/map/{cloud,leather,middle_earth}.png

cloud: the sprite of the CloudGroup prefab (sharedassets3), spawned by Adventure.BeginAdventure over every hidden
tile and blown away by MapTileManager.PerformCloudReveal. leather / middle_earth: the journey map background.
board_<skin>: the battle map art (sharedassets5), cropped to the 10x10 board. The static-batched board mesh maps
u = 0.0724 * x + 0.4993, v = 0.0724 * y + 0.5011 around each board centre, so the board is u, v = 0.5 -+ 0.362.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from deps import ensure  # noqa: E402
ensure("UnityPy")
import UnityPy  # noqa: E402
from game_path import game_data  # noqa: E402

GAME_DATA = game_data()
OUT = Path(__file__).resolve().parent.parent / "data" / "map"
TEXTURES = {"Background_Tile_Overlay": "leather", "Background_Map_MiddleEarth": "middle_earth"}
# BattleboardSkins -> texture of BBManager.MatGrass / MatQuarry / MatTown (Board_Grass, Board_Cave, Board_Town)
BOARD_TEXTURES = {"JIME_Battleboard_Grass-Full": "board_grass", "JIME_Battleboard_Cave": "board_quarry",
                  "JIME_Battleboard_Rocks_BS": "board_town"}
BOARD_UV_HALF = 0.0724 * 5
BOARD_UV_CENTRE = (0.4993, 0.5011)


def cloud_sprite(env):
    for obj in env.objects:
        if obj.type.name != "SpriteRenderer" or obj.assets_file.name != "sharedassets3.assets":
            continue
        renderer = obj.read()
        if renderer.m_GameObject.read().m_Name == "Quad":
            return renderer.m_Sprite.read().image
    return None


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    env = UnityPy.load(str(GAME_DATA / "sharedassets3.assets"), str(GAME_DATA / "resources.assets"))
    cloud = cloud_sprite(env)
    if cloud is None:
        sys.exit("nincs felhő sprite a sharedassets3.assets-ben")
    cloud.save(OUT / "cloud.png")
    print("cloud", cloud.size)
    for obj in env.objects:
        if obj.type.name == "Texture2D" and obj.peek_name() in TEXTURES:
            tex = obj.read()
            name = TEXTURES.pop(tex.m_Name)
            tex.image.save(OUT / f"{name}.png")
            print(name, tex.image.size)
    if TEXTURES:
        sys.exit(f"hiányzik: {', '.join(TEXTURES)}")
    boards = UnityPy.load(str(GAME_DATA / "sharedassets5.assets"))
    for obj in boards.objects:
        if obj.type.name == "Texture2D" and obj.peek_name() in BOARD_TEXTURES:
            tex = obj.read()
            img = tex.image.convert("RGB")
            w, h = img.size
            u0, v0 = BOARD_UV_CENTRE
            box = (round((u0 - BOARD_UV_HALF) * w), round((1 - v0 - BOARD_UV_HALF) * h),
                   round((u0 + BOARD_UV_HALF) * w), round((1 - v0 + BOARD_UV_HALF) * h))
            name = BOARD_TEXTURES.pop(tex.m_Name)
            img.crop(box).save(OUT / f"{name}.png")
            print(name, box)
    if BOARD_TEXTURES:
        sys.exit(f"hiányzik: {', '.join(BOARD_TEXTURES)}")


if __name__ == "__main__":
    main()
