"""Reads every tile prefab of the game level and stores the ExploreNode position (tile-local) per tile code.

The compass square of the tile art sits there, which fixes the art's rotation on symmetric tile shapes.

    python tools/extract_tile_nodes.py      # -> data/tiles/explore_nodes.json
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from deps import ensure  # noqa: E402
ensure("UnityPy")
import UnityPy  # noqa: E402
from game_path import game_data  # noqa: E402

LEVEL = game_data() / "level4"
OUT = Path(__file__).resolve().parent.parent / "data" / "tiles" / "explore_nodes.json"
CODE_RE = re.compile(r"^\d{3}[AB]$")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    env = UnityPy.load(str(LEVEL))
    nodes = {}
    for obj in env.objects:
        if obj.type.name != "GameObject":
            continue
        try:
            if not CODE_RE.match(obj.peek_name() or ""):
                continue
            go = obj.read()
        except Exception:
            continue
        for comp in go.m_Component:
            try:
                tr = comp.component.read()
            except Exception:
                continue
            if type(tr).__name__ != "Transform":
                continue
            for child in tr.m_Children:
                ct = child.read()
                if ct.m_GameObject.read().m_Name == "ExploreNode":
                    p = ct.m_LocalPosition
                    nodes[go.m_Name] = [round(p.x, 4), round(p.y, 4)]
            break
    OUT.write_text(json.dumps(dict(sorted(nodes.items())), indent=1), encoding="utf-8")
    print(f"{len(nodes)} lapka -> {OUT}")


if __name__ == "__main__":
    main()
